"""Find long, nearly horizontal rulings in the opacity map."""

import numpy as np
from scipy import ndimage as ndi
from scipy.optimize import linear_sum_assignment


def _fit(dark, x, guess):
    """Refine a candidate using short vertical runs, excluding thick crossings."""
    h = dark.shape[0]
    y = np.rint(guess).astype(int)
    valid = (y >= 0) & (y < h)
    y = y.clip(0, h - 1)
    valid &= dark[y, x]
    top, bottom = y.copy(), y.copy()
    limit = max(3, h // 16)
    for _ in range(limit):
        top -= (top > 0) & dark[(top - 1).clip(0), x]
        bottom += (bottom < h - 1) & dark[(bottom + 1).clip(max=h - 1), x]
    width = bottom - top + 1
    centers = (top + bottom) / 2
    valid &= width <= limit
    for tolerance in (2, 1):
        if valid.mean() < 0.45:
            return None
        thickness = np.median(width[valid])
        fit = np.polyfit(x[valid], centers[valid], 1)
        valid &= (np.abs(centers - np.polyval(fit, x)) <= tolerance) & (width <= thickness + 2)
    if valid.mean() >= 0.45:
        return fit, thickness
    return None


def _runs(profile):
    runs = ndi.find_objects(ndi.label(profile > 0.35)[0])
    return np.array(
        [((s.start + s.stop - 1) / 2, s.stop - s.start) for (s,) in runs], dtype=float
    ).reshape(-1, 2)


def _bridge(alpha, center, radius):
    """Match strokes on either side and interpolate both center and width."""
    h, w = alpha.shape
    x = np.arange(w)
    top, bottom = (
        ndi.map_coordinates(alpha, [center + offset, x], order=1)
        for offset in (-radius, radius)
    )
    a, b = _runs(top), _runs(bottom)
    # Match short distances first and penalize large changes in stroke thickness.
    cost = np.abs(a[:, None, :] - b[None, :, :]).sum(axis=2)
    pairs = [
        (i, j)
        for i, j in zip(*linear_sum_assignment(cost), strict=True)
        if cost[i, j] <= 9 * radius
    ]
    used_a, used_b = {i for i, _ in pairs}, {j for _, j in pairs}
    rows = np.floor(center).astype(int) + np.arange(-int(radius), int(radius) + 2)[:, None]
    t = (rows - center + radius) / (2 * radius)
    band = (rows >= 0) & (rows < h) & (t > 0) & (t < 1)
    filled = np.zeros_like(t)

    def blend(left, right, from_top=True, from_bottom=True):
        start, wa = left
        end, wb = right
        lo = max(0, int(min(start - wa / 2, end - wb / 2)) - 2)
        hi = min(w, int(max(start + wa / 2, end + wb / 2)) + 4)
        u = t[:, lo:hi].clip(0, 1)
        mid = (1 - u) * start + u * end
        width = (1 - u) * wa + u * wb
        local = (x[lo:hi] - mid) / width
        values = np.zeros_like(u)
        if from_top:
            values += (1 - u) * np.interp(start + wa * local, x, top, left=0, right=0)
        if from_bottom:
            values += u * np.interp(end + wb * local, x, bottom, left=0, right=0)
        values[np.abs(local) * width > width / 2 + 1.5] = 0
        filled[:, lo:hi] = np.maximum(filled[:, lo:hi], values)

    for i, j in pairs:
        blend(a[i], b[j])
    # Taper a one-sided endpoint instead of joining it to an unrelated stroke.
    for i, stroke in enumerate(a):
        if i not in used_a:
            blend(stroke, (stroke[0], 1), from_bottom=False)
    for j, stroke in enumerate(b):
        if j not in used_b:
            blend((stroke[0], 1), stroke, from_top=False)
    alpha[rows[band], np.broadcast_to(x, rows.shape)[band]] = filled[band]


def remove_lines(alpha):
    """Interpolate through narrow rulings with at least 62% horizontal support."""
    h, w = alpha.shape
    if min(h, w) < 16:
        return
    dark = alpha >= 0.5
    x = np.linspace(0, w - 1, min(160, w), dtype=int)
    rows = np.arange(h)[:, None]
    sampled = dark[:, x]
    coverage = np.zeros(h)
    slopes = np.zeros(h)
    # Sweep the end-to-end rise in pixels, sharing the search across all rows.
    for rise in range(-int(w * 0.05), int(w * 0.05) + 1):
        slope = rise / w
        y = rows + np.rint((x - w / 2) * slope).astype(int)
        score = (sampled[y.clip(0, h - 1), np.arange(len(x))] & (y >= 0) & (y < h)).mean(1)
        better = score > coverage
        slopes[better] = slope
        coverage[better] = score[better]

    columns = np.arange(w)
    for region in ndi.find_objects(ndi.label(coverage >= 0.62)[0]):
        band = region[0]
        peak = band.start + coverage[band].argmax()
        result = _fit(dark, x, peak + slopes[peak] * (x - w / 2))
        if result is None:
            continue
        fit, thickness = result
        center = np.polyval(fit, columns)
        _bridge(alpha, center, thickness / 2 + 1.55)
