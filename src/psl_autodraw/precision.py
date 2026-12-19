# SPDX-License-Identifier: GPL-3.0-or-later
"""Precision Fills for isolated color passes on white."""
import numpy as np
from collections import defaultdict
from .tracing import simplify_ring, blur

def accumulate(hist, u):
    """Count flat interiors across the whole shot, ignoring antialiased edges."""
    y, x = np.where(u[1:-1, 1:-1, 1] < 249)
    if not len(x):
        return
    crop = u[y.min():y.max() + 3, x.min():x.max() + 3].astype('i2')
    c = crop[1:-1, 1:-1]
    ok = c[:, :, 1] < 249
    for a in (crop[2:, 1:-1], crop[:-2, 1:-1], crop[1:-1, :-2], crop[1:-1, 2:]):
        for j in range(3):
            ok &= abs(c[:, :, j] - a[:, :, j]) <= 5
    a = c[ok].astype('i')
    ids = a[:, 0] * 65536 + a[:, 1] * 256 + a[:, 2]
    h, n = np.unique(ids, return_counts=True)
    hist[h] += n

def palette(hist, limit):
    idx = np.where(hist > 1)[0]
    rgb = np.stack(np.unravel_index(idx, (256, 256, 256)), 1)
    cnt = hist[idx].copy()
    colors = []
    for j in range(limit):
        if not len(cnt):
            break
        m = cnt.argmax()
        if cnt[m] < 8:
            break
        group = np.sum((rgb - rgb[m]) ** 2, 1) <= 16 ** 2
        color = np.average(rgb[group], 0, weights=cnt[group])
        colors.append([*np.rint(color).astype(int).tolist(), int(cnt[group].sum())])
        cnt[group] = 0
    return np.asarray(colors, dtype='i4').reshape(-1, 4)[:, :3]

def prepare(colors):
    colors = np.vstack(([255, 255, 255], colors[colors.min(1) < 245])).astype('i4')
    codes = np.indices((64, 64, 64), dtype='i4').reshape(3, -1).T * 4 + 2
    best = np.full(len(codes), 1000000)
    lut = np.zeros(len(codes), 'u1')
    for k, c in enumerate(colors):
        err = ((codes - c) ** 2).sum(1)
        lut[err < best] = k
        best = np.minimum(err, best)
    return (colors, lut, best)

def classify(u, table):
    """Keep supported thin ridges and assign uncertain pixels to nearby pigments."""
    colors, lut, best = table
    ids = (u[:, :, 0].astype('i4') >> 2) * 4096 + (u[:, :, 1].astype('i4') >> 2) * 64 + (u[:, :, 2] >> 2)
    lab = lut[ids]
    seed = best[ids] < 18 ** 2
    votes = np.zeros(lab.shape, 'u1')
    for i in (-1, 0, 1):
        for j in (-1, 0, 1):
            votes += np.roll(seed, (i, j), (0, 1)) & (lab == np.roll(lab, (i, j), (0, 1)))
    stable = seed & (votes >= 5)
    level = u[:, :, 1].astype('i2')
    for axis in (0, 1):
        a = np.roll(level, 1, axis)
        b = np.roll(level, -1, axis)
        ridge = (np.minimum(a, b) - level > 15) | (level - np.maximum(a, b) > 15)
        match = (np.roll(lab, 1, 1 - axis) == lab) & (np.roll(lab, -1, 1 - axis) == lab)
        stable |= ridge & match & (best[ids] < 28 ** 2)
    stable |= seed & (votes >= 3) & (best[ids] < 10 ** 2) & (level < 100)
    for axis in (0, 1):
        ridge = np.minimum(np.roll(level, 1, axis), np.roll(level, -1, axis)) - level > 20
        stable |= ridge & (np.roll(ridge, 1, 1 - axis) | np.roll(ridge, -1, 1 - axis)) & (best[ids] < 26 ** 2)
    stable |= (lab == 0) & (u[:, :, 1] > 238) & (u[:, :, 0] > 231) & (u[:, :, 2] > 231)
    y, x = np.where(~stable)
    for radius in (2, 4, 8):
        if not len(y):
            break
        pad = np.pad(np.where(stable, lab, 255), radius, mode='edge')
        cost = np.full(len(y), 100000000.0)
        winner = np.full(len(y), 255, 'u1')
        rgb = u[y, x].astype('i4')
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                pix = pad[y + dy + radius, x + dx + radius]
                idx = np.where(pix != 255)[0]
                cand = ((colors[pix[idx]] - rgb[idx]) ** 2).sum(1) + 50 * (dx * dx + dy * dy)
                hit = cand < cost[idx]
                sel = idx[hit]
                cost[sel] = cand[hit]
                winner[sel] = pix[sel]
        ok = winner != 255
        lab[y[ok], x[ok]] = winner[ok]
        y = y[~ok]
        x = x[~ok]
    for radius in (1,):
        y, x = np.where((lab != np.roll(lab, 1, 0)) | (lab != np.roll(lab, -1, 0)) | (lab != np.roll(lab, 1, 1)) | (lab != np.roll(lab, -1, 1)))
        pad = np.pad(lab, radius, mode='edge')
        near = np.stack([pad[y + i, x + j] for i in range(2 * radius + 1) for j in range(2 * radius + 1)])
        point = lab[y, x]
        support = (near == point).sum(0)
        err = best[ids[y, x]]
        weak = (support < (5 if radius == 2 else 3)) & (err > 14 ** 2)
        weak |= (support == 1) & (point != 0)
        weak &= ~stable[y, x]
        weak &= ~((point == 0) & (u[y, x].min(1) > 231))
        y = y[weak]
        x = x[weak]
        near = near[:, weak]
        votes = np.stack([(near == k).sum(0) for k in range(len(colors))])
        dist = ((colors[:, None, :] - u[y, x]) ** 2).sum(2)
        dist[votes < (4 if radius == 2 else 2)] = 1000000
        ok = dist.min(0) < 1000000
        lab[y[ok], x[ok]] = dist[:, ok].argmin(0)
    return lab

def raster(p, box):
    x0, y0, w, h = box
    im = np.zeros((h, w), bool)
    a = p - [x0, y0]
    b = np.roll(a, 1, axis=0)
    for y in range(h):
        rows = (a[:, 1] > y) != (b[:, 1] > y)
        x1, y1 = a[rows].T
        x2, y2 = b[rows].T
        edges = np.clip(np.ceil(np.sort(x1 + (x2 - x1) * (y - y1) / (y2 - y1))).astype(int), 0, w)
        for l, r in edges.reshape(-1, 2):
            im[y, l:r] = True
    return im

def fit(p, area):
    """Check the simplified contour against the original small region."""
    if area > 900:
        return (simplify_ring(blur(p, 2, True)[::2], 0.45), 0)
    q = simplify_ring(blur(p, 1, True), 0.32 if area < 150 else 0.41)
    x0, y0 = np.ceil(p.min(0)).astype(int)
    w, h = np.ptp(p, axis=0).astype(int)
    if w * h < 12000:
        box = (x0, y0, w, h)
        if np.count_nonzero(raster(p, box) ^ raster(q, box)) > area * 0.025:
            return (simplify_ring(p, 0.2), 1)
    return (q, 0)

def trace(u, table):
    y, x = np.where(u[:, :, 1] < 248)
    if not len(y):
        return ([], 0)
    top = max(0, y.min() - 3)
    left = max(0, x.min() - 3)
    lab = classify(u[top:y.max() + 4, left:x.max() + 4], table)
    h, w = lab.shape
    stride = w + 1
    pad = np.pad(lab, 1, constant_values=255)
    edges = defaultdict(list)
    for side, a, b in ((pad[:-2, 1:-1], 0, 1), (pad[1:-1, 2:], 1, stride + 1), (pad[2:, 1:-1], stride + 1, stride), (pad[1:-1, :-2], stride, 0)):
        y, x = np.where(lab != side)
        for k, j in zip(lab[y, x].tolist(), (y * stride + x).tolist()):
            edges[k].append((j + a, j + b))
    out = []
    refits = 0
    for k, segments in edges.items():
        links = defaultdict(list)
        for a, b in segments:
            links[a].append(b)
        while links:
            start = j = next(reversed(links))
            ring = []
            while j in links:
                ring.append(j)
                stack = links[j]
                n = stack.pop()
                if not stack:
                    del links[j]
                j = n
                if j == start:
                    break
            y, x = np.divmod(np.asarray(ring), stride)
            area = (x[:-1] @ y[1:] - y[:-1] @ x[1:] + x[-1] * y[0] - x[0] * y[-1]) * 0.5
            if area < (1 if k == 0 else 3):
                continue
            if k == 0 and (x.min() == 0 or y.min() == 0 or x.max() == w or (y.max() == h)):
                continue
            p = np.column_stack((x, y)) - 0.5
            q, retry = fit(p, area)
            refits += retry
            if len(q) >= 3:
                out.append((area, k, (q + [left, top]).astype('f')))
    return (sorted(out, key=lambda item: -item[0]), refits)

def marks(rgb, table):
    rings, _ = trace(rgb, table)
    return [dict(p=xy, width=np.ones(len(xy), dtype=np.float32), paint=True, color=table[0][index] / 255.)
            for _, index, xy in rings]
