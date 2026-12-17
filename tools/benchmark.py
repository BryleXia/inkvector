"""Measure raw opacity error on synthetic, shaded fine strokes."""

import numpy as np
from scipy import ndimage as ndi

from inkvector.ink import soft_alpha


def scene(seed):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[:160, :512]
    truth = np.zeros_like(x, dtype=float)
    for row in (30, 80, 130):
        phase = rng.uniform(-np.pi, np.pi)
        center = row + 14 * np.sin(x / 46 + phase)
        width = 0.8 + 3.2 * (0.5 + 0.5 * np.cos(x / 28 + phase))
        # Vertical coverage of each unit pixel under the strip, including subpixel tips.
        upper = np.maximum(y - 0.5, center - width / 2)
        lower = np.minimum(y + 0.5, center + width / 2)
        truth += np.maximum(0, lower - upper)
    exposure = rng.uniform(0.32, 0.55)
    shade = (x + 0.6 * y - rng.uniform(90, 490)) / 132
    paper = 246 * (1 - exposure * np.exp(-(shade**2)))
    image = paper * (1 - 0.87 * truth) + rng.normal(0, 2, truth.shape)
    return np.rint(image.clip(0, 255)).astype(np.uint8), truth


def otsu(gray):
    hist = np.bincount(gray.ravel(), minlength=256) / gray.size
    mass = hist.cumsum()
    moment = (hist * np.arange(256)).cumsum()
    variance = (moment[-1] * mass - moment) ** 2 / np.maximum(mass * (1 - mass), 1e-12)
    return gray <= variance.argmax()


def sauvola(gray):
    pixels = gray.astype(float)
    mean = ndi.uniform_filter(pixels, 31)
    std = np.sqrt(np.maximum(0, ndi.uniform_filter(pixels**2, 31) - mean**2))
    return pixels < mean * (1 + 0.2 * (std / 128 - 1))


def measure():
    errors = {"Otsu": [], "Sauvola": [], "Inkvector": []}
    for seed in range(12):
        gray, truth = scene(seed)
        rgb = np.repeat(gray[:, :, None], 3, axis=2)
        for name, estimate in (
            ("Otsu", otsu(gray)),
            ("Sauvola", sauvola(gray)),
            ("Inkvector", soft_alpha(rgb)),
        ):
            error = np.abs(estimate - truth)
            errors[name].append((error.mean(), error[truth > 0].mean()))
    return {name: np.mean(rows, axis=0) for name, rows in errors.items()}


if __name__ == "__main__":
    print("method       all-pixel MAE   stroke MAE")
    for method, (full, stroke) in measure().items():
        print(f"{method:12} {full:.6f}        {stroke:.6f}")
