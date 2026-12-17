"""Generate and check Inkvector's deliberately small SVG and PNG profiles."""

import re
from io import BytesIO
from pathlib import Path

import contourpy
import numpy as np
from lxml import etree as ET
from PIL import Image

from ._xml import parse
from .ink import print_alpha

SVG = "http://www.w3.org/2000/svg"
LAYERS = ((0.14, 0.24), (0.37, 0.33), (0.62, 0.49), (0.83, 1.0))


def _has_area(coords):
    x, y = coords.T
    return abs(np.sum(x * np.roll(y, 1) - y * np.roll(x, 1))) > 1e-6


def vectorize(matte: Image.Image) -> bytes:
    """Trace pixel centers on an alpha plane with a transparent border."""
    contours = contourpy.contour_generator(
        z=np.asarray(matte, dtype=float) / 255, line_type="Separate"
    )
    w, h = matte.size
    root = ET.Element(
        f"{{{SVG}}}svg", nsmap={None: SVG}, width=str(w), height=str(h), viewBox=f"0 0 {w} {h}"
    )
    for level, opacity in LAYERS:
        loops = []
        for ring in contours.lines(level):
            if len(ring) < 4 or not np.array_equal(ring[0], ring[-1]):
                continue
            coords = np.round(ring[:-1] + 0.5, 2)
            if not _has_area(coords):
                continue
            points = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
            loops.append(f"M{points}Z")
        if not loops:
            raise ValueError("insufficient contrast for four layers, use a clearer crop")
        ET.SubElement(
            root,
            f"{{{SVG}}}path",
            fill="#000000",
            d="".join(loops),
            attrib={"fill-rule": "evenodd", "fill-opacity": f"{opacity:g}"},
        )
    return ET.tostring(root, encoding="utf-8")


def check_png(data: bytes) -> Image.Image:
    with Image.open(BytesIO(data)) as png:
        if png.format != "PNG" or png.mode != "RGBA" or getattr(png, "is_animated", False):
            raise ValueError("expected a single RGBA PNG")
        png.verify()
    with Image.open(BytesIO(data)) as png:
        if any(high for _, high in png.getextrema()[:3]):
            raise ValueError("RGB must be zero even in transparent pixels")
        alpha = png.getchannel("A")
        if alpha.getextrema()[0] != 0 or not alpha.getbbox():
            raise ValueError("missing transparent background or ink")
        return alpha


_POINT = r"[0-9]+(?:\.[0-9]+)?,[0-9]+(?:\.[0-9]+)?"


def check_svg(data: bytes) -> tuple[int, int]:
    root = parse(data)
    if (
        root.tag != f"{{{SVG}}}svg"
        or len(root) != len(LAYERS)
        or set(root.attrib) != {"width", "height", "viewBox"}
    ):
        raise ValueError("expected a four-layer Inkvector SVG")
    w, h = int(root.get("width")), int(root.get("height"))
    if min(w, h) < 1 or root.get("viewBox") != f"0 0 {w} {h}":
        raise ValueError("invalid SVG dimensions")
    for path, (_, opacity) in zip(root, LAYERS, strict=True):
        if (
            path.tag != f"{{{SVG}}}path"
            or len(path)
            or set(path.attrib) != {"fill", "fill-rule", "fill-opacity", "d"}
            or path.get("fill") != "#000000"
            or path.get("fill-rule") != "evenodd"
            or path.get("fill-opacity") != f"{opacity:g}"
        ):
            raise ValueError("invalid SVG path style")
        d = path.get("d")
        if not d.endswith("Z"):
            raise ValueError("unclosed SVG path")
        for loop in d[:-1].split("Z"):
            if not re.fullmatch(rf"M{_POINT}(?: {_POINT}){{2,}}", loop):
                raise ValueError("malformed SVG contour")
            xy = np.fromstring(loop[1:].replace(",", " "), sep=" ").reshape(-1, 2)
            if not ((xy >= 0) & (xy <= (w, h))).all():
                raise ValueError("SVG contour outside viewBox")
            if not _has_area(xy):
                raise ValueError("degenerate SVG contour")
    return w, h


def check_pair(png: bytes, svg: bytes) -> tuple[int, int]:
    alpha = check_png(png)
    if alpha.size != check_svg(svg) or vectorize(alpha) != svg:
        raise ValueError("use the unmodified PNG and SVG from the same extraction")
    return alpha.size


def extract(
    source: str | Path,
    output_dir: str | Path,
    *,
    remove_red_stamp: bool = False,
    remove_hline: bool = False,
    height_mm: float = 9.0,
    ppi: int = 600,
) -> tuple[Path, Path]:
    """Write signature.png and signature.svg without copying source metadata."""
    directory = Path(output_dir)
    png, svg = directory / "signature.png", directory / "signature.svg"
    if png.exists() or svg.exists():
        raise FileExistsError("output assets already exist, choose a new directory")
    matte = print_alpha(
        source,
        remove_red_stamp=remove_red_stamp,
        remove_hline=remove_hline,
        height_mm=height_mm,
        ppi=ppi,
    )
    vector = vectorize(matte)
    check_svg(vector)
    rgba = Image.new("RGBA", matte.size)
    rgba.putalpha(matte)
    directory.mkdir(parents=True, exist_ok=True)
    with png.open("xb") as out:
        rgba.save(out, format="PNG", dpi=(ppi, ppi), optimize=True)
    with svg.open("xb") as out:
        out.write(vector)
    return png, svg
