"""Run the installed CLI on an imaginary gesture and compose a preview."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .synthetic import HEIGHT, WIDTH, photo


def generate(output: Path):
    source = photo()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        source.save(root / "sample.png")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "inkvector",
                "extract",
                str(root / "sample.png"),
                "-o",
                str(root),
                "--remove-red-stamp",
                "--remove-hline",
            ],
            check=True,
        )
        for ext in ("svg", "png"):
            subprocess.run(
                [sys.executable, "-m", "inkvector", "verify", str(root / f"signature.{ext}")],
                check=True,
            )
        with Image.open(root / "signature.png") as png:
            ink = ImageOps.contain(png, (WIDTH - 112, HEIGHT - 112), Image.Resampling.LANCZOS)
    clean = Image.new("RGB", (WIDTH, HEIGHT), "white")
    grid = ImageDraw.Draw(clean)
    for y in range(0, HEIGHT, 16):
        for x in range((y // 16 % 2) * 16, WIDTH, 32):
            grid.rectangle((x, y, x + 15, y + 15), fill="#f2f4f5")
    clean.paste(ink, ((WIDTH - ink.width) // 2, (HEIGHT - ink.height) // 2), ink)
    frame = Image.new("RGB", (WIDTH * 2 + 72, HEIGHT + 106), "#14232a")
    draw = ImageDraw.Draw(frame)
    for x, num, label, panel in (
        (24, "01", "Synthetic input", source),
        (WIDTH + 48, "02", "Black ink   /   SVG + PNG", clean),
    ):
        draw.rounded_rectangle((x, 23, x + 48, 57), radius=7, fill="#9eebd2")
        draw.text(
            (x + 24, 39), num, fill="#14232a", font=ImageFont.load_default(21), anchor="mm"
        )
        draw.text(
            (x + 66, 39), label, fill="white", font=ImageFont.load_default(26), anchor="lm"
        )
        mask = Image.new("L", panel.size)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, WIDTH - 1, HEIGHT - 1), radius=10, fill=255
        )
        frame.paste(panel, (x, 80), mask)
    frame.save(output, optimize=True)


if __name__ == "__main__":
    generate(Path(__file__).resolve().parents[1] / "docs" / "demo.png")
