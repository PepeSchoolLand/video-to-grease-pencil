# SPDX-License-Identifier: GPL-3.0-or-later
"""Split a painted drawing into its ink and the paint under it.

Ink is whatever is dark and thin: it disappears when the picture is closed with
a disc slightly wider than the stroke. The paint around it fills the hole, and
the opacity of the ink is what is missing to get the original pixel back. Solid
dark areas, such as hair, stay in the paint and also give their outline to the ink.
Stroke width and ink color are measured once per clip so lines do not flicker.
"""
from functools import lru_cache
import numpy as np


@lru_cache(maxsize=64)
def spans(r):
    """Half width of every row of an elliptical disc of integer radius."""
    return [int(np.rint(np.sqrt(r * r - y * y))) for y in range(-r, r + 1)]


def spread(a, widths, darker=False):
    """Grey dilation (or erosion) by a symmetric shape given as row half widths."""
    pick, edge = (np.minimum, 255) if darker else (np.maximum, 0)
    if a.dtype == bool:
        edge = darker
    r = len(widths) // 2
    h, w = a.shape
    out = a.copy()
    row = a.copy()
    done = 0
    for k in sorted(set(widths)):
        for s in range(done + 1, min(k, w - 1) + 1):
            pick(row[:, s:], a[:, :-s], out=row[:, s:])
            pick(row[:, :-s], a[:, s:], out=row[:, :-s])
        done = k
        for i, width in enumerate(widths):
            y = i - r
            if width != k or abs(y) >= h:
                continue
            if y > 0:
                pick(out[y:], row[:-y], out=out[y:])
            elif y < 0:
                pick(out[:y], row[-y:], out=out[:y])
            else:
                pick(out, row, out=out)
    return out


def grow(mask, r):
    return spread(mask, spans(r))


def closing(a, r):
    return spread(spread(a, spans(r)), spans(r), True)


def label(mask):
    """Number eight-connected areas. Zero is outside the mask."""
    h, w = mask.shape
    first = mask.copy()
    first[:, 1:] &= ~mask[:, :-1]
    run = np.cumsum(first).reshape(h, w) * mask
    up, down = run[:-1], run[1:]
    pairs = []
    for a, b in ((up, down), (up[:, 1:], down[:, :-1]), (up[:, :-1], down[:, 1:])):
        t = (a > 0) & (b > 0)
        pairs.append((a[t], b[t]))
    a, b = (np.concatenate(x) for x in zip(*pairs))
    pair = np.unique(a.astype(np.int64) * (run.max() + 1) + b)
    a, b = np.divmod(pair, run.max() + 1)
    root = np.arange(run.max() + 1)
    while True:
        x, y = root[a], root[b]
        split = x != y
        if not split.any():
            break
        a, b, x, y = a[split], b[split], x[split], y[split]
        low = np.minimum(x, y)
        np.minimum.at(root, x, low)
        np.minimum.at(root, y, low)
        while True:
            jump = root[root]
            if np.array_equal(jump, root):
                break
            root = jump
    return root[run]


@lru_cache(maxsize=4)
def rings(r):
    y, x = np.mgrid[-r:r + 1, -r:r + 1]
    d = (y * y + x * x).ravel()
    k = np.argsort(d, kind='stable')
    k = k[(d[k] > 0) & (d[k] <= r * r)]
    return np.column_stack((y.ravel()[k], x.ravel()[k], d[k])).tolist()


def nearest(blocked, y, x, radius=20):
    """Closest free pixel of every given point, and its squared distance."""
    h, w = blocked.shape
    pad = np.pad(blocked, radius, constant_values=True).ravel()
    stride = w + 2 * radius
    at = (y + radius) * stride + x + radius
    found = np.where(pad[at], -1, at)
    far = np.where(found < 0, 1 << 30, 0)
    left = np.flatnonzero(found < 0)
    for dy, dx, d in rings(radius):
        if not len(left):
            break
        near = at[left] + dy * stride + dx
        ok = ~pad[near]
        found[left[ok]] = near[ok]
        far[left[ok]] = d
        left = left[~ok]
    if len(left):
        # Deep inside a wide area: look along the row and the column.
        ys, xs = np.nonzero(~blocked)
        if len(ys):
            step = max(1, len(ys) // 4000)
            ys, xs = ys[::step], xs[::step]
            for part in np.array_split(left, len(left) // 2000 + 1):
                k = ((ys[None] - y[part, None]) ** 2 + (xs[None] - x[part, None]) ** 2).argmin(1)
                found[part] = (ys[k] + radius) * stride + xs[k] + radius
        else:
            found[left] = at[left]
    fy, fx = np.divmod(found, stride)
    return fy - radius, fx - radius, far


def medians(u, y, x, r):
    """Median color of the square around each given point."""
    pad = np.pad(u, ((r, r), (r, r), (0, 0)), mode='edge')
    flat = pad.reshape(-1, 3)
    stride = pad.shape[1]
    at = (y + r) * stride + x + r
    side = np.arange(-r, r + 1)
    shift = (side[:, None] * stride + side).ravel()
    out = np.empty((len(y), 3), np.uint8)
    half = len(shift) // 2
    for k in range(0, len(y), 40000):
        near = flat[at[k:k + 40000, None] + shift]
        near = near.transpose(0, 2, 1).copy()
        near.partition(half, axis=2)
        out[k:k + 40000] = near[:, :, half]
    return out


def measure(u):
    """Return half the usual stroke width, the ink color and the evidence, or None."""
    v = u.max(2)
    dark = (closing(v, max(6, max(v.shape) // 150)).astype(np.int16) - v > 40) & (v < 80)
    y, x = np.nonzero(dark)
    if len(y) < 50:
        return None
    dist = np.zeros(v.shape, np.float32)
    dist[y, x] = np.sqrt(nearest(dark, y, x)[2])
    pad = np.pad(dist, 1)
    top = np.max([pad[1 + y + i, 1 + x + j] for i in (-1, 0, 1) for j in (-1, 0, 1)], axis=0)
    ridge = dist[y, x][dist[y, x] >= top - 1e-3]
    ink = dark & (v < 45)
    if ink.sum() <= 50:
        ink = dark
    if len(ridge) < 50:
        return None
    return float(np.percentile(ridge, 60)), np.median(u[ink], axis=0).tolist(), len(ridge)


def settle(found):
    """One width and one ink for the whole clip."""
    found = [m for m in found if m]
    if not found:
        return None
    return float(np.median([m[0] for m in found])), np.median([m[1] for m in found], axis=0).tolist()


def without_ink(u, half):
    """Hide thin dark marks so they do not become a color of the palette."""
    v = u.max(2)
    thin = closing(v, int(np.ceil(half * 1.7 + 1))).astype(np.int16) - v > 14
    return np.where(thin[..., None], np.uint8(255), u)


def learn(frames, samples, limit):
    """Measure a clip: stroke width, ink and paint colors. None if it has no dark lines.

    The first samples are spread over the clip and set the width and the ink.
    """
    from . import precision
    kept, found = [], []
    hist = np.zeros(256**3, np.int64)
    plan = None
    for i, u in enumerate(frames):
        if i < samples:
            kept.append(u)
            found.append(measure(u))
            if i + 1 < samples:
                continue
            plan = settle(found)
            if plan is None:
                return None
        for u in kept or [u]:
            precision.accumulate(hist, without_ink(u, plan[0]))
        kept = []
    if plan is None:
        return None
    return dict(half=plan[0], ink=plan[1], colors=precision.palette(hist, limit).tolist())


@lru_cache(maxsize=2)
def paint_table(colors):
    from . import precision
    return precision.prepare(np.asarray(colors, dtype='i4').reshape(-1, 3))


def split(u, half, ink_rgb):
    """Return (opacity of the ink, paint without ink) for one uint8 frame."""
    v = u.max(2)
    black = v < 32
    # Black bars of a letterbox are not drawing.
    bars = (black.mean(1) > .98)[:, None] | (black.mean(0) > .98)[None]
    alpha = np.zeros(v.shape, np.float32)
    paint = u.copy()
    busy = (v < 236) & ~bars
    y, x = np.nonzero(busy)
    if not len(y):
        return alpha, paint
    m = 24
    box = np.s_[max(0, y.min() - m):y.max() + m + 1, max(0, x.min() - m):x.max() + m + 1]
    alpha[box], paint[box] = _split(u[box], bars[box], half, np.asarray(ink_rgb, np.float32))
    return alpha, paint


def _split(u, bars, half, ink_rgb):
    h, w = u.shape[:2]
    v8 = u.max(2)
    c8 = v8 - u.min(2)
    r = int(np.ceil(half * 1.7 + 1))
    close8 = closing(v8, r)
    v = v8.astype(np.float32)
    cl = close8.astype(np.float32)
    bh = cl - v
    # Ink darkens the color below it. A dark paint, such as red on a face, changes it.
    ink = (v8 < 34) | (c8 <= closing(c8, r) * v / np.maximum(cl, 1) * 1.25 + 12)
    core = (bh > 14) & ink & ((v < 60) | ((v < .5 * cl) & (bh > 45)))
    weak = (bh > 10) & ink & (v < np.maximum(62, cl * .8))
    lab = label(weak)
    keep = np.zeros(lab.max() + 1, bool)
    keep[lab[core & weak]] = True
    keep[0] = False
    keep &= np.bincount(lab.ravel()) >= 5
    core = keep[lab]
    wide = grow(bars, 2) if bars.any() else bars
    blk = (v8 < 32) & ~bars
    # A black area is paint, but its outline is ink too.
    disc = spans(r)
    solid = blk & grow(spread(spread(blk, disc, True), disc), 2)
    y, x = np.nonzero(solid)
    ring = np.zeros((h, w), bool)
    if len(y):
        light = ~((v8 < 60) | (grow(bars, 1) if bars.any() else bars))
        reach = int(np.ceil(2 * half))
        near = spread(light, [int(np.sqrt(max(0, 4 * half * half - t * t))) if abs(t) <= 2 * half else 0
                              for t in range(-reach, reach + 1)])
        ring = solid & near
    mask = ((grow(core, 2) & ((bh > 3) | core)) | ring) & ~wide
    size = min(2 * int(half) + 3, 9) // 2
    for again in range(3):
        hole = grow(mask, 1)
        y, x = np.nonzero(hole)
        fill = u.copy()
        if len(y):
            fy, fx, _ = nearest(hole | grow(core, 2), y, x)
            # Many holes share a source: smooth every source once.
            key, back = np.unique(fy * w + fx, return_inverse=True)
            fill[y, x] = medians(u, key // w, key % w, 2)[back.ravel()]
        if again == 2:
            break
        # Leftovers: small dark marks still in the paint and next to a line.
        fv = fill.max(2)
        rest = (fv < .72 * closing(fv, r + 1).astype(np.float32)) & (fv < 140) & ink & ~solid & ~wide
        lab = label(rest)
        n = lab.max() + 1
        if n == 1:
            break
        near = np.zeros(n, bool)
        near[lab[grow(mask, 2)]] = True
        near |= np.bincount(lab.ravel(), minlength=n) >= 6 * half
        near[0] = False
        if not near.any():
            break
        core |= near[lab]
        mask |= grow(near[lab], 1)
    # A narrow painted gap between two lines also looks thin and dark, but no
    # amount of ink over the color around it gives its hue. Return it to the paint.
    y, x = np.nonzero(hole & (v8 > 70) & ~solid & ~wide)
    gap = np.zeros((h, w), bool)
    if len(y):
        c = u[y, x].astype(np.float32)
        f = fill[y, x].astype(np.float32)
        d = f - ink_rgb
        t = np.clip(((f - c) * d).sum(1) / np.maximum((d * d).sum(1), 1), 0, 1)
        gap[y, x] = np.abs(f - t[:, None] * d - c).max(1) > 28
        lab = label(gap)
        keep = np.bincount(lab.ravel()) >= max(6, 3 * half)
        keep[0] = False
        gap = keep[lab]
    if gap.any():
        clear = ~(hole | grow(core, 2))
        hole &= ~gap
        core &= ~gap
        ring &= ~gap
        fill[gap] = u[gap]
        # Its own outline takes the color of the gap instead of the color outside.
        y, x = np.nonzero(hole & grow(gap, int(np.ceil(half)) + 1))
        if len(y):
            fy, fx, _ = nearest(~(gap | clear), y, x)
            inside = gap[fy, fx]
            fill[y[inside], x[inside]] = u[fy[inside], fx[inside]]
    # Smooth the borders between colors under the ink, where there are any.
    for _ in range(2):
        square = [size] * (2 * size + 1)
        uneven = np.zeros((h, w), bool)
        for k in range(3):
            uneven |= spread(fill[..., k], square) - spread(fill[..., k], square, True) > 10
        ey, ex = np.nonzero(uneven & hole)
        if len(ey):
            fill[ey, ex] = medians(fill, ey, ex, size)
    a = np.zeros((h, w), np.float32)
    y, x = np.nonzero(hole)
    f = fill[y, x].astype(np.float32)
    d = f - ink_rgb
    dd = (d * d).sum(1)
    t = np.clip(((f - u[y, x]) * d).sum(1) / np.maximum(dd, 1), 0, 1)
    # Black ink over black paint cannot be measured. It is ink from end to end.
    t[(core | ring)[y, x] & (dd < 900)] = 1
    t[t < .05] = 0
    a[y, x] = t
    return a, fill


def ink_on_paper(alpha, ink_rgb):
    """The ink alone over white, as a line drawing."""
    return 1 - alpha[..., None] * (1 - np.asarray(ink_rgb, np.float32) / 255)
