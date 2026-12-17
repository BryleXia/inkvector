"""Paper illumination, soft matting and print sizing."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as ndi

from .lines import remove_lines


def load_rgb(source: str | Path) -> np.ndarray:
    with Image.open(source) as image:
        oriented = ImageOps.exif_transpose(image)
        if "A" in oriented.getbands() or "transparency" in oriented.info:
            rgba = oriented.convert("RGBA")
            oriented = Image.new("RGB", rgba.size, "white")
            oriented.paste(rgba, mask=rgba.getchannel("A"))
        return np.asarray(oriented.convert("RGB"), dtype=np.float32)


def soft_alpha(rgb: np.ndarray, *, remove_red_stamp: bool = False) -> np.ndarray:
    """Return a float opacity map in source coordinates, before component filtering."""
    red, green, blue = np.moveaxis(np.asarray(rgb, dtype=np.float32), 2, 0)
    gray = ndi.gaussian_filter(0.63 * red + 0.32 * green + 0.05 * blue, 0.8)
    paper = ndi.gaussian_filter(ndi.grey_closing(gray, size=57), 12)
    density = 1 - gray / np.maximum(paper, 33)
    if remove_red_stamp:
        chroma = ndi.gaussian_filter(red - green, 0.8)
        # Subtract chromatic ink only where red dominates. Dark neutral ink survives.
        strength = np.clip((chroma - 10) / 90, 0, 1)
        density -= 0.55 * strength * np.clip((0.5 - density) / 0.38, 0, 1)
        # Deep red may itself look dark. Require both relative saturation
        # and appreciable red reflectance to avoid erasing black intersections.
        reflectance = ndi.gaussian_filter(red, 0.8)
        saturation = np.clip((chroma - 10) / np.maximum(0.42 * reflectance, 1), 0, 1)
        bright = np.clip((reflectance / np.maximum(paper, 33) - 0.17) / 0.21, 0, 1)
        density *= 1 - saturation * bright
    t = np.clip((density - 0.11) / 0.465, 0, 1)
    return t * t * (3 - 2 * t)


def _clean(alpha):
    labels, _ = ndi.label(alpha > 0.015, structure=np.ones((3, 3)))
    mass = np.bincount(labels.ravel(), weights=alpha.ravel())
    cores = np.bincount(labels.ravel(), weights=(alpha > 0.55).ravel())
    keep = (mass >= 6) & (cores >= 2)
    keep[0] = False
    alpha[~keep[labels]] = 0


def print_alpha(source, *, remove_red_stamp, remove_hline, height_mm, ppi):
    if not 0 < height_mm <= 500 or not 1 <= ppi <= 9600:
        raise ValueError("height_mm must be in (0, 500] and ppi in [1, 9600]")
    height = round(height_mm * ppi / 25.4)
    if height < 8:
        raise ValueError("print height is too small at this PPI")
    alpha = soft_alpha(load_rgb(source), remove_red_stamp=remove_red_stamp)
    if remove_hline:
        remove_lines(alpha)
    _clean(alpha)
    matte = Image.fromarray(np.rint(alpha * 255).astype("uint8"))
    box = matte.getbbox()
    if not box:
        raise ValueError("no usable strokes found")
    cropped = matte.crop(box)
    height -= 2  # Leave a transparent pixel on each side for closed contours.
    width = max(1, round(cropped.width * height / cropped.height))
    if width * height > 16_000_000:
        raise ValueError("output too large, reduce PPI or crop the input")
    scaled = cropped.resize((width, height), Image.Resampling.LANCZOS)
    smooth = ndi.gaussian_filter(np.asarray(scaled, dtype=np.float32) / 255, 0.46)
    opacity = np.clip((smooth - 0.033) / 0.913, 0, 1) ** 0.86
    pixels = np.rint(opacity * 255).astype("uint8")
    pixels[pixels <= 3] = 0
    pixels[pixels >= 249] = 255
    return ImageOps.expand(Image.fromarray(pixels), border=1)
