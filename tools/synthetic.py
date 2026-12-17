"""Synthetic pen trajectories, illumination and interference. No external assets."""

import numpy as np
from PIL import Image, ImageDraw

WIDTH, HEIGHT = 760, 328


def _bezier(draw, start, curves, scale):
    # Each knot has a brush radius. Interpolate both position and pressure.
    t = np.linspace(0, 1, 500)[:, None]
    for c1, c2, end in curves:
        p = np.array([start, c1, c2, end], dtype=float)
        samples = (
            (1 - t) ** 3 * p[0]
            + 3 * t * (1 - t) ** 2 * p[1]
            + 3 * t**2 * (1 - t) * p[2]
            + t**3 * p[3]
        )
        for x, y, r in samples * scale:
            draw.ellipse((x - r, y - r, x + r, y + r), fill=255)
        start = end


def pen():
    s = 4
    canvas = Image.new("L", (WIDTH * s, HEIGHT * s))
    draw = ImageDraw.Draw(canvas)
    _bezier(
        draw,
        (61, 164, 0.2),
        [
            ((97, 118, 1), (244, 52, 6), (280, 85, 4)),
            ((326, 133, 2), (100, 265, 7), (121, 202, 4)),
            ((150, 129, 2), (291, 47, 3), (261, 58, 5)),
            ((224, 86, 8), (149, 271, 5), (168, 262, 2)),
            ((193, 248, 1), (272, 135, 4), (334, 140, 3)),
            ((372, 143, 2), (265, 249, 8), (294, 220, 4)),
            ((317, 190, 1), (372, 126, 3), (360, 164, 4)),
            ((349, 199, 4), (337, 203, 2), (359, 190, 1)),
            ((414, 158, 2), (519, 39, 5), (461, 64, 3)),
            ((410, 86, 3), (364, 231, 7), (402, 216, 4)),
            ((438, 205, 2), (522, 101, 3), (479, 139, 4)),
            ((452, 163, 6), (434, 227, 3), (477, 195, 2)),
            ((554, 136, 2), (519, 161, 5), (527, 178, 3)),
            ((543, 198, 1), (592, 145, 4), (637, 126, 0.3)),
        ],
        s,
    )
    _bezier(
        draw,
        (211, 267, 0.3),
        [
            ((290, 235, 2), (493, 208, 6), (537, 210, 3)),
            ((582, 213, 2), (443, 251, 1), (490, 239, 2)),
            ((543, 226, 4), (668, 202, 2), (701, 170, 0.2)),
        ],
        s,
    )
    _bezier(draw, (527, 94, 0.5), [((546, 86, 6), (543, 94, 5), (523, 111, 0.4))], s)
    return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def stamp():
    s = 4
    canvas = Image.new("L", (WIDTH * s, HEIGHT * s))
    draw = ImageDraw.Draw(canvas)
    cx, cy = 569, 151
    for radius, width in ((110, 6), (99, 2), (68, 2)):
        draw.ellipse(
            tuple(s * v for v in (cx - radius, cy - radius, cx + radius, cy + radius)),
            outline=255,
            width=width * s,
        )
    for angle in np.linspace(0, 2 * np.pi, 28, endpoint=False):
        x, y = cx + 84 * np.cos(angle), cy + 84 * np.sin(angle)
        draw.ellipse(((x - 4) * s, (y - 4) * s, (x + 4) * s, (y + 4) * s), fill=255)
    for r in (28, 44):
        corners = [
            (s * (cx + x), s * (cy + y)) for x, y in ((0, -r), (r, 0), (0, r), (-r, 0), (0, -r))
        ]
        draw.line(corners, fill=255, width=5 * s)
    return canvas.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def photo(*, red=True, line=True):
    rng = np.random.default_rng(17)
    y, x = np.mgrid[:HEIGHT, :WIDTH]
    shadow = np.exp(-(((x + 0.65 * y - 172) / 202) ** 2))
    lighting = 0.98 - 0.39 * shadow - 0.06 * (y / HEIGHT) ** 2
    paper = lighting[..., None] * np.array([253, 249, 241])
    paper += rng.normal(0, 1.8, (HEIGHT, WIDTH, 1))
    if red:
        dye = np.asarray(stamp()) / 255 * rng.uniform(0.72, 1, (HEIGHT, WIDTH))
        paper *= 1 - dye[..., None] * np.array([0.09, 0.83, 0.79])
    if line:
        rule = np.clip(2.35 - abs(y - 203 + x * 0.017), 0, 1)
        paper *= 1 - 0.83 * rule[..., None]
    ink = np.asarray(pen()) / 255
    paper *= 1 - 0.91 * ink[..., None]
    return Image.fromarray(np.clip(paper, 0, 255).astype("uint8"))
