"""Extract and place monochrome ink on paper."""

from pathlib import Path

from .assets import check_png, check_svg, extract
from .word import check_docx, embed

__all__ = ["embed", "extract", "verify"]


def verify(path: str | Path) -> dict:
    """Return verified dimensions or the number of embedded pairs, or raise."""
    file = Path(path)
    suffix = file.suffix.lower()
    if suffix == ".docx":
        return {"format": "docx", "anchors": check_docx(file)}
    if suffix == ".png":
        width, height = check_png(file.read_bytes()).size
        return {"format": "png", "width": width, "height": height, "nonblack_pixels": 0}
    if suffix == ".svg":
        width, height = check_svg(file.read_bytes())
        return {"format": "svg", "width": width, "height": height, "layers": 4}
    raise ValueError("expected .png, .svg or .docx")
