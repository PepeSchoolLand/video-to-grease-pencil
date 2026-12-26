# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure NumPy tracing. No Blender imports or scene access in this module."""
from collections import defaultdict
import math
import numpy as np


# --- Paper, guides and ink separation ---

def paper_bounds(rgb):
    # Estimate the paper independently of colored framing lines and annotations.
    h, w = rgb.shape[:2]
    if min(h, w) < 64:
        return None
    samples = np.concatenate([a[::max(1, len(a) // 128)] for a in (rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1])])
    gray = np.median(samples, axis=0)
    if gray.max() > .78 or np.ptp(gray) > .065 or (np.abs(samples - gray).max(1) < .05).mean() < .72:
        return None
    bounds = []
    for view in (rgb, rgb.transpose(1, 0, 2)):
        strip = view[:, ::max(1, view.shape[1] // 240)]
        light = (strip.min(2) > .78).mean(1) > .51
        runs = np.flatnonzero(light[:-2] & light[1:-1] & light[2:])
        if not len(runs):
            return None
        a, b = int(runs[0]), int(runs[-1]) + 3
        if b - a < len(view) * .54:
            return None
        for edge in (strip[:a], strip[b:]):
            if len(edge) > 7 and (np.abs(edge - gray).max(2) < .065).mean() < .65:
                return None
        bounds.extend((a, b))
    y0, y1, x0, x1 = bounds
    if max(y0, h - y1, x0, w - x1) < 6:
        return None
    if (rgb[y0:y1:6, x0:x1:6].min(2) > .8).mean() < .62:
        return None
    return y0, y1, x0, x1, gray


def guide_bands(rgb):
    # Require long, thin red or cyan rules in both directions. Short
    # annotations and ordinary blue pencil strokes do not qualify.
    bands = []
    for a in (rgb, rgb.transpose(1, 0, 2)):
        r, g, b = a.transpose(2, 0, 1)
        rule = ((r - np.maximum(g, b) > .19) | ((b - r > .17) & (g - r > .09)))
        idx = np.flatnonzero(rule.mean(1) > .48)
        axis = []
        if len(idx):
            for run in np.split(idx, np.flatnonzero(np.diff(idx) > 2) + 1):
                lo, hi = int(run[0]), int(run[-1]) + 1
                if hi - lo > max(8, len(a) * .009):
                    continue
                axis.append((max(1, lo - 2), min(len(a) - 1, hi + 2)))
        bands.append(axis)
    return bands if all(len(axis) >= 2 for axis in bands) else None


def bridge_rule(a, lo, hi):
    # Match narrow marks on the two banks so slanted lines keep their slope.
    left, right = a[lo - 1], a[hi]
    t = np.linspace(0, 1, hi - lo + 2, dtype=np.float32)[1:-1, None, None]
    strip = left * (1 - t) + right * t

    def marks(row):
        p = np.flatnonzero(row.min(1) < .70)
        if not len(p):
            return []
        return [r for r in np.split(p, np.flatnonzero(np.diff(p) > 1) + 1) if len(r) <= 20]
    ends = marks(right)
    for start in marks(left):
        if not ends:
            break
        x = start.mean()
        j = min(range(len(ends)), key=lambda k: abs(ends[k].mean() - x))
        end = ends[j]
        dx = end.mean() - x
        if abs(dx) > 1.65 * (hi - lo) or abs(len(start) - len(end)) > 6:
            continue
        if np.max(abs(left[start].mean(0) - right[end].mean(0))) > .42:
            continue
        ends.pop(j)
        pos = np.arange(max(0, min(start[0], end[0]) - 1), min(len(left), max(start[-1], end[-1]) + 2))
        # Preserve subpixel offsets before rounding on both NumPy 1 and 2.
        u = t[:, :, 0]
        l = np.rint(pos - u.astype(np.float64) * dx).astype(int).clip(0, len(left) - 1)
        r = np.rint(pos + (1 - u).astype(np.float64) * dx).astype(int).clip(0, len(left) - 1)
        strip[:, pos] = left[l] * (1 - t) + right[r] * t
    a[lo:hi] = strip


def prepare_paper(rgb, alpha, cfg):
    mode = getattr(cfg, 'paper_mode', 'AUTO')
    guides = getattr(cfg, 'remove_guides', False)
    if (mode == 'ORIGINAL' and not guides) or cfg.polarity == 'LIGHT' or alpha.min() < .99:
        return rgb
    bounds = paper_bounds(rgb) if mode != 'ORIGINAL' else None
    bands = guide_bands(rgb) if guides else None
    if not bounds and not bands and mode != 'CLEAN':
        return rgb
    out = rgb.copy()
    if bounds:
        y0, y1, x0, x1, gray = bounds
        # Normalize the surround in place, retaining ink beyond the paper.
        for tile in (out[:y0], out[y1:], out[y0:y1, :x0], out[y0:y1, x1:]):
            if not tile.size:
                continue
            if gray.mean() < .09:
                tile[tile.max(2) < .13] = 1.
            else:
                tile[:] = np.clip(tile / np.maximum(gray, .09), 0., 1.)
                tile[tile.min(2) > .865] = 1.
    if bands:
        for axis_id, (a, axis) in enumerate(zip((out, out.transpose(1, 0, 2)), bands)):
            for lo, hi in axis:
                if bounds and any(abs((lo + hi) * .5 - k) < 8 for k in ((y0, y1) if axis_id == 0 else (x0, x1))):
                    lo, hi = max(1, lo - 2), min(len(a) - 1, hi + 2)
                if hi <= lo:
                    continue
                # Continue crossing artwork between the two sides of the rule.
                bridge_rule(a, lo, hi)
    if mode == 'CLEAN':
        pale = (out.min(2) > .78) & (np.ptp(out, axis=2) < .066)
        out[pale] = 1.
    return out


def mask_matte(rgb):
    # Detect opposite dark bars that end at light paper.
    # Keep coordinates relative to the full frame.
    out = rgb
    for axis in (0, 1):
        a = out.swapaxes(0, axis)
        h, w = a.shape[:2]
        limit = min(h // 5, 640)
        if limit < 2 or w < 32:
            continue

        def depth(side):
            strip = side[:limit + 1]
            dark = (strip.max(axis=2) < .095).mean(axis=1) > .993
            stop = np.flatnonzero(~dark)
            if not len(stop) or stop[0] < 2:
                return 0
            k = int(stop[0])
            # Skip the transition row introduced by resampling.
            if (side[k].min(axis=1) > .78).mean() < .60:
                k += 1
            if (side[k:k + 3].min(axis=2) > .78).mean() < .64:
                return 0
            return k
        top, bottom = depth(a), depth(a[::-1])
        if not min(top, bottom) or abs(top - bottom) > max(3, .15 * max(top, bottom)):
            continue
        mid = a[top:h - bottom]
        test = mid[::max(1, h // 160), ::max(1, w // 160)]
        if (test.min(axis=2) > .75).mean() < .60:
            continue
        bg = np.median(test.reshape(-1, 3), axis=0)
        if out is rgb:
            out = rgb.copy()
            a = out.swapaxes(0, axis)
        a[:top] = bg
        a[h - bottom:] = bg
    return out


def separate(rgb, alpha, cfg):
    if cfg.polarity != 'LIGHT' and alpha.min() > .99:
        rgb = mask_matte(rgb)
    edge = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
    paper = np.median(edge, axis=0)
    transparent = np.mean(alpha < .1) > .05
    if transparent:
        visible = rgb[alpha > .5]
        if len(visible) == 0:
            raise ValueError("No opaque pixels")
        paper = np.full(3, .06 if np.mean(visible) > .65 else 1., np.float32)
    rgb = rgb * alpha[:, :, None] + paper * (1 - alpha[:, :, None])
    diff = paper - rgb
    if cfg.polarity == 'AUTO':
        signal = np.sqrt(np.mean(diff * diff, axis=2))
    else:
        signal = np.mean(diff, axis=2) * (1 if cfg.polarity == 'DARK' else -1)
    surface = None
    paint = []
    # Separate by Color only reads line drawings. Thick saturated lines are not paint there.
    if (cfg.video_mode in {'AUTO', 'INK'} and (cfg.fills or cfg.color_mode != 'AUTO') and cfg.polarity != 'LIGHT'
            and not getattr(cfg, 'inks', None)):
        signal, paint, surface = separate_paint(rgb, paper, signal, cfg)
    mask = signal > cfg.threshold
    count = int(mask.sum())
    if cfg.color_mode == 'FILLS':
        return rgb, paper, signal, mask, paint, surface
    if count < 2 and not cfg.fine and not paint:
        raise ValueError("No visible lines. Lower the threshold or change the ink mode")
    if count > mask.size * .43 or count > 900000:
        raise ValueError("Too much ink. Raise the threshold or use cleaner line art")
    return rgb, paper, signal, mask, paint, surface


# --- Skeleton, stroke paths and sampling ---

def thin(mask):
    # Run both Zhang-Suen passes on active pixels only.
    b = np.pad(mask.astype(np.uint8), 1)
    w = b.shape[1]
    u = b.ravel()
    offsets = (-w, 1 - w, 1, 1 + w, w, w - 1, -1, -1 - w)
    idx = np.flatnonzero(u)
    for it in range(128):
        changed = False
        for phase in (0, 1):
            ring = [u[idx + o] for o in offsets]
            n = sum(ring)
            flips = sum((x < y).astype(np.uint8) for x, y in zip(ring, ring[1:] + ring[:1]))
            a, c, e, g = ring[::2]
            safe = (1 - a * c * e) * (1 - c * e * g) if phase == 0 else (1 - a * c * g) * (1 - a * e * g)
            rem = (n >= 2) & (n <= 6) & (flips == 1) & (safe > 0)
            if rem.any():
                u[idx[rem]] = 0
                idx = idx[~rem]
                changed = True
        if not changed:
            break
    return b[1:-1, 1:-1].astype(bool)


def chains(skel, rgb, cfg):
    # Connect eight neighbors without cutting across connected corners.
    y, x = np.where(skel)
    if len(x) > 160000:
        raise ValueError("Too much detail. Reduce the analysis resolution")
    pts = set(zip(x.tolist(), y.tolist()))
    adj = {}
    for x, y in sorted(pts, key=lambda p: (p[1], p[0])):
        adj[x, y] = [(x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1)
                     if (i or j) and (x + i, y + j) in pts and
                     not (i and j and ((x + i, y) in pts or (x, y + j) in pts))]
    used = set()
    parts, ends = [], defaultdict(list)
    nodes = [p for p in adj if len(adj[p]) != 2]
    for p in nodes + list(adj):
        for q in adj[p]:
            if (p, q) in used:
                continue
            path = [p]
            while True:
                k = path[-1]
                used.update(((k, q), (q, k)))
                path.append(q)
                if q == p or len(adj[q]) != 2:
                    break
                a, b = adj[q]
                q = b if a == k else a
            parts.append(path)
    # Thick intersections often create adjacent nodes. Collapse short
    # internal bridges before matching tangent pairs.
    hub = {p: p for p in nodes if len(adj[p]) > 2}

    def find(p):
        while p != hub[p]:
            hub[p] = hub[hub[p]]
            p = hub[p]
        return p
    for run in parts:
        a, b = run[0], run[-1]
        if len(run) <= (2 if cfg.fine and cfg.clean else 4) and a in hub and b in hub:
            hub[find(a)] = find(b)
    clusters = defaultdict(list)
    for p in hub:
        clusters[find(p)].append(p)
    centers = {}
    for pts in clusters.values():
        center = tuple(np.mean(pts, axis=0).round().astype(int).tolist())
        centers.update(dict.fromkeys(pts, center))
    trimmed = []
    for run in parts:
        a, b = run[0], run[-1]
        run[0], run[-1] = centers.get(a, a), centers.get(b, b)
        if run[0] == run[-1] and len(run) <= 4:
            continue
        i = len(trimmed)
        trimmed.append(run)
        if run[0] != run[-1]:
            ends[run[0]].append((i, 0))
            ends[run[-1]].append((i, 1))
    parts = trimmed
    # Score continuity using the local tangent and color on each side.
    links = {}
    for p, branches in ends.items():
        dirs = []
        for i, side in branches:
            line = parts[i]
            sample = line[min(7, len(line) - 1) if not side else -min(8, len(line))]
            v = np.subtract(sample, p)
            dirs.append((v / max(.01, math.hypot(*v)), rgb[sample[1], sample[0]]))
        choices = []
        for i, (v, c) in enumerate(dirs):
            for j, (z, d) in enumerate(dirs[:i]):
                score = -float(v @ z) - .55 * float(np.linalg.norm(c - d))
                if score > math.cos(math.radians(cfg.angle)):
                    choices.append((score, branches[i], branches[j]))
        for score, a, b in sorted(choices, reverse=True):
            if a not in links and b not in links:
                links[a], links[b] = b, a
    done = set()
    seeds = [(j, side) for j in range(len(parts)) for side in (0, 1)]
    paths = []
    for i, side in sorted(seeds, key=lambda k: k in links):
        if i in done:
            continue
        path = []
        while i not in done:
            done.add(i)
            run = parts[i] if not side else parts[i][::-1]
            path.extend(run[1:] if path else run)
            nxt = links.get((i, 1 - side))
            if nxt is None:
                break
            i, side = nxt
        min_count = max(2, cfg.minimum - 3) if cfg.fine else cfg.minimum
        if len(path) >= min_count and len(set(path)) >= 2:
            coords = np.asarray(path, dtype=float)
            if path[0] == path[-1] and np.max(np.ptp(coords, axis=0)) < 3:
                continue
            paths.append(coords)
    if len(paths) > 2500 and getattr(cfg, 'color_mode', '') == 'FLAT':
        # Dense hatching can create thousands of tiny bridges between junctions.
        return [p for p in paths if len(p) >= 5]
    if len(paths) > 2500:
        raise ValueError("Over 2,500 strokes. Raise the minimum length or lower the resolution")
    return paths


def sample(field, pos):
    h, w = field.shape
    x = np.clip(pos[..., 0], 0, w - 1.001)
    y = np.clip(pos[..., 1], 0, h - 1.001)
    ix, iy = x.astype(int), y.astype(int)
    a, b = x - ix, y - iy
    return ((1 - b) * ((1 - a) * field[iy, ix] + a * field[iy, ix + 1]) +
            b * ((1 - a) * field[iy + 1, ix] + a * field[iy + 1, ix + 1]))


def blur(a, passes, loop=False):
    for _ in range(passes):
        b = .5 * a + .25 * (np.roll(a, 1, axis=0) + np.roll(a, -1, axis=0))
        if not loop:
            b[0], b[-1] = a[0], a[-1]
        a = b
    return a


def stroke(path, signal, rgb, cfg):
    # Measure both edges along the normal. The offset corrects the
    # half-pixel bias in centerlines of even-width strokes.
    loop = np.array_equal(path[0], path[-1])
    if loop:
        path = path[:-1]
    q = blur(path, 3, loop)
    tan = np.gradient(q, axis=0)
    norm = np.column_stack((-tan[:, 1], tan[:, 0]))
    norm /= np.maximum(.001, np.linalg.norm(norm, axis=1))[:, None]
    x, y = path.astype(int).T
    val = signal[y, x]
    color = np.median(rgb[y, x][val >= np.percentile(val, 60)], axis=0)
    cutoff = max(.075, float(np.percentile(val, 80)) * .49)

    def distance(sign):
        d = np.arange(0, cfg.max_width * .5 + 1, .5)
        v = sample(signal, q[:, None, :] + norm[:, None, :] * (sign * d[:, None]))
        k = np.argmax(np.column_stack((v < cutoff, np.ones(len(q), bool))), axis=1)
        k = np.clip(k, 1, len(d) - 1)
        rows = np.arange(len(q))
        a, b = v[rows, k - 1], v[rows, k]
        return d[k - 1] + .5 * np.clip((a - cutoff) / np.maximum(.0001, a - b), 0, 1)
    l, r = distance(-1), distance(1)
    # A junction can extend the normal on one side. Limit that tail
    # and isolated spikes while retaining variations in stroke width.
    width = np.clip(2 * np.minimum(l, r) + np.minimum(1.6, np.abs(l - r)), .55, cfg.max_width)
    local = np.pad(width, 5, mode='wrap' if loop else 'edge')
    mid = np.median(np.lib.stride_tricks.sliding_window_view(local, 11), axis=1)
    width = np.minimum(width, mid * 1.14 + .15)
    if not loop and len(width) > 10:
        for tip in (width, width[::-1]):
            tip[:4] = np.minimum(tip[:4], max(1.25, np.median(tip[3:9]) * 1.15))
    elif not loop:
        width = np.minimum(width, max(1.8, np.percentile(width, 20) * 1.12))
    width = np.minimum(width, max(2.5, len(path) * .85))
    median = np.median(width)
    width = np.minimum(width, max(2., 1.65 * median))
    width = blur(width, 3, loop)
    width = median + (width - median) * cfg.pressure
    q += norm * np.clip((r - l) * .5, -.8, .8)[:, None]
    q = blur(q, cfg.smooth, loop)
    if loop:
        q = np.vstack((q, q[0]))
        width = np.append(width, width[0])
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    n = max(5 if loop else 2, 1 + round(arc[-1] / cfg.spacing))
    pos = np.linspace(0, arc[-1], n)
    q = np.column_stack([np.interp(pos, arc, col) for col in q.T])
    width = np.interp(pos, arc, width)
    if cfg.jitter:
        wiggle = np.sin(pos * .43 + path[0, 0]) + .45 * np.sin(pos * .88 + path[0, 1])
        q += (cfg.jitter * wiggle * np.sin(np.linspace(0, math.pi, n)))[:, None] * np.array([.65, 1.])
    if not loop:
        ramp = np.minimum(pos, arc[-1] - pos) / max(1., min(6., arc[-1] * .18))
        width *= 1 - cfg.taper * (1 - np.clip(ramp, 0, 1))
    return dict(p=q, width=width * cfg.weight, color=color, length=arc[-1])


# --- Closed contours and palette ---

def grow(a, radius, maximum):
    fn = np.maximum if maximum else np.minimum
    for axis in (0, 1):
        for _ in range(radius):
            pads = [(0, 0), (0, 0)]
            pads[axis] = (1, 1)
            t = np.pad(a, pads, mode='edge')
            a = fn(a, fn(t[:-2], t[2:]) if axis == 0 else fn(t[:, :-2], t[:, 2:]))
    return a


def simplify_ring(p, tolerance=.74):
    # Split the closed curve at two distant vertices and bound the chord error.
    if len(p) < 9:
        return p
    j = int(np.sum((p - p[0])**2, axis=1).argmax())
    q = np.vstack((p, p[0]))
    keep = {0, j}
    stack = [(0, j), (j, len(p))]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        v = q[b] - q[a]
        u = q[a + 1:b] - q[a]
        t = np.clip((u @ v) / max(1e-8, v @ v), 0., 1.)
        delta = u - t[:, None] * v
        d = np.einsum('ij,ij->i', delta, delta)
        i = int(d.argmax())
        if d[i] > tolerance * tolerance:
            k = a + 1 + i
            keep.add(k)
            stack.extend(((a, k), (k, b)))
    return p[sorted(keep)] if len(keep) >= 3 else p


def outline(region, holes=None):
    # Follow directed edges. The outer loop encloses the largest area.
    b = np.pad(region, 1)
    edges = defaultdict(list)
    for n, u, v in ((b[:-2, 1:-1], (0, 0), (1, 0)), (b[1:-1, 2:], (1, 0), (1, 1)),
                    (b[2:, 1:-1], (1, 1), (0, 1)), (b[1:-1, :-2], (0, 1), (0, 0))):
        y, x = np.where(region & ~n)
        for i, j in zip(x.tolist(), y.tolist()):
            edges[i + u[0], j + u[1]].append((i + v[0], j + v[1]))
    best, biggest = None, 0
    while edges:
        p = next(iter(edges))
        poly = [p]
        area = 0
        while p in edges:
            t = edges[p].pop()
            if not edges[p]:
                del edges[p]
            area += p[0] * t[1] - p[1] * t[0]
            p = t
            if p == poly[0]:
                break
            poly.append(p)
        if holes is not None and area <= -12:
            holes.append(np.asarray(poly, float) - .5)
        if area > biggest:
            best, biggest = poly, area
    return np.asarray(best, float) - .5 if best else None


def patches(mask, rgb, paper, cfg, solid_color=False, accepted=None):
    # Label connected background regions by merging horizontal runs.
    gap = 0 if solid_color else cfg.close
    a = grow(grow(mask, gap, True), gap, False) if gap else mask
    # Prevent broken outlines from connecting flat colors to the paper.
    diff = np.max(abs(rgb - paper), axis=2)
    a |= diff < cfg.fill_delta
    h, w = mask.shape
    parent, spans = [], []

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    prev = []
    for y, row in enumerate(a):
        limits = np.flatnonzero(np.diff(np.r_[False, ~row, False])).tolist()
        curr = []
        j = 0
        for l, r in zip(limits[::2], limits[1::2]):
            i = len(parent)
            spans.append((y, l, r))
            parent.append(i)
            curr.append((l, r, i))
            while j < len(prev) and prev[j][1] <= l:
                j += 1
            k = j
            while k < len(prev) and prev[k][0] < r:
                parent[root(prev[k][2])] = i
                k += 1
        prev = curr
    groups = defaultdict(list)
    for i, span in enumerate(spans):
        groups[root(i)].append(span)
    regions = []
    for runs in groups.values():
        size = sum(r - l for y, l, r in runs)
        if size < cfg.area:
            continue
        samples = [v for v in runs if v[2] - v[1] >= 3]
        if len(samples) < 3 or sum(r - l for y, l, r in samples) < cfg.area * .5:
            continue
        samples = samples[::max(1, len(samples) // 400)]
        color = np.median([rgb[y, (l + r) // 2] for y, l, r in samples], axis=0)
        if solid_color:
            if size < cfg.area:
                continue
            # Weight long scanlines so compression along narrow edges cannot veto a flat area.
            rows = np.array(samples)
            y, l, r = rows.T
            probes = rgb[y, (l + r) // 2]
            if size > 600 and np.average(np.max(abs(probes - color), axis=1) < .115, weights=r - l) < .86:
                continue
        if np.max(abs(color - paper)) < cfg.fill_delta:
            continue
        regions.append((size, runs, color))
    fills = []
    for _, runs, color in sorted(regions, reverse=True, key=lambda a: a[0])[:128]:
        x0 = max(0, min(l for y, l, r in runs) - 3)
        x1 = min(w, max(r for y, l, r in runs) + 3)
        y0, y1 = max(0, runs[0][0] - 3), min(h, runs[-1][0] + 4)
        region = np.zeros((y1 - y0, x1 - x0), bool)
        for y, l, r in runs:
            region[y - y0, l - x0:r - x0] = True
        if not solid_color and cfg.fine and not grow(region, 2, False).any():
            continue
        if solid_color:
            # Small accents may share a larger region's pigment even if the border darkens them.
            if not grow(region, 6 if cfg.parallel and cfg.fine else 4, False).any():
                if not accepted:
                    continue
                pixels = rgb[y0:y1, x0:x1][region]
                peaks = pixels.max(1)
                color = np.median(pixels[peaks >= np.percentile(peaks, 65)], axis=0)
            if accepted:
                def pigment(c):
                    return (c - c.min()) / max(.01, np.ptp(c))
                for _, _, _, base_color in accepted:
                    if np.linalg.norm(pigment(base_color) - pigment(color)) < .17 and (region.sum() < 700 or np.linalg.norm(color - base_color) < .09):
                        color = base_color
                        break
        holes = []
        poly = outline(region if solid_color else grow(region, 1, True), holes if solid_color else None)
        if poly is not None and len(poly) >= 5:
            if accepted is not None:
                accepted.append((x0, y0, region, color))
            for idx, ring in enumerate([poly] + holes):
                q = blur(ring, min(5, len(ring) // 4), True)[::2] + np.array([x0, y0])
                if solid_color:
                    q = simplify_ring(q)
                fills.append(dict(p=q, width=np.ones(len(q)), color=color, paint=solid_color, hole=idx > 0))
    return fills


def palette(lines, maximum):
    # Sample longer strokes first to reduce compression noise.
    colors = []
    for s in sorted(lines, key=lambda s: -len(s['p'])):
        c = s['color']
        dist = [float(np.linalg.norm(c - a)) for a in colors]
        if len(colors) < maximum and min(dist, default=1) > .057:
            s['index'] = len(colors)
            colors.append(c)
        else:
            s['index'] = int(np.argmin(dist))
    return colors


def order(lines, method):
    if method == 'LONG':
        return sorted(lines, key=lambda s: -s['length'])
    if method == 'TOP':
        return sorted(lines, key=lambda s: np.min(s['p'][:, 1]))
    # Penalize pen jumps that stray from the current row.
    tips = np.asarray([s['p'][[0, -1]] for s in lines])
    heights = np.min(tips[:, :, 1], axis=1)
    point = tips[heights.argmin(), 0]
    done = np.zeros(len(lines), bool)
    out = []
    for _ in lines:
        score = np.linalg.norm(tips - point, axis=2) + .55 * heights[:, None]
        score[done] = np.inf
        i, side = divmod(int(score.argmin()), 2)
        s = lines[i]
        if side:
            if 'tint' in s:
                s['tint'] = s['tint'][::-1]
            s['p'], s['width'] = s['p'][::-1], s['width'][::-1]
        point = s['p'][-1]
        out.append(s)
        done[i] = True
    return out


# --- Stroke splitting and tip refinement ---

def split_color(paths, rgb, paper, cfg):
    # At antialiased edges, paper affects brightness more than hue.
    # Find persistent changes of direction in relative RGB space.
    for path in paths:
        x, y = path.astype(int).T
        col = rgb[y, x] - paper
        unit = col / np.maximum(np.linalg.norm(col, axis=1, keepdims=True), .001)
        window = max(6, cfg.minimum)
        if cfg.colors < 2 or len(path) < 2 * window:
            yield path
            continue
        med = np.median(np.lib.stride_tricks.sliding_window_view(unit, window, axis=0), axis=-1)
        delta = np.linalg.norm(med[window:] - med[:-window], axis=1)
        change = []
        blocked = np.zeros(len(path), dtype=bool)
        for j in np.argsort(-delta):
            if delta[j] < .133:
                break
            if not blocked[j + window]:
                a, b = med[j], med[j + window]
                d = np.linalg.norm(unit[j:j + 2 * window] - a, axis=1) - np.linalg.norm(unit[j:j + 2 * window] - b, axis=1)
                k = j + int(np.argmin(np.cumsum(d))) + 1
                if window <= k <= len(path) - window and not blocked[k]:
                    change.append(k)
                    blocked[k - window + 1:k + window] = True
                    if len(change) > 2500:
                        raise ValueError("Too many color changes. Try using one ink color")
        start = 0
        for k in sorted(change):
            yield path[start:k + 1]
            start = k
        yield path[start:]


def tip_disk(tip, axis, signal, cfg):
    """Fit a round cap to the local ink. Work in a small patch in source pixels."""
    x, y = np.rint(tip).astype(int)
    lim = min(cfg.max_width * .5, cfg.detail_size * .55, 16.)
    h, w = signal.shape
    pad = int(math.ceil(2 * lim + 3))
    if x < 1 or y < 1 or x >= w - 1 or y >= h - 1:
        return None
    x0, y0 = max(0, x - pad), max(0, y - pad)
    tile = signal[y0:y + pad + 1, x0:x + pad + 1]
    cut = max(.08, signal[y, x] * .50, cfg.threshold * .6)
    if signal[y, x] <= cut:
        return None
    # Subpixel boundary by interpolation at every contrast transition.
    sides = []
    for dim in [0, 1]:
        a, b = (tile[:-1], tile[1:]) if dim == 0 else (tile[:, :-1], tile[:, 1:])
        v, u = np.where((a > cut) != (b > cut))
        t = (cut - a[v, u]) / (b[v, u] - a[v, u])
        sides.append(np.stack([u + x0 + (t if dim else 0), v + y0 + (0 if dim else t)], axis=1))
    edges = np.vstack(sides)
    if len(edges) < 4 or len(edges) > 850:
        return None
    # Search nearby disk centers, preferring full coverage in the outgoing direction.
    ortho = np.array([-axis[1], axis[0]])
    longitudinal = np.arange(-1., min(lim, 7.) + .1, .5)
    lateral = np.arange(-min(3., lim * .5), min(3., lim * .5) + .1, .5)
    a, d = (v.ravel() for v in np.meshgrid(longitudinal, lateral))
    q = tip + a[:, None] * axis + d[:, None] * ortho
    valid = sample(signal, q) > cut
    if not valid.any():
        return None
    q, a, d = q[valid], a[valid], d[valid]
    dist = np.sqrt(np.min((q[:, 0, None] - edges[None, :, 0])**2 +
                          (q[:, 1, None] - edges[None, :, 1])**2, axis=1))
    r = np.minimum(dist, lim)
    center = int(np.argmin(a * a + d * d))
    if r[center] < 1.65:
        return None
    # Avoid jumping over a gap to a different shape.
    good = (r >= np.maximum(1.7, r[center] * .59)) & (a <= r[center] * 1.05)
    if not good.any():
        return None
    best = int(np.argmax(np.where(good, .89 * a + 1.12 * r - .12 * np.abs(d), -100.)))
    if np.min(sample(signal, np.linspace(tip, q[best], 9))) < cut:
        return None
    return q[best], r[best]


def small_tip(path, st, ends, signal, cfg):
    # Only short, open side branches attached to a longer run.
    if len(path) > cfg.detail_size + 1 or st['length'] > cfg.detail_size or len(path) < 3:
        return False
    a, b = tuple(path[0]), tuple(path[-1])
    if a == b or (a in ends) == (b in ends):
        return False
    sign = -1 if a in ends else 1
    run = path[::sign]
    chord = run[-1] - run[0]
    length = np.linalg.norm(chord)
    if length < 1.9 or length < .72 * st['length']:
        return False
    axis = chord / length
    disc = tip_disk(run[-1], axis, signal, cfg)
    if disc is None:
        return False
    target, radius = disc
    if radius < .24 * length:
        return False
    p, widths = st['p'][::sign], st['width'][::sign]
    weight = max(cfg.weight, .01)
    reach = np.dot(target - p[-1], axis) + radius - widths[-1] / (2 * weight)
    if reach < .68:
        return False
    mix = cfg.detail_power
    # Move only the outer part. Preserve the junction, original direction and ink.
    t = np.linspace(0, 1, len(p))
    u = t * t * (3 - 2 * t) * mix
    p += u[:, None] * (target - p[-1])
    widths += u * (2 * radius * weight - widths)
    st['length'] = np.linalg.norm(np.diff(st['p'], axis=0), axis=1).sum()
    return True


def restore_dots(skel, signal, rgb, cfg):
    # Isolated ink islands can collapse to one skeleton pixel, i.e. no line.
    b = np.pad(skel.astype(np.uint8), 1)
    h, w = skel.shape
    count = sum(b[j:j + h, i:i + w] for j in range(3) for i in range(3))
    ys, xs = np.where(skel & (count == 1))
    result = []
    for x, y in zip(xs[:1500].tolist(), ys[:1500].tolist()):
        if x < 1 or y < 1 or x >= w - 1 or y >= h - 1:
            continue
        level = max(cfg.threshold * .65, signal[y, x] * .5)
        if np.count_nonzero(signal[y - 1:y + 2, x - 1:x + 2] > level) < 6:
            continue
        seen = {(x, y)}
        pending = [(x, y)]
        bad = False
        while pending:
            i, j = pending.pop()
            if abs(i - x) > cfg.detail_size or abs(j - y) > cfg.detail_size or i <= 0 or j <= 0 or i >= w - 1 or j >= h - 1:
                bad = True
                break
            for v in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                if v not in seen and signal[v[1], v[0]] > level:
                    pending.append(v)
                    seen.add(v)
        if bad or len(seen) < 9:
            continue
        pixels = np.array(list(seen))
        sx, sy = np.ptp(pixels, axis=0) + 1
        if max(sx, sy) > min(cfg.detail_size, cfg.max_width) or min(sx, sy) < .68 * max(sx, sy):
            continue
        if len(seen) / (sx * sy) < .55 or skel[pixels[:, 1], pixels[:, 0]].sum() != 1:
            continue
        pos = np.mean(pixels, axis=0)
        axis = np.array([.12, 0]) if sx >= sy else np.array([0, .12])
        width = min(cfg.max_width, 2 * math.sqrt(len(seen) / math.pi)) * cfg.weight * cfg.detail_power
        result.append(dict(p=np.vstack([pos - axis, pos, pos + axis]), width=np.full(3, width),
                           color=rgb[y, x].copy(), length=.24, detail=True))
    return result


def refine(lines, skeleton, signal, rgb, cfg):
    if not cfg.details or cfg.detail_power <= 0:
        return
    b = np.pad(skeleton.astype(np.uint8), 1)
    h, w = skeleton.shape
    count = sum(b[j:j + h, i:i + w] for j in range(3) for i in range(3))
    y, x = np.where(skeleton & (count == 2))
    ends = set(zip(x.tolist(), y.tolist()))
    for line in lines:
        path = line.pop('_source')
        if np.linalg.norm(path[-1] - line['p'][0]) < np.linalg.norm(path[0] - line['p'][0]):
            path = path[::-1]
        if small_tip(path, line, ends, signal, cfg):
            line['detail'] = True
    if cfg.dots:
        lines.extend(restore_dots(skeleton, signal, rgb, cfg))
    if len(lines) > 2500:
        raise ValueError("Too many details. Disable Isolated Dots or lower the resolution")


# --- Small marks and gap recovery ---

def fine_washes(signal, rgb, cfg):
    # Place a reduced color base behind the ink details.
    threshold = max(.085, cfg.threshold * cfg.fine_floor)
    small = signal > threshold
    inside = grow(small, 2, False)
    shapes = []
    for group in ink_clusters(inside):
        if len(group) < 9:
            continue
        x, y = group.T
        w, h = np.ptp(group, axis=0) + 1
        if max(w, h) > min(68, cfg.detail_size * 3) or min(w, h) < 2:
            continue
        level = signal[y, x]
        soft = (level < max(.40, cfg.threshold)) & (level > threshold)
        if soft.sum() < max(5, len(group) * .025):
            continue
        color = np.median(rgb[y[soft], x[soft]], axis=0)
        region = np.zeros((h + 4, w + 4), bool)
        region[y - y.min() + 2, x - x.min() + 2] = True
        region = grow(region, 2, True)
        poly = outline(region)
        if poly is None or len(poly) < 5:
            continue
        area = .5 * abs(np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)))
        if area > region.sum() * 1.04:
            continue
        p = blur(poly, 4, True)[::2] + np.array([x.min() - 2, y.min() - 2])
        shapes.append(dict(p=p, width=np.ones(len(p)), color=color))
    return shapes[:128]


def solid_marks(lines, signal, rgb, cfg, paper):
    # Keep a closed silhouette when a centerline cannot describe
    # a compact shape such as a pupil with highlights.
    if not cfg.details or not cfg.dots or cfg.detail_power <= 0:
        return []
    strong = signal > max(.44, cfg.threshold)
    if strong.sum() > 180000:
        return []
    shapes = []
    for pts in ink_clusters(strong):
        if len(pts) < 8:
            continue
        x, y = pts.T
        w, h = np.ptp(pts, axis=0) + 1
        if min(w, h) < 3 or max(w, h) > min(80, cfg.detail_size * 2.5) or len(pts) < w * h * .34:
            continue
        reg = np.zeros((h, w), bool)
        reg[y - y.min(), x - x.min()] = 1
        poly = outline(reg)
        if poly is None or len(poly) < 5:
            continue
        area = .5 * abs(np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - poly[:, 1] * np.roll(poly[:, 0], -1)))
        if area > len(pts) * 1.006 or area < len(pts) * .85:
            continue
        p = blur(poly, 2, True) + np.array([x.min(), y.min()])
        core = signal[y, x]
        color = np.median(rgb[y, x][core >= np.percentile(core, 60)], axis=0)
        if np.max(abs(paper - color)) < .45:
            continue
        shapes.append(dict(p=p[::2] if len(p) > 28 else p, width=np.ones(len(p[::2] if len(p) > 28 else p)), color=color, solid=True))
    return shapes[:250]


def coverage(lines, shape, weight):
    # Estimate stroke coverage to find missing ink.
    cover = np.zeros(shape, np.float32)
    if not lines:
        return cover
    h, w = shape
    parts = []
    for line in lines:
        p = line['p']
        r = line['width'] / (2 * weight)
        z = np.column_stack((p, r))
        parts.extend((z, (z[1:] + z[:-1]) * .5))
    pts = np.vstack(parts)
    sizes = np.maximum(2, np.ceil(pts[:, 2] + 1).astype(int))
    for k in np.unique(sizes):
        runs = pts[sizes == k]
        y, x = np.mgrid[-k:k + 1, -k:k + 1]
        x, y = x.ravel(), y.ravel()
        for start in range(0, len(runs), max(1, 180000 // len(x))):
            a, b, r = runs[start:start + max(1, 180000 // len(x))].T[:, :, None]
            i = np.rint(a).astype(int) + x
            j = np.rint(b).astype(int) + y
            value = np.clip(r + .5 - np.sqrt((i - a)**2 + (j - b)**2), 0, 1)
            use = (value > 0) & (i >= 0) & (j >= 0) & (i < w) & (j < h)
            np.maximum.at(cover, (j[use], i[use]), value[use])
    return cover


def ink_clusters(mask):
    y, x = np.where(mask)
    if len(x) > 240000:
        return
    todo = set(zip(x.tolist(), y.tolist()))
    for seed in zip(x.tolist(), y.tolist()):
        if seed not in todo:
            continue
        todo.remove(seed)
        group = [seed]
        for a, b in group:
            for j in range(b - 1, b + 2):
                for i in range(a - 1, a + 2):
                    if (i, j) in todo:
                        group.append((i, j))
                        todo.remove((i, j))
        if len(group) >= 3:
            yield np.array(group)


def recover_gaps(lines, signal, rgb, paper, cfg):
    # Fit inscribed disks to details lost when thinning solid shapes.
    weight = cfg.weight
    cover = coverage(lines, signal.shape, weight)
    cut = max(.08, cfg.threshold * cfg.fine_floor)
    missing = (signal > cut) & (cover < .115) & (signal > grow(signal, 2, False) + .035)
    if cfg.clean:
        missing &= signal > .44 * grow(signal, 2, True)
    # Choose reliable seed pixels inside uncovered ink.
    centers = []
    for pts in ink_clusters(missing):
        x, y = pts.T
        peak = signal[y, x].max()
        if peak < max(.12, cut * 1.1) or signal[y, x].sum() < max(1.3, cfg.minimum * .28):
            continue
        centers.append(pts)
    if not centers:
        return
    q = np.vstack(centers)
    x, y = q.T
    peak = signal[y, x]
    envelope = grow(signal, 2, True)[y, x]
    radius = ray_cap(q.astype(float), signal, np.maximum(envelope * .77, peak), cfg.max_width)
    start = 0
    recovered = []
    for pts in centers:
        rad = radius[start:start + len(pts)]
        start += len(pts)
        x, y = pts.T
        confidence = signal[y, x]
        center = np.average(pts, axis=0, weights=confidence)
        # Group neighboring samples into a cap aligned with the major axis.
        _, basis = np.linalg.eigh(np.cov((pts - center).T, aweights=confidence))
        unit = basis[:, -1]
        u = (pts - center) @ unit
        stops = np.arange(math.floor(u.min()), math.ceil(u.max()) + 1)
        spine = []
        for t in stops:
            idx = np.where(abs(u - t) <= .8)[0]
            if not len(idx):
                continue
            best = idx[np.argmax(rad[idx] + .45 * confidence[idx])]
            if rad[best] < .45 and confidence[best] < .32:
                continue
            spine.append(best)
        if not spine:
            continue
        v = pts[spine].astype(float)
        widths = np.maximum(1.05, rad[spine] * 2 + .18)
        tint = rgb[y[spine], x[spine]]
        if len(v) == 1:
            v = np.vstack((v - .1 * unit, v + .1 * unit))
            widths = np.repeat(widths, 2)
            tint = np.repeat(tint, 2, axis=0)
        v = blur(v, 2)
        widths = blur(widths, 1)
        length = np.linalg.norm(np.diff(v, axis=0), axis=1).sum()
        if length > 100 or length < .1:
            continue
        recovered.append(dict(p=v, width=widths * weight, color=np.median(tint, axis=0), tint=blur(tint, 1),
                              length=length, detail=True, restored=True))
        if len(recovered) + len(lines) >= 2500:
            break
    lines.extend(recovered)


# --- Fine-line profiles and pressure ---

def fine_mask(signal, mask, cfg):
    # Require local continuity for faint ink and discard isolated specks.
    weak = signal > max(.025, cfg.threshold * cfg.fine_floor)
    den = np.pad(weak.astype(np.uint8), 1)
    h, w = weak.shape
    count = sum(den[j:j + h, i:i + w] for j in range(3) for i in range(3))
    more = mask | (weak & (count >= 3))
    if more.sum() > min(880000, mask.size * .41):
        return mask
    # Separate dark lines from adjacent washes.
    local = grow(signal, 3, True)
    base = grow(signal, 3, False)
    # Split branches that touch only along antialiased edges.
    if cfg.clean:
        return (signal > max(cfg.threshold, .62)) | (more & (signal > np.maximum(.48 * local, base + .048)))
    strong = signal > max(cfg.threshold, min(.36, cfg.threshold * 1.6))
    adaptive = strong | (more & (signal > np.maximum(.36 * local, base + .048)))
    return adaptive


def fine_stroke(path, signal, rgb, cfg, paper):
    # Estimate the center from the ink moment and width from the profile area.
    loop = np.array_equal(path[0], path[-1])
    if loop:
        path = path[:-1]
    q = blur(path, 2, loop)
    tan = (np.roll(q, -1, axis=0) - np.roll(q, 1, axis=0)) if loop else np.gradient(q, axis=0)
    n = np.column_stack((-tan[:, 1], tan[:, 0]))
    n /= np.maximum(.001, np.linalg.norm(n, axis=1))[:, None]
    x, y = path.astype(int).T
    values = signal[y, x]
    colors = rgb[y, x]
    d = np.arange(.0, cfg.max_width * .5 + 1, .5)

    def side(sign):
        prof = np.maximum(0, sample(signal, q[:, None, :] + n[:, None, :] * (sign * d[:, None])))
        peak = prof[:, :3].max(axis=1)
        keep = np.minimum.accumulate(prof >= np.maximum(peak[:, None] * .16, .037), axis=1)
        use = prof * keep
        use[:, 0] *= .5
        return use.sum(axis=1) * .5, (use * d).sum(axis=1) * .5, peak
    a, aa, la = side(-1)
    b, bb, lb = side(1)
    mass = np.maximum(.01, a + b)
    raw = np.maximum.reduce((values, la, lb))
    peak = blur(np.maximum(raw, np.maximum(np.roll(raw, 1), np.roll(raw, -1)) * .92), 2, loop)
    peak = np.clip(peak * 1.012, .085, 1.)
    shift = np.clip((bb - aa) / mass, -.85, .85)
    if cfg.clean:
        shift = np.where((abs(a - b) > 1.18 * peak) | (mass > 4 * peak), 0., shift)
        if not loop:
            shift[[0, -1]] = 0.
    else:
        shift = np.where(abs(a - b) > 2.35 * peak, 0., shift)
    q = q + n * shift[:, None]
    q = blur(q, min(5, cfg.smooth), loop)
    widths = np.minimum(mass, np.minimum(a, b) * 2 + 1.6 * peak) / peak
    # Prefer the nearer side at junctions and sharp turns.
    local = np.pad(widths, 3, mode='wrap' if loop else 'edge')
    mid = np.median(np.lib.stride_tricks.sliding_window_view(local, 7), axis=1)
    widths = np.minimum(widths, mid * 1.17 + .12)
    widths = blur(widths, 1, loop)
    widths = np.clip(widths, .68, cfg.max_width)
    median = np.median(widths)
    widths = median + (widths - median) * cfg.pressure
    hue = (paper - colors) / np.maximum(.035, values)[:, None]
    hue = blur(hue, 2, loop)
    color = np.clip(paper - hue * peak[:, None], 0., 1.)
    if loop:
        q = np.vstack((q, q[0]))
        widths = np.r_[widths, widths[0]]
        color = np.vstack((color, color[0]))
    arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
    size = max(6 if loop else 3, 1 + round(arc[-1] / max(.55, cfg.spacing * .68)))
    pos = np.linspace(0, arc[-1], size)
    q = np.column_stack([np.interp(pos, arc, col) for col in q.T])
    widths = np.interp(pos, arc, widths)
    tint = np.column_stack([np.interp(pos, arc, col) for col in color.T])
    if cfg.jitter:
        wiggle = np.sin(pos * .43 + path[0, 0]) + .45 * np.sin(pos * .88 + path[0, 1])
        q += (cfg.jitter * wiggle * np.sin(np.linspace(0, math.pi, size)))[:, None] * np.array([.65, 1.])
    if not loop:
        ramp = np.minimum(pos, arc[-1] - pos) / max(1., min(5., arc[-1] * .18))
        widths *= 1 - cfg.taper * (1 - np.clip(ramp, 0, 1))
    return dict(p=q, width=widths * cfg.weight, color=np.median(tint, axis=0), tint=tint, length=arc[-1])


def ray_cap(q, signal, local, limit):
    angles = np.arange(16) * np.pi / 8
    dirs = np.column_stack([np.cos(angles), np.sin(angles)])
    # Only evaluate inscribed disks that still have room to grow.
    r = np.zeros(len(q))
    idx = np.arange(len(q))
    low = np.maximum(.065, local * .46)
    last = sample(signal, q)
    for d in np.arange(.5, limit * .5 + 1, .5):
        if not len(idx):
            break
        v = sample(signal, q[idx, None, :] + dirs * d).min(axis=1)
        done = v <= low[idx]
        chosen = idx[done]
        interp = (last[chosen] - low[chosen]) / np.maximum(.0001, last[chosen] - v[done])
        r[chosen] = (d - .5) + .5 * np.clip(interp, 0, 1)
        last[idx] = v
        idx = idx[~done]
    r[idx] = limit * .5
    return r


def anchor_tips(lines, original, signal, rgb, paper, cfg):
    # Extend a tip only if ink covers the segment to the centerline.
    if not original or original == len(lines):
        return
    q = np.concatenate([l['p'] for l in lines[:original]])
    r = np.concatenate([l['width'] for l in lines[:original]]) / (2 * cfg.weight)
    grid = defaultdict(list)
    for i, cell in enumerate(np.floor(q / 6).astype(int)):
        grid[tuple(cell)].append(i)
    for l in lines[original:]:
        v = l['p']
        attached = False
        for sign in [1, -1]:
            v = l['p'][::sign]
            tip = v[-1]
            x, y = np.floor(tip / 6).astype(int)
            ids = [j for a in range(x - 1, x + 2) for b in range(y - 1, y + 2) for j in grid.get((a, b), ())]
            if not ids:
                continue
            d = np.linalg.norm(q[ids] - tip, axis=1)
            delta = v[-1] - v[max(0, len(v) - 4)]
            cost = d - .28 * r[ids] - .28 * ((q[ids] - tip) @ delta) / max(.2, np.linalg.norm(delta))
            for z in np.argsort(cost)[:6]:
                k = ids[z]
                if d[z] > min(5., 2.85 + r[k]) or d[z] < .25:
                    continue
                seg = np.linspace(tip, q[k], max(3, round(d[z] * 2) + 1))
                ink = sample(signal, seg)
                if ink.min() < max(.14, .37 * ink.max()):
                    continue
                if attached and len(v) < 5 and np.linalg.norm(q[k] - v[0]) < 2.:
                    break
                n = max(1, round(d[z]))
                p = np.linspace(tip, q[k], n + 1)[1:]
                c = l['tint'][::sign]
                widths = l['width'][::sign]
                l['p'] = np.vstack((v, p))[::sign]
                l['tint'] = np.vstack((c, np.tile(c[-1], (n, 1))))[::sign]
                l['width'] = np.r_[widths, np.linspace(widths[-1], min(2 * r[k] * cfg.weight, widths[-1] * 1.3), n + 1)[1:]][::sign]
                attached = True
                break
        l['length'] = np.linalg.norm(np.diff(l['p'], axis=0), axis=1).sum()


def fit_ink(lines, signal, rgb, paper, cfg):
    # Fit the stroke disks to the ink coverage in the source.
    # Where disks overlap, adjust only the disk closest to the outline.
    if not lines:
        return
    h, w = signal.shape
    sizes = np.cumsum([len(l['p']) for l in lines])
    p = np.concatenate([l['p'] for l in lines]).astype(np.float32)
    rad = np.concatenate([l['width'] for l in lines]) / (2 * cfg.weight)
    start = p.copy()
    initial = rad.astype(np.float32)
    rad = initial.copy()
    tint = np.concatenate([l.get('tint', np.tile(l['color'], (len(l['p']), 1))) for l in lines])
    local = grow(signal, 2, True)
    level = np.sqrt(np.mean((paper - tint)**2, axis=1))
    level = np.maximum(level, sample(local, p) * .93).astype(np.float32)
    target = signal.ravel()
    prev = np.arange(len(p)) - 1
    prev[np.r_[0, sizes[:-1]]] += 1
    nex = np.arange(len(p)) + 1
    nex[sizes - 1] -= 1
    sel = np.flatnonzero((rad < 3.6) & (level > .22))
    if not len(sel) or len(sel) > 90000:
        return
    dv, du = np.mgrid[-4:5, -4:5]
    y, x = (np.rint(p[sel]).astype(np.int32).T[::-1])
    i = (x[:, None] + du.ravel().astype(np.int32)).clip(0, w - 1)
    j = (y[:, None] + dv.ravel().astype(np.int32)).clip(0, h - 1)
    pix = j * w + i
    target = np.minimum(1., target[pix] / level[sel, None])
    i = i.astype(np.float32)
    j = j.astype(np.float32)
    cov = np.zeros(w * h, np.float32)
    for k in range(10):
        dx = i - p[sel, 0, None]
        dy = j - p[sel, 1, None]
        d = np.sqrt(dx * dx + dy * dy + .001)
        a = np.clip(rad[sel, None] + .53 - d, 0., 1.).astype(np.float32)
        cov.fill(0.)
        np.maximum.at(cov, pix, a)
        other = cov[pix]
        active = (other - a < .025) & (a > .001) & (a < .999)
        delta = (target - other) * active
        gain = .88 / np.maximum(2, active.sum(1))
        grad = np.stack(((delta * dx / d).sum(1), (delta * dy / d).sum(1)), axis=1)
        p[sel] += grad * gain[:, None]
        rad[sel] += gain * delta.sum(1) * .84
        # Smooth the correction while preserving corners and stroke direction.
        off = p - start
        p += .16 * (off[prev] + off[nex] - 2 * off) - .025 * off
        rad += .085 * (rad[prev] + rad[nex] - 2 * rad)
        rad = np.clip(rad, np.maximum(.32, initial - 1.6), np.minimum(initial + 1.5, cfg.max_width * .5))
    # Apply manual pressure and jitter settings.
    p = start + (p - start) / (1. + cfg.jitter * 2.)
    rad = initial + (rad - initial) * min(1., cfg.pressure)
    x, y = np.rint(p).astype(int).T
    x = x.clip(0, w - 1)
    y = y.clip(0, h - 1)
    # Sample the interior hue to avoid picking up blended edge colors.
    for j in range(-1, 2):
        for i in range(-1, 2):
            u, v = (x + i).clip(0, w - 1), (y + j).clip(0, h - 1)
            strength = signal[v, u]
            use = (strength > level * .99) & (strength > .52) & (strength > np.sqrt(np.mean((paper - tint)**2, axis=1)) + .045)
            use &= (np.linalg.norm(np.column_stack((u, v)) - p, axis=1) < 1.72)
            # Keep adjacent ink of a different hue separate.
            src = paper - tint
            dst = paper - rgb[v, u]
            use &= (src * dst).sum(1) > .91 * np.linalg.norm(src, axis=1) * np.linalg.norm(dst, axis=1)
            tint[use] = rgb[v[use], u[use]]
    a = 0
    for line, end in zip(lines, sizes):
        line['p'] = p[a:end]
        line['width'] = np.minimum(cfg.max_width, rad[a:end] * 2 + .30) * cfg.weight
        if 'tint' in line:
            line['tint'] = tint[a:end]
            line['color'] = np.median(tint[a:end], axis=0)
        line['length'] = np.linalg.norm(np.diff(line['p'], axis=0), axis=1).sum()
        a = end


def fine_recover(lines, mask, signal, rgb, cfg, paper):
    if not lines:
        recover_gaps(lines, signal, rgb, paper, cfg)
        return
    q = np.concatenate([l['p'] for l in lines])
    hues = np.concatenate([l.get('tint', np.tile(l['color'], (len(l['p']), 1))) for l in lines])
    peak = np.sqrt(np.mean((paper - hues)**2, axis=1))
    cap = ray_cap(q, signal, peak, cfg.max_width)
    start = 0
    for s in lines:
        k = start + len(s['p'])
        w = s['width'] / cfg.weight
        outer = cap[start:k] * 2
        w = np.minimum(w, np.maximum(.88, outer * 1.025 + .21))
        s['width'] = np.minimum(cfg.max_width, w + (.09 if cfg.clean else .30) + np.maximum(0., 2.8 - w) * (.06 if cfg.clean else .07)) * cfg.weight
        start = k
    if cfg.clean:
        n = len(lines)
        recover_gaps(lines, signal, rgb, paper, cfg)
        anchor_tips(lines, n, signal, rgb, paper, cfg)
        fit_ink(lines, signal, rgb, paper, cfg)
    else:
        recover_gaps(lines, signal, rgb, paper, cfg)


def white_page(rgb):
    return np.mean(np.min(rgb[::5, ::5], axis=2) > .90) > .73


def simplify_ink(lines):
    # Remove alternate interior points only where position, pressure and color agree.
    for s in lines:
        if len(s['p']) < 5:
            continue
        for _ in range(2):
            p = s['p']
            j = np.arange(1, len(p) - 1, 2)
            a, b = p[j - 1], p[j + 1]
            vec = b - a
            t = np.sum((p[j] - a) * vec, axis=1) / np.maximum(1e-8, np.sum(vec * vec, axis=1))
            keep = (t < .08) | (t > .92) | (np.sum((a + t[:, None] * vec - p[j])**2, axis=1) > .0144)
            w = s['width']
            keep |= abs(w[j] - ((1 - t) * w[j - 1] + t * w[j + 1])) > .14
            if 'tint' in s:
                c = s['tint']
                keep |= np.max(abs(c[j] - ((1 - t[:, None]) * c[j - 1] + t[:, None] * c[j + 1])), axis=1) > .045
            if keep.all() or len(p) - sum(~keep) < 4:
                break
            take = np.ones(len(p), bool)
            take[j[~keep]] = False
            for key in ('p', 'width', 'tint'):
                if key in s:
                    s[key] = s[key][take]


# --- Flat colors and gray regions ---

def gray_base(rgb, signal, paper, cfg):
    # Detect a broad neutral tone beneath darker linework. Avoid building
    # a paint layer from antialiasing pixels or isolated small dots.
    small = signal[::2, ::2]
    neutral = (small > .24) & (small < .72) & (np.ptp(rgb[::2, ::2], axis=2) < .04)
    if np.count_nonzero(neutral) < small.size * .004:
        return signal, []
    centers = small[grow(neutral, 3, False)]
    if len(centers) < max(80, small.size * .001):
        return signal, []
    bins = np.bincount(np.rint(centers * 100).astype(int))
    level = bins.argmax() / 100.
    near = abs(centers - level) < .022
    if near.mean() < .65:
        return signal, []
    level = float(np.median(centers[near]))
    flat = (abs(signal - level) < .049) & (np.ptp(rgb, axis=2) < .075)
    # Extend the base under touching dark outlines without covering white holes.
    inside = grow(flat, 2, False)
    region = grow(inside, 10, True) & (signal > level * .68)
    color = np.clip(paper - level, 0., 1.)
    base = []

    def add_piece(mask, x, y):
        yy, xx = np.nonzero(mask)
        if not len(xx):
            return
        i, j = xx.min(), yy.min()
        mask = mask[j:yy.max() + 1, i:xx.max() + 1]
        x += i
        y += j
        poly = outline(mask)
        if poly is None:
            return
        a, b = poly.T
        area = abs(a @ np.roll(b, 1) - b @ np.roll(a, 1)) * .5
        if abs(area - len(xx)) > 1 and max(mask.shape) > 3:
            if mask.shape[1] >= mask.shape[0]:
                mid = mask.shape[1] // 2
                add_piece(mask[:, :mid], x, y)
                add_piece(mask[:, mid:], x + mid, y)
            else:
                mid = mask.shape[0] // 2
                add_piece(mask[:mid], x, y)
                add_piece(mask[mid:], x, y + mid)
            return
        p = poly + np.array([x, y])
        base.append(dict(p=p, width=np.ones(len(p)), color=color, exact=True))
    corrected = signal.copy()
    for points in ink_clusters(region):
        if len(points) < max(cfg.area, 120):
            continue
        x, y = points.T
        if flat[y, x].mean() < .38:
            continue
        x0, y0 = x.min(), y.min()
        mask = np.zeros((np.ptp(y) + 1, np.ptp(x) + 1), bool)
        mask[y - y0, x - x0] = True
        add_piece(mask, x0, y0)
        if len(base) > 180:
            return signal, []
        corrected[y, x] = np.maximum(0, (signal[y, x] - level) / (1 - level))
    if not base or corrected.max() < cfg.threshold:
        return signal, []
    return corrected, base


def separate_paint(rgb, paper, signal, cfg):
    # Only remove pixels belonging to a successfully vectorized color region.
    # A saturated field can otherwise be thinned into a second set of wide strokes.
    if paper.min() < .82 or np.mean(np.ptp(rgb[::5, ::5], axis=2) > .30) < .0008:
        return signal, [], None
    chroma = np.ptp(rgb, axis=2)
    core = grow(chroma > .32, 1, False)
    if cfg.color_mode == 'LINES':
        # A thick colored line is still a line. Only wider areas count as paint.
        core &= grow(grow(chroma > .32, 5, False), 6, True)
    if core.sum() < 100:
        return signal, [], None
    flat = grow(core, 1, True) & (chroma > .25)
    # Bridge narrow dark marks without closing white cutouts.
    closed = grow(grow(flat, 3, True), 3, False)
    flat |= closed & (rgb.max(axis=2) < .32)
    accepted = []
    paint = patches(~flat, rgb, paper, cfg, solid_color=True, accepted=accepted)
    if not paint:
        return signal, [], None
    surface = np.ones_like(rgb)
    result = signal.copy()
    for x0, y0, mask, color in accepted:
        h, w = mask.shape
        surface[y0:y0 + h, x0:x0 + w][mask] = color
        tile = rgb[y0:y0 + h, x0:x0 + w]
        dst = result[y0:y0 + h, x0:x0 + w]
        # At a paper/paint edge the strongest channel changes very little.
        # Estimate dark ink from its attenuation relative to the local paint.
        band = grow(mask, 3, True)
        pixels = tile[band]
        light = pixels.max(axis=1)
        level = float(color.max())
        opacity = np.clip(1. - light / max(.01, level), 0., 1.)
        opaque = mask[band]
        # Preserve neutral marks outside the paint, including pencil strokes.
        chrom = chroma[y0:y0 + h, x0:x0 + w][band]
        opacity = np.where((~opaque) & (chrom < .06), dst[band], opacity)
        opacity = np.where(opaque & (opacity < .052), 0., opacity)
        dst[band] = opacity
        tile[band] = paper * (1. - opacity[:, None])
    return result, paint, surface


def digital_ink(lines, signal, cfg):
    for line in lines:
        if line.get('restored'):
            continue
        w = line['width'] / cfg.weight
        # The disk fit includes extra coverage for sparse sampling. Blender
        # interpolates radii continuously, so remove overlap on narrow strokes.
        line['width'] = np.maximum(.55, w - np.clip(3.8 - w, 0, 1) * .21) * cfg.weight
    simplify_ink(lines)


# --- Crossings and closely spaced parallel lines ---

def half_steps(a):
    # Interpolate intermediate samples with a cubic kernel, retaining original centers.
    for axis in (0, 1):
        src = a.swapaxes(0, axis)
        z = np.pad(src, [(1, 2)] + [(0, 0)] * (src.ndim - 1), mode='edge')
        dst = np.empty((2 * len(src),) + src.shape[1:], np.float32)
        dst[::2] = src
        dst[1::2] = (9 * (z[1:-2] + z[2:-1]) - z[:-3] - z[3:]) * .0625
        a = dst.swapaxes(0, axis)
    return np.clip(a, 0., 1.)


def split_ridges(signal):
    # Probe both sides of a light channel along several local normals.
    # Average along its tangent to avoid reacting to single noisy samples.
    y, x = np.nonzero(signal > .045)
    if not len(x):
        return signal
    a = np.pad(signal, 8)
    y += 8
    x += 8
    center = a[y, x]
    cut = np.zeros_like(center)
    for u, v in ((1, 0), (0, 1), (1, 1), (1, -1), (2, 1), (1, 2), (2, -1), (1, -2)):
        def along(i):
            xx = x + u * i
            yy = y + v * i
            return .25 * (a[yy - u, xx + v] + a[yy + u, xx - v] + 2 * a[yy, xx])
        mid = along(0)
        far = 3 if u * u + v * v <= 2 else 1
        left, right = along(-far), along(far)
        if far == 3:
            left = np.maximum(left, along(-2))
            right = np.maximum(right, along(2))
        peak = np.minimum(left, right)
        valley = np.minimum(peak - mid, peak - center + .012)
        valley = np.minimum(valley, (.53 - center) * .9)
        cut = np.maximum(cut, valley)
    z = signal.copy()
    z[y - 8, x - 8] = center * np.clip(1. - (cut - .025) * 10., 0., 1.)
    return z


def resolve_crossings(lines, hi, colors, paper, opts):
    if not lines:
        return
    # Work in half-pixel coordinates. Compare the stable part of each arm,
    # leaving its tapered tip and the mixed ink at the joint out of the fit.
    ends = []
    buckets = defaultdict(list)
    for k, s in enumerate(lines):
        if len(s['p']) < 5 or s['length'] < 6 or s.get('detail') or s.get('restored'):
            continue
        if np.linalg.norm(s['p'][0] - s['p'][-1]) < 3:
            continue
        for sign in (1, -1):
            p = s['p'][::sign][:9]
            w = s['width'][::sign][:len(p)]
            c = s['tint'][::sign][:len(p)] if 'tint' in s else np.tile(s['color'], (len(p), 1))
            tang = p[1] - p[-1]
            size = np.linalg.norm(tang)
            if size < 3.6:
                continue
            tang /= size
            norm = np.array([-tang[1], tang[0]])
            deviation = (p - p[1]) @ norm
            if np.max(abs(deviation[1:])) > 1.3 or abs(deviation[0]) > 2.:
                continue
            tip = p[0] + norm * np.clip(np.median(deviation[1:]) - deviation[0], -.9, .9)
            width = np.median(w[2:]) / opts.weight
            col = np.median(c[2:], axis=0)
            ink = paper - col
            mag = np.linalg.norm(ink)
            if width > 6 or mag < .15:
                continue
            grid = tuple(np.floor(tip / 14).astype(int))
            buckets[grid].append(len(ends))
            ends.append((k, sign, tip, tang, width, col, ink / mag, grid))
    candidates = []
    for i, (a, sa, x, u, w, c, hue, (gx, gy)) in enumerate(ends):
        for xx in range(gx - 1, gx + 2):
            for yy in range(gy - 1, gy + 2):
                for j in buckets.get((xx, yy), ()):
                    if j <= i:
                        continue
                    b, sb, y, v, z, d, other, _ = ends[j]
                    if a == b or u @ v > -.93 or hue @ other < .955 or abs(w - z) > max(.95, .48 * max(w, z)):
                        continue
                    delta = y - x
                    dist = np.linalg.norm(delta)
                    if dist > 13 or delta @ u < -.6 or delta @ v > .6:
                        continue
                    err = max(abs(delta[0] * t[1] - delta[1] * t[0]) for t in (u, v))
                    if err > 1.32 or (dist > 2. and delta @ u < dist * .87):
                        continue
                    score = err + .09 * dist + 3 * (1 + u @ v) + .42 * abs(w - z) + 2 * (1 - hue @ other)
                    candidates.append((score, i, j))
    if not candidates:
        return
    # The unsharpened source must support the connection. Do not draw
    # over blank paper or continue an instrument through a hidden finger.
    starts = np.array([ends[i][2] for _, i, j in candidates])
    stops = np.array([ends[j][2] for _, i, j in candidates])
    t = np.linspace(0, 1, 13)[None, :, None]
    probes = np.rint(starts[:, None] * (1 - t) + stops[:, None] * t).astype(int)
    rgb = colors[probes[:, :, 1].clip(0, colors.shape[0] - 1), probes[:, :, 0].clip(0, colors.shape[1] - 1)]
    evidence = np.linalg.norm(paper - rgb, axis=2) / 1.732
    links = {}
    parent = list(range(len(lines)))

    def root(k):
        while parent[k] != k:
            k = parent[k]
        return k
    for idx in sorted(range(len(candidates)), key=lambda k: candidates[k][0]):
        score, i, j = candidates[idx]
        a, sa, x, u, w, c, hue, _ = ends[i]
        b, sb, y, v, z, d, other, _ = ends[j]
        if (a, sa) in links or (b, sb) in links or root(a) == root(b):
            continue
        if evidence[idx].min() < .065 or evidence[idx].mean() < .16:
            continue
        parent[root(b)] = root(a)
        links[a, sa] = (b, sb)
        links[b, sb] = (a, sa)
        for key, sign, pos, width, col in ((a, sa, x, w, c), (b, sb, y, z, d)):
            s = lines[key]
            s['p'][::sign][0] = pos
            s['width'][::sign][:2] = width * opts.weight
            if 'tint' in s:
                s['tint'][::sign][:2] = col
    merged = []
    used = set()
    for a, s in enumerate(lines):
        if a in used or ((a, 1) in links and (a, -1) in links):
            continue
        if (a, 1) not in links and (a, -1) not in links:
            merged.append(s)
            continue
        parts = []
        direction = -1 if (a, 1) in links else 1
        while True:
            used.add(a)
            q = lines[a]
            tint = q['tint'] if 'tint' in q else np.tile(q['color'], (len(q['p']), 1))
            parts.append(np.column_stack((q['p'], q['width'], tint))[::direction])
            nxt = links.get((a, -direction))
            if nxt is None:
                break
            a, direction = nxt
        data = np.vstack(parts)
        s.update(p=data[:, :2], width=data[:, 2], tint=data[:, 3:], color=np.median(data[:, 3:], axis=0),
                 length=np.linalg.norm(np.diff(data[:, :2], axis=0), axis=1).sum())
        merged.append(s)
    lines[:] = merged


def polish_crossings(lines, hi, colors, paper, opts):
    if not lines or not opts.clean:
        return
    # Compare against the uncut source. Require nearby ink in several
    # directions so isolated dust and ordinary endpoints stay untouched.
    y, x = np.nonzero(hi > .10)
    if len(x) > 420000 or not len(x):
        return
    raw = np.zeros_like(hi)
    seed = hi > .10
    hood = grow(seed, 2, True)
    y, x = np.nonzero(hood)
    raw[y, x] = np.linalg.norm(colors[y, x] - paper, axis=1) / 1.73205
    ring = np.pad(raw, 6)
    count = np.zeros(len(y), np.uint8)
    for dx, dy in ((5, 0), (5, 2), (4, 4), (2, 5), (0, 5), (-2, 5), (-4, 4), (-5, 2)):
        for sign in (-1, 1):
            count += ring[y + 6 + dy * sign, x + 6 + dx * sign] > .17
    dense = np.zeros_like(seed)
    dense[y, x] = count >= 6
    zone = grow(dense, 3, True)
    # Restore small stretches that the separator cut through at a crossing.
    residual = np.where(zone & (raw > .19), np.maximum(hi, raw * .88), 0.)
    n = len(lines)
    if n < 2300:
        recover_gaps(lines, residual, colors, paper, opts)
    # Keep the width of each arm close to its neighbors and sample the local
    # pigment instead of copying a dark crossing color down both strokes.
    for s in lines:
        p = s['p']
        x, y = np.rint(p).astype(int).T
        x = x.clip(0, hi.shape[1] - 1)
        y = y.clip(0, hi.shape[0] - 1)
        use = zone[y, x]
        if not use.any():
            continue
        w = s['width'] / opts.weight
        tint = s.get('tint')
        if tint is None:
            continue
        src = colors[y, x]
        strength = raw[y, x]
        dark = np.linalg.norm(tint - paper, axis=1) / 1.73205
        if len(p) >= 5:
            med = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(w, 4, mode='edge'), 9), axis=1)
            w[use] = np.clip(w[use], med[use] * .82, med[use] * 1.18)
        high = use & (strength > .24) & (dark < strength + .08)
        w[high] = np.maximum(w[high], np.minimum(2.75, 1.12 + strength[high] * 3.1))
        # Never spread a thick tip into the white gap between neighboring lines.
        low = use & (strength < .23)
        w[low] *= .88
        s['width'] = w * opts.weight
        gain = np.clip((3.9 - w) * .11, .0, .24) * np.clip((strength - .1) * 5., 0., 1.)
        adjusted = (.64 * (paper - tint) + .36 * (paper - src)) * (1. + gain[:, None])
        tint[use] = np.clip(paper - adjusted[use], 0, 1)
        s['color'] = np.median(tint, axis=0)

    # Estimate the linear-light coverage of overlapping stroke samples at
    # source pixel centers. Fit the pigment only, preserving stroke geometry.
    if not opts.point_ink or opts.colors < 2:
        return
    strokes = [s for s in lines if 'tint' in s]
    if not strokes:
        return
    p = np.concatenate([s['p'] for s in strokes]).astype(np.float32)
    width = np.concatenate([s['width'] for s in strokes]) / opts.weight
    tint = np.concatenate([s['tint'] for s in strokes])
    y, x = np.rint(p).astype(int).T[::-1]
    sel = np.flatnonzero(zone[y.clip(0, hi.shape[0] - 1), x.clip(0, hi.shape[1] - 1)] & (width < 8))
    if not 0 < len(sel) < 95000:
        return
    h, w = hi.shape
    dy, dx = np.mgrid[-2:3, -2:3].reshape(2, -1)
    q = p[sel] * .5
    i, j = np.rint(q).astype(np.int32).T
    i = (i[:, None] + dx).clip(0, (w - 1) // 2)
    j = (j[:, None] + dy).clip(0, (h - 1) // 2)
    dist = np.hypot(i - q[:, 0, None], j - q[:, 1, None])
    cov = np.clip(width[sel, None] * .245 + .54 - dist, 0., 1.).astype(np.float32)
    idx = j * ((w + 1) // 2) + i
    field = np.zeros(((h + 1) // 2) * ((w + 1) // 2), np.float32)
    np.maximum.at(field, idx, cov)
    support = field[idx]
    weight = cov * np.clip(1. - (support - cov) * 3., 0., 1.)
    target = colors[2 * j, 2 * i]
    shade = tint[sel].clip(0, 1)
    estimate = (1. - support[:, :, None] * (1. - shade[:, None, :]**2.2)).clip(0., 1.)**(1. / 2.2)
    error = ((target - estimate) * weight[:, :, None]).sum(1) / np.maximum(.3, weight.sum(1))[:, None]
    # Restrict the color adjustment to dense overlaps, leaving single lines untouched.
    y0, x0 = np.nonzero(hood)
    dense[y0, x0] = count >= 10
    crossing = grow(dense, 2, True)
    yy, xx = np.rint(p[sel]).astype(int).T[::-1]
    near = crossing[yy.clip(0, h - 1), xx.clip(0, w - 1)]
    shift = np.clip(error * .76, -.105, .18)
    tint[sel[near]] = np.clip((shade + shift)[near], 0., 1.)
    start = 0
    for s in strokes:
        end = start + len(s['p'])
        s['tint'] = tint[start:end]
        s['color'] = np.median(s['tint'], axis=0)
        start = end


def precision_ink(signal, rgb, paper, cfg):
    class Options:
        def __init__(self, src, **kw):
            self.src = src
            self.__dict__.update(kw)

        def __getattr__(self, key):
            return getattr(self.src, key)
    y, x = np.nonzero(signal > max(.04, cfg.threshold * cfg.fine_floor))
    if not len(x) or len(x) > 95000:
        return None
    x0 = max(0, int(x.min()) - 5)
    y0 = max(0, int(y.min()) - 5)
    rect = np.s_[y0:int(y.max()) + 6, x0:int(x.max()) + 6]
    if signal[rect].size > 2400000:
        return None
    # Luma keeps more fine structure than subsampled video chroma.
    raw = signal[rect]
    lum = (paper - rgb[rect]) @ np.array([.213, .715, .072], np.float32)
    detail = raw + np.clip((lum - raw) * 1.25, -.095, .095)
    hi = split_ridges(half_steps(detail))
    colors = half_steps(rgb[rect])
    opts = Options(cfg, minimum=cfg.minimum * 2 + 2, spacing=cfg.spacing * 1.65,
                   max_width=min(36, cfg.max_width * 2), detail_size=cfg.detail_size * 2,
                   jitter=cfg.jitter * 2)
    mask = fine_mask(hi, hi > cfg.threshold, opts)
    skel = thin(mask)
    paths = list(split_color(chains(skel, colors, opts), colors, paper, opts))
    if not paths or len(paths) > 2400:
        return None
    lines = [fine_stroke(p, hi, colors, opts, paper) for p in paths]
    if opts.details and opts.detail_power > 0:
        for line, path in zip(lines, paths):
            line['_source'] = path
    lines = order(lines, opts.order)
    refine(lines, skel, hi, colors, opts)
    fine_recover(lines, mask, hi, colors, opts, paper)
    resolve_crossings(lines, hi, colors, paper, opts)
    polish_crossings(lines, hi, colors, paper, opts)
    for line in lines:
        line['p'] = line['p'] * .5 + (x0, y0)
        line['width'] *= .49
        line['length'] *= .5
    return lines


def extract_bundles(rgb, alpha, cfg):
    # Detect compressed parallel strokes before color segmentation. A run
    # needs two paper edges and a persistent internal luminance trough.
    strokes = []
    if not (cfg.fine and cfg.parallel and cfg.polarity != 'LIGHT' and cfg.color_mode != 'FILLS'):
        return rgb, strokes
    paper = np.median(rgb[::16, ::16].reshape(-1, 3), axis=0)
    if paper.min() < .86 or alpha.min() < .99:
        return rgb, strokes
    field = np.maximum(0., paper.mean() - rgb.mean(2))
    core = grow(field > .122, 2, False)
    if core.sum() > 45000:
        return rgb, strokes
    source_channels = rgb.transpose(2, 0, 1)
    h, w = core.shape
    for g in ink_clusters(core):
        if not 75 <= len(g) <= 5000:
            continue
        o = g.mean(0)
        t = np.linalg.eigh(np.cov(g.T))[1][:, 1]
        n = np.array([-t[1], t[0]])
        d = (g - o) @ t
        if np.ptp(d) < 15 or np.ptp((g - o) @ n) > 12 or np.ptp(d) < 2.6 * np.ptp((g - o) @ n):
            continue
        # Align the profile using the two outer edges, excluding crossings.
        u = np.arange(np.floor(d.min()) - 5, np.ceil(d.max()) + 6)
        v = np.arange(-10, 10.01, .25)
        q = o + u[:, None, None] * t + v[:, None] * n
        z = sample(field, q)
        rows = (z[:, 35:46].mean(1) > .17) & (z[:, :6].mean(1) < .13) & (z[:, -6:].mean(1) < .13)
        if rows.sum() < max(8, len(u) * .34):
            continue
        z0 = z[rows]
        on = z0 > z0.max(1)[:, None] * .49
        left = v[on.argmax(1)]
        right = v[-1 - on[:, ::-1].argmax(1)]
        span = np.median(right - left)
        if not 7.5 <= span <= 15:
            continue
        center = (left + right) * .5
        slope, shift = np.polyfit(u[rows], center, 1)
        if abs(slope) > .22:
            continue
        spine = o + u[:, None] * t + (shift + slope * u[:, None]) * n
        z = sample(field, spine[:, None, :] + v[:, None] * n)
        prof = np.median(z[rows], axis=0)
        inside = np.abs(v) < span * .31
        valley = np.where(inside, prof, 1).argmin()
        if not valley:
            continue
        side = min(prof[:valley].max(), prof[valley:].max())
        if side - prof[valley] < .072 or prof[valley] < .095 or (z[rows, valley] < side - .046).mean() < .55:
            continue
        # Estimate spacing from resolved outer edges and the strongest gap.
        width = span + .25
        count = int(np.clip(round(width / 2.85), 3, 6))
        pitch = width / count
        centers = (np.arange(count) - (count - 1) * .5) * pitch
        # Fit gently to resolved ridges without letting codec noise collapse a gap.
        for j, c in enumerate(centers):
            window = np.abs(v - c) < .85
            weight = np.maximum(prof[window] - prof[window].min(), 0.)
            centers[j] += np.clip(np.sum((v[window] - c) * weight) / (weight.sum() + .02), -.25, .25)
        level = z[:, abs(v) < span * .39].mean(1)
        valid = level > max(.115, np.median(level[rows]) * .49)
        ix = np.flatnonzero(valid)
        blocks = np.split(ix, np.flatnonzero(np.diff(ix) > 1) + 1)
        ids = max(blocks, key=len)
        if len(ids) < 14:
            continue
        # Leave transverse marks at both ends to the ordinary ink tracer.
        # Avoid extending strings over fingers or wiping out a crossing bow.
        if len(ids) > 30:
            clear = ids[rows[ids]]
            runs = np.split(clear, np.flatnonzero(np.diff(clear) > 3) + 1)
            clean = max(runs, key=len)
            if len(clean) < 8:
                continue
            ids = ids[(ids >= clean[0] - 2) & (ids <= clean[-1] + 2)]
        else:
            ids = ids[(u[ids] >= d.min() - 1) & (u[ids] <= d.max() + 1)]
        path = spine[ids]
        # Keep ink crossing the bundle by retaining local excess contrast.
        lo = np.maximum(0, np.floor(path.min(0) - 12).astype(int))
        hi = np.minimum([w, h], np.ceil(path.max(0) + 13).astype(int))
        yy, xx = np.mgrid[lo[1]:hi[1], lo[0]:hi[0]]
        xy = np.stack((xx, yy), 2) - o
        a = xy @ t
        b = xy @ n - shift - slope * a
        region = (abs(b) < width * .5 + 1.) & (a >= u[ids[0]] - .6) & (a <= u[ids[-1]] + .6)
        if not strokes:
            rgb = rgb.copy()
        idx = (yy[region], xx[region])
        raw = field[idx]
        baseline = np.interp(b[region], v, prof)
        remain = np.clip((raw - np.maximum(baseline, .23) - .075) * 2., 0, 1)
        pixels = rgb[idx]
        rgb[idx] = paper + (pixels - paper) * remain[:, None]
        for j, offset in enumerate(centers):
            distance = np.min(abs(np.delete(centers, j) - offset))
            p = path + n * offset
            tint = np.stack([sample(rgb0, p) for rgb0 in source_channels], 1)
            tint = blur(tint, 2, False)
            tint = np.clip(paper - (paper - tint) * 1.22, 0, 1)
            widths = np.full(len(p), min(distance * .86, pitch * .81) * cfg.weight)
            strokes.append(dict(p=p, width=widths, tint=tint, color=np.median(tint, axis=0), length=float(len(p) - 1)))
    return rgb, strokes


# --- Trace one image ---

def trace(rgb, alpha, cfg):
    rgb, bundles = extract_bundles(rgb, alpha, cfg)
    rgb, paper, signal, mask, paint, surface = separate(rgb, alpha, cfg)
    base = []
    if cfg.video_mode == 'AUTO' and cfg.fine and cfg.clean and cfg.fills and white_page(rgb):
        signal, base = gray_base(rgb, signal, paper, cfg)
        if base:
            mask = signal > cfg.threshold
    if cfg.color_mode == 'FILLS':
        return paper, [], [], paint, palette(paint, len(paint))
    if cfg.fine:
        mask = fine_mask(signal, mask, cfg)
    precise = None
    if cfg.fine and cfg.parallel and paper.min() > .82:
        try:
            precise = precision_ink(signal, rgb, paper, cfg)
        except ValueError:
            precise = None
    if precise is not None:
        lines = precise
    else:
        skeleton = thin(mask)
        paths = chains(skeleton, rgb, cfg)
        paths = list(split_color(paths, rgb, paper, cfg))
        if len(paths) > 2500:
            raise ValueError("Too many ink changes. Reduce the color count or resolution")
        if cfg.fine:
            lines = [fine_stroke(p, signal, rgb, cfg, paper) for p in paths]
        else:
            lines = [stroke(p, signal, rgb, cfg) for p in paths]
        if cfg.details and cfg.detail_power > 0:
            for line, path in zip(lines, paths):
                line['_source'] = path
        if lines:
            lines = order(lines, cfg.order)
        refine(lines, skeleton, signal, rgb, cfg)
        if cfg.fine:
            fine_recover(lines, mask, signal, rgb, cfg, paper)
    if bundles:
        # A tiny recovered segment at a dense junction should not cover
        # several neighboring strokes with a single oversized round cap.
        tips = np.array([p for s in bundles for p in (s['p'][0], s['p'][-1])])
        for mark in lines:
            if mark['length'] > 10 or np.max(mark['width']) < 3.25 * cfg.weight:
                continue
            if np.min(np.sum((tips - mark['p'].mean(0))**2, axis=1)) < 48**2:
                mark['width'] = np.minimum(mark['width'], 2.55 * cfg.weight)
        lines.extend(bundles)
    if not lines and not paint:
        raise ValueError("No strokes found. Lower the minimum length or threshold")
    # Preserve the order and direction of existing strokes.
    if cfg.fine and (not cfg.point_ink or cfg.colors == 1):
        for line in lines:
            line.pop('tint', None)
    digital = cfg.video_mode == 'AUTO' and cfg.fine and cfg.clean and white_page(rgb)
    if precise is not None:
        simplify_ink(lines)
    elif digital:
        digital_ink(lines, signal, cfg)
    if paint:
        # Use neutral transparent ink on paint so recoloring cannot leave a baked tint.
        for line in lines:
            x, y = np.rint(line['p']).astype(int).T
            bg = surface[y.clip(0, signal.shape[0] - 1), x.clip(0, signal.shape[1] - 1)]
            on = bg.min(axis=1) < .999
            if on.any():
                tint = np.broadcast_to(line.get('tint', line['color']), bg.shape).copy()
                opacity = np.ones(len(x), np.float32)
                opacity[on] = np.clip(1. - tint[on].max(axis=1), 0., 1.)
                line['alpha'] = opacity
                tint[on] = 0.
                if cfg.point_ink and cfg.colors > 1:
                    line['tint'] = tint
                if on.mean() > .5:
                    line['color'] = np.median(tint, axis=0)
    colors = palette(lines, cfg.colors)
    fills = patches(mask, rgb, paper, cfg) if cfg.fills else []
    if cfg.fine and cfg.fills:
        if digital:
            fills = base or fills
        if precise is None:
            fills.extend(fine_washes(signal, rgb, cfg))
        fills.extend(solid_marks(lines, signal, rgb, cfg, paper))
    if cfg.fine:
        for mark in fills:
            mark['exact'] = cfg.point_ink
    if cfg.color_mode == 'LINES':
        fills = [s for s in fills if s.get('solid')]
        paint = []

    for shape in paint:
        shape['exact'] = False
    fills = paint + fills
    washes = palette(paint, len(paint))
    offset = len(washes)
    rest = fills[len(paint):]
    washes.extend(palette(rest, 16))
    for mark in rest:
        mark['index'] += offset
    return paper, lines, colors, fills, washes


# --- Outline mode and automatic fallback ---

def smooth_image(a):
    for axis in (0, 1):
        a = .5 * a + .25 * (np.roll(a, 1, axis) + np.roll(a, -1, axis))
    return a


def outlines(rgb, cfg):
    # Apply non-maximum suppression to the gradient and link weak edges.
    gray = rgb[:, :, 0] * .299 + rgb[:, :, 1] * .587 + rgb[:, :, 2] * .114
    for _ in range(cfg.edge_blur):
        gray = smooth_image(gray)
    dy, dx = np.gradient(gray)
    power = np.hypot(dx, dy)
    direction = np.remainder(np.floor(np.arctan2(dy, dx) * (4 / np.pi) + .5).astype(np.int8), 4)
    peaks = np.zeros_like(gray, dtype=bool)
    for k, off in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
        peaks |= ((direction == k) & (power > np.roll(power, off, (0, 1))) &
                  (power >= np.roll(power, (-off[0], -off[1]), (0, 1))))
    pad = cfg.edge_blur + 1
    peaks[:pad] = False
    peaks[-pad:] = False
    peaks[:, :pad] = False
    peaks[:, -pad:] = False
    high = cfg.edge_limit
    core = peaks & (power >= high)
    maybe = peaks & (power > high * .45)
    for _ in range(3):
        core |= grow(core, 1, True) & maybe
    if not core.any():
        return []
    paths = chains(thin(core), rgb, cfg)
    ink = np.array([.105, .085, .15])
    lines = []
    for p in paths:
        loop = np.array_equal(p[0], p[-1])
        q = blur(p[:-1] if loop else p, cfg.smooth, loop)
        if loop:
            q = np.vstack((q, q[0]))
        arc = np.r_[0., np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        if arc[-1] < max(1., cfg.minimum * .72):
            continue
        u = np.linspace(0, arc[-1], max(5 if loop else 2, 1 + round(arc[-1] / cfg.spacing)))
        points = np.column_stack([np.interp(u, arc, col) for col in q.T])
        x, y = p.astype(int).T
        contrast = np.interp(u, arc, blur(power[y, x], 2))
        widths = cfg.weight * (1.55 + cfg.pressure * (np.clip(contrast / (high * 2), 0, 1.7) - .75))
        if not loop:
            widths *= 1 - cfg.taper * np.clip(1 - np.minimum(u, arc[-1] - u) / 4, 0, 1)
        lines.append(dict(p=points, width=widths, color=ink, index=0, length=float(arc[-1])))
    return lines


_DENSE = ('Too much ink', 'Too much detail', 'Too many details', 'Too many ink changes',
          'Too many color changes', 'Over 2,500 strokes')
_EMPTY = ('No visible lines', 'No strokes found', 'No opaque pixels')


class Options:
    """Override a few settings for a single attempt without modifying the source."""

    def __init__(self, source, **kwargs):
        self.source_cfg = source
        self.__dict__.update(kwargs)

    def __getattr__(self, key):
        return getattr(self.source_cfg, key)


def split_frame(rgb, alpha, cfg):
    """Separate ink from paint first, then trace each one as an isolated pass."""
    from . import precision, separate
    if alpha.min() < 1:
        rgb = rgb * alpha[..., None] + (1 - alpha[..., None])
    u = np.rint(rgb * 255).clip(0, 255).astype(np.uint8)
    # A clip is measured once. A single image measures itself.
    plan = getattr(cfg, 'split', None) or separate.learn([u], 1, cfg.flat_limit)
    if not plan:
        return painted_frame(rgb, np.ones_like(alpha), cfg)
    ink, paint = separate.split(u, plan['half'], plan['ink'])
    lines, solids = [], []
    if ink.any():
        page = separate.ink_on_paper(ink, plan['ink'])
        try:
            (paper, lines, _, solids, _), _ = trace_frame(page, np.ones_like(ink), Options(
                cfg, color_mode='LINES', video_mode='INK', weight=cfg.weight * 1.02))
            clean_ink_edges(lines, paper)
        except ValueError as exc:
            if not str(exc).startswith(_EMPTY):
                raise
    table = separate.paint_table(tuple(map(tuple, plan['colors'])))
    fills = solids + precision.marks(paint, table)
    return None, lines, palette(lines, cfg.colors) if lines else [], fills, palette(fills, max(1, len(fills))) if fills else []


def trace_frame(rgb, alpha, cfg):
    if cfg.color_mode == 'SPLIT' and cfg.video_mode != 'EDGE':
        return split_frame(rgb, alpha, cfg), 'Split Lines and Color'
    if cfg.color_mode == 'PLUS' and cfg.video_mode != 'EDGE':
        return painted_frame(rgb, alpha, cfg), 'Flat Colors Plus'
    if cfg.color_mode == 'FLAT' and cfg.video_mode != 'EDGE':
        lines, fills = flat_frame(rgb, alpha, cfg)
        return (None, order(lines, cfg.order) if lines else [], palette(lines, cfg.colors), fills, palette(fills, max(1,len(fills)))), 'Flat Colors'
    rgb = prepare_paper(rgb, alpha, cfg)
    mode = cfg.video_mode
    if mode != 'EDGE':
        limits = [cfg.threshold]
        if mode == 'AUTO':
            limits.extend(t for t in (.30, .40, .52, .65, .78, .90) if t > cfg.threshold + .005)
        for i, t in enumerate(limits):
            try:
                result = trace(rgb, alpha, Options(cfg, threshold=t))
                return result, ('Ink %.2f' % t if i else '')
            except ValueError as exc:
                if mode != 'AUTO':
                    raise
                if str(exc).startswith(_EMPTY):
                    if not i:
                        raise
                    break
                if not str(exc).startswith(_DENSE):
                    raise
    if alpha.min() < 1:
        rgb = rgb * alpha[:, :, None] + (1 - alpha[:, :, None])
    attempts = [(cfg.edge_limit, cfg.edge_blur)]
    if mode == 'AUTO':
        attempts.extend([(max(.08, cfg.edge_limit), max(3, cfg.edge_blur)),
                         (max(.15, cfg.edge_limit), max(5, cfg.edge_blur))])
    for limit, blur in attempts:
        try:
            lines = outlines(rgb, Options(cfg, fine=False, edge_limit=limit, edge_blur=blur))
        except ValueError as exc:
            if mode != 'AUTO' or not str(exc).startswith(_DENSE):
                raise
            continue
        if not lines:
            break
        if cfg.order != 'TOP':
            lines = order(lines, cfg.order)
        return (None, lines, [lines[0]['color']], [], []), ('Outlines' if mode == 'AUTO' else '')
    if mode == 'AUTO':
        return (None, [], [], [], []), 'Blank after fallback'
    raise ValueError('No strokes found. Lower the outline contrast')


def clean_ink_edges(lines, paper):
    """Turn paper mixed into narrow strokes into transparency, keeping the ink color.

    A line thinner than a pixel is sampled together with the paper around it.
    The result looks the same on paper, without white specks over dark paint.
    """
    if paper is None or np.min(paper) < .93:
        return
    strokes = [line for line in lines if line.get('tint') is not None and 'alpha' not in line and len(line['tint'])]
    refs = []
    for line in strokes:
        # The strongest quarter of a stroke is the least affected by the paper.
        ink = np.linalg.norm(paper - line['tint'], axis=1) / 1.73205
        refs.append(np.median(line['tint'][ink >= np.percentile(ink, 75)], axis=0))
    solid = [np.linalg.norm(paper - ref) / 1.73205 > .6 for ref in refs]
    # Pigments found elsewhere on the page, for strokes that are pale from end to end.
    page = []
    for k in sorted(np.flatnonzero(solid), key=lambda k: -len(strokes[k]['p'])):
        if len(page) < 12 and min((np.linalg.norm(refs[k] - ink) for ink in page), default=1.) > .12:
            page.append(refs[k])
    page.sort(key=lambda ink: -np.linalg.norm(paper - ink))
    for line, ref, own in zip(strokes, refs, solid):
        tint = line['tint']
        if own and np.median(line['width']) < 2.4:
            # A hairline may never reach full ink. Use the same pigment at full strength.
            for ink in page:
                delta = paper - ink
                white = (ref - ink) @ delta / (delta @ delta)
                if white > 0. and np.max(np.abs(ref - ink - white * delta)) < .045:
                    ref = ink
                    break
        color = tint.copy()
        opacity = np.ones(len(tint), dtype=np.float32)
        best = np.full(len(tint), .045)
        for ink in [ref] if own else page:
            delta = paper - ink
            white = (tint - ink) @ delta / (delta @ delta)
            # A different hue is not diluted ink. Leave it alone.
            error = np.max(np.abs(tint - ink - white[:, None] * delta), axis=1)
            use = (line['width'] < 2.4) & (white > .12) & (white < .97) & (error < best)
            color[use] = ink
            opacity[use] = 1. - white[use]
            best[use] = error[use]
        if opacity.min() < 1.:
            line['tint'] = color.clip(0., 1.)
            line['alpha'] = opacity
            line['color'] = np.median(line['tint'], axis=0)


def sample_frame(rgb, alpha, cfg):
    try:
        (paper, lines, _, fills, _), note = trace_frame(rgb, alpha, cfg)
        inks = getattr(cfg, 'inks', None)
        if inks:
            lines, fills = split_inks(rgb, lines, fills, inks)
            lines, fills = ([m for m in marks if inks[m['ink']]['keep']] for marks in (lines, fills))
        elif cfg.color_mode == 'LINES' and getattr(cfg, 'clean_edges', False):
            clean_ink_edges(lines, paper)
        return lines, fills, note
    except ValueError as exc:
        if str(exc).startswith(_EMPTY):
            return [], [], ''
        if str(exc).startswith('Too much ink'):
            raise ValueError('Too much ink coverage. Choose Auto or Outlines, or raise Threshold.') from exc
        raise

# --- Line drawings with one ink per character ---

def ink_density(u):
    """Return how much each pixel darkens the paper around it, per channel."""
    u = u.astype(np.float32)
    paper = u
    # Close dark marks up to twelve pixels wide. A gray backdrop stays as paper.
    for pick in (np.maximum, np.minimum):
        for axis in (0, 1):
            for step in (1, 2, 3):
                pads = [(0, 0)] * 3
                pads[axis] = (step, step)
                t = np.pad(paper, pads, mode='edge')
                lo, hi = (t[:-2 * step], t[2 * step:]) if axis == 0 else (t[:, :-2 * step], t[:, 2 * step:])
                paper = pick(paper, pick(lo, hi))
    # Paper is never this dark or saturated: it is the middle of a solid ink mark.
    paper = np.where(paper.min(2, keepdims=True) < .3, 1, paper)
    return np.clip(1 - u / np.maximum(paper, .02), 0, 1)


def find_inks(frames, limit=8):
    """List the ink colors of a line drawing, most used first.

    A faint or antialiased line is the same ink mixed with paper. Only the
    direction away from paper identifies it, so all its shades fall together.
    """
    points, colors = [], []
    for u in frames:
        v = ink_density(u)
        amount = np.linalg.norm(v, axis=2)
        keep = amount > .45
        points.append(v[keep])
        colors.append(u[keep])
    v, c = np.concatenate(points), np.concatenate(colors)
    if not len(v):
        return []
    amount = np.linalg.norm(v, axis=1)
    way = v / amount[:, None]
    weight = amount ** 2
    total = weight.sum()
    cell = np.rint(way * 12).astype(int) @ (1, 13, 169)
    inks = []
    left = weight.copy()
    while len(inks) < limit:
        best = np.bincount(cell, left).argmax()
        pick = (cell == best) & (left > 0)
        if left[pick].sum() < .002 * total:
            break
        axis = (way[pick] * left[pick, None]).sum(0)
        for _ in range(4):
            axis /= np.linalg.norm(axis)
            near = (way @ axis > .970) & (left > 0)
            axis = (way[near] * left[near, None]).sum(0)
        axis /= np.linalg.norm(axis)
        near = (way @ axis > .955) & (left > 0)
        share = left[near].sum() / total
        left[near] = 0
        strong = near & (amount >= np.percentile(amount[near], 80))
        if share > .008:
            color = np.median(c[strong], axis=0)
            one = dict(way=axis, amount=float(np.median(amount[strong])))
            # The same ink reads differently over white and over a gray backdrop.
            same = next((k for k in inks if np.linalg.norm(k['color'] - color) < .16), None)
            if same:
                same['ways'].append(one)
                same['share'] += float(share)
            else:
                inks.append(dict(color=color, ways=[one], share=float(share)))
    return sorted(inks, key=lambda k: -k['share'])


def smooth_run(a, size):
    total = np.pad(np.cumsum(np.pad(a, ((size, size), (0, 0)), mode='edge'), axis=0), ((1, 0), (0, 0)))
    return total[2 * size + 1:] - total[:-2 * size - 1]


def split_inks(u, lines, fills, inks):
    """Cut traced marks where the ink changes and tag every piece with its ink."""
    v = ink_density(u)
    page = np.clip(1 - u, 0, 1)
    ways = np.array([way['way'] for k in inks for way in k['ways']])
    full = np.array([way['amount'] for k in inks for way in k['ways']])
    owner = np.array([g for g, k in enumerate(inks) for _ in k['ways']])
    h, w = u.shape[:2]

    def read(p):
        x, y = np.rint(p[:, 0]).astype(int), np.rint(p[:, 1]).astype(int)
        # The strongest neighbor is the center of the line.
        best = np.zeros((len(p), 3))
        top = np.full(len(p), -1.)
        for j in (0, -1, 1):
            for i in (0, -1, 1):
                q = v[(y + j).clip(0, h - 1), (x + i).clip(0, w - 1)]
                s = np.linalg.norm(q, axis=1)
                use = s > top + (.02 if i or j else 0)
                best[use], top[use] = q[use], s[use]
        # Wide solid marks look like paper to the local estimate.
        flat = top < .12
        best[flat] = page[y.clip(0, h - 1), x.clip(0, w - 1)][flat]
        return best
    out = []
    for mark in lines:
        p = mark['p']
        q = read(p)
        amount = np.linalg.norm(q, axis=1)
        step = np.r_[0, np.hypot(*np.diff(p, axis=0).T)]
        along = np.cumsum(step)
        score = smooth_run(q, 2) @ ways.T
        way = score.argmax(1)
        label = owner[way]
        cuts = np.r_[0, np.flatnonzero(np.diff(label)) + 1, len(p)]
        width = np.broadcast_to(mark['width'], len(p))
        runs = [[a, b, label[a]] for a, b in zip(cuts[:-1], cuts[1:])]
        # A crossing or a noisy end is not a change of ink.
        while len(runs) > 1:
            size = [along[b - 1] - along[a] + 1 for a, b, _ in runs]
            i = int(np.argmin(size))
            if size[i] > max(7., 3.5 * width.mean()):
                break
            a, b, _ = runs[i]
            sides = [j for j in (i - 1, i + 1) if 0 <= j < len(runs)]
            j = max(sides, key=lambda j: size[j])
            runs[j][0], runs[j][1] = min(runs[j][0], a), max(runs[j][1], b)
            del runs[i]
            k = 0
            while k + 1 < len(runs):
                if runs[k][2] == runs[k + 1][2]:
                    runs[k][1] = runs.pop(k + 1)[1]
                else:
                    k += 1
        for a, b, g in runs:
            if len(runs) > 1:
                b = min(len(p), b + 1)
            if b - a < 2:
                continue
            m = {k: x for k, x in mark.items() if k not in ('tint', 'alpha')}
            m.update(p=p[a:b], width=width[a:b].copy(), color=np.asarray(inks[g]['color']), ink=int(g),
                     alpha=np.clip(amount[a:b] / full[way[a:b]], .08, 1).astype(np.float32))
            out.append(m)
    spots = []
    for mark in fills:
        q = read(mark['p']).mean(0)
        way = page[tuple(np.rint(mark['p'].mean(0)).astype(int).clip(0, (w - 1, h - 1))[::-1])]
        g = int(owner[(ways @ (way if np.linalg.norm(way) > .3 else q)).argmax()])
        spots.append(dict(mark, color=np.asarray(inks[g]['color']), ink=g))
    settle_specks(out, inks, u.shape)
    return out, spots


def settle_specks(marks, inks, shape):
    """Give a stray speck the ink it touches when nothing of its own ink is around."""
    h, w = shape[:2]
    size = [float(np.hypot(*np.diff(m['p'], axis=0).T).sum()) for m in marks]
    small = [m for m, n in zip(marks, size) if n < 14]
    if not small:
        return
    near, far = [], []
    for g in range(len(inks)):
        seen = np.zeros((h, w), np.uint8)
        for m, n in zip(marks, size):
            if n >= 14 and m['ink'] == g:
                x, y = np.rint(m['p']).astype(int).T
                seen[y.clip(0, h - 1), x.clip(0, w - 1)] = 1
        near.append(grow(seen, 4, True))
        far.append(grow(near[-1], 8, True))
    for m in small:
        x, y = np.rint(m['p']).astype(int).T
        x, y = x.clip(0, w - 1), y.clip(0, h - 1)
        if far[m['ink']][y, x].any():
            continue
        touch = [float(seen[y, x].mean()) for seen in near]
        g = int(np.argmax(touch))
        if touch[g] > .3:
            m.update(ink=g, color=np.asarray(inks[g]['color']))


# --- Flat color artwork: classify the surface before tracing the ink ---

def flat_palette(u):
    """Estimate stable colors from locally uniform pixels, ignoring edge blends."""
    center = u[1:-1:3, 1:-1:3]
    samples = center.astype(np.int16)
    ok = np.ones(center.shape[:2], bool)
    for dy, dx in ((0, 1), (2, 1), (1, 0), (1, 2)):
        neighbor = u[dy::3, dx::3][:len(center), :center.shape[1]]
        ok &= np.max(abs(samples - neighbor), axis=2) <= 6
    a = samples[ok]
    if not len(a):
        return np.array([[255, 255, 255]], np.float32), 0.
    ids = (a.astype(np.int32) >> 3) @ np.array([1024, 32, 1], np.int32)
    count = np.bincount(ids, minlength=32768)
    sums = np.array([np.bincount(ids, weights=v, minlength=32768) for v in a.T]).T
    active = np.flatnonzero(count >= 3)
    means = sums[active] / count[active, None]
    counts = count[active].copy()
    colors = []
    for _ in range(48):
        if not len(counts):
            break
        k = counts.argmax()
        if counts[k] < max(7, len(a) * .000045):
            break
        group = np.sum((means - means[k]) ** 2, axis=1) < 14**2
        color = np.average(means[group], axis=0, weights=counts[group])
        counts[group] = 0
        if color.max() >= 18:
            colors.append(color)
    return np.array(colors or [[255, 255, 255]], np.float32), ok.mean()


def color_regions(labels, colors, scale, cfg, overlap=None):
    """Follow all exterior rings, keeping nested islands above their parent."""
    edges = defaultdict(list)
    h, w = labels.shape
    padded = np.pad(labels, 1, constant_values=255)
    stride = w + 1
    for side, a, b in ((padded[:-2, 1:-1], 0, 1), (padded[1:-1, 2:], 1, stride + 1),
                       (padded[2:, 1:-1], stride + 1, stride), (padded[1:-1, :-2], stride, 0)):
        y, x = np.where(labels != side)
        if len(y) > 400000:
            raise ValueError('Too many color edges. Use Automatic or lower the resolution.')
        for k, point in zip(labels[y, x].tolist(), (y * stride + x).tolist()):
            edges[k].append((point + a, point + b))
    shapes = []
    for k, segments in edges.items():
        links = defaultdict(list)
        for a, b in segments:
            links[a].append(b)
        while links:
            start = point = next(reversed(links))
            ring = []
            while point in links:
                ring.append(point)
                stack = links[point]
                nxt = stack.pop()
                if not stack:
                    del links[point]
                point = nxt
                if point == start:
                    break
            if len(ring) < (8 if overlap is not None else 12):
                continue
            y, x = np.divmod(np.asarray(ring), stride)
            area = x[:-1] @ y[1:] - y[:-1] @ x[1:] + x[-1]*y[0] - x[0]*y[-1]
            if area < 2 * max(3, min(6 if overlap is not None else 22, cfg.area / scale**2)):
                continue
            if colors[k].min() > 248 and area > w*h and (x.min() == 0 or y.min() == 0):
                continue
            p = np.column_stack((x, y)).astype(float) * scale - .5
            if overlap is None:
                q = simplify_ring(blur(p, 3, True)[::2], .56 * scale)
            else:
                allowed, white = overlap
                if allowed is not None and colors[k].min() < 245:
                    p = underlap_contour(p, allowed, white)
                q = simplify_ring(blur(p, 2, True)[::2], .44 * scale)
            if len(q) >= 3:
                shapes.append((area, dict(p=q, width=np.ones(len(q)), color=colors[k]/255., paint=True)))
    return [s for _, s in sorted(shapes, key=lambda pair: -pair[0])]


def flat_frame(rgb, alpha, cfg):
    if alpha.min() < 1:
        rgb = rgb * alpha[..., None] + (1 - alpha[..., None])
    u = (rgb * 255 + .5).astype(np.uint8)
    colors, _ = flat_palette(u)
    # A lookup table keeps classification independent of the number of pixels.
    codes = np.indices((32, 32, 32), dtype=np.float32).reshape(3, -1).T * 8 + 3.5
    distances = np.full(len(codes), 1e6, np.float32)
    lut = np.zeros(len(codes), np.uint8)
    for j, c in enumerate(colors):
        delta = np.sum((codes - c)**2, axis=1)
        closer = delta < distances
        lut[closer] = j
        distances[closer] = delta[closer]
    lut[distances > 21**2] = 255
    peak = np.maximum(np.maximum(u[:, :, 0], u[:, :, 1]), u[:, :, 2])
    ids = (u[:, :, 0].astype(np.uint16) >> 3) * 1024 + (u[:, :, 1].astype(np.uint16) >> 3) * 32 + (u[:, :, 2] >> 3)
    labels = lut[ids]
    labels[peak < 17] = 255
    labels[grow(labels, 1, False) != grow(labels, 1, True)] = 255
    for _ in range(9):
        labels = np.where(labels == 255, grow(labels, 1, False), labels)
    labels[labels == 255] = 0
    local = colors.max(1)[labels]
    # Dark, wide silhouettes are solid shapes. Narrow ink stays editable.
    core = grow(grow(peak < 17, 5, False), 5, True)
    labels[core] = len(colors)
    colors = np.vstack((colors, np.zeros((1, 3), np.float32)))
    signal = np.clip(1. - peak / np.maximum(1., local), 0., 1.)
    signal[core] = 0.
    # Recover translucent pencil on gray fields and thin compressed diagonals.
    gray = np.ptp(u[::6, ::6], axis=2)
    graphite = np.mean(gray > 30) < .002
    if graphite:
        contrast = grow(peak, 3, True).astype(np.int16) - peak
        mask = ((contrast > 32) & (peak < 166) & (signal > .12)) | (peak < 55)
    else:
        mask = ((signal > .35) & (peak < 108)) | (peak < 17)
    mask &= ~core
    # Crop the blank paper before walking components.
    nonwhite = (colors.min(1)[labels] < 248) | mask
    yy, xx = np.flatnonzero(nonwhite.any(1)), np.flatnonzero(nonwhite.any(0))
    if not len(xx):
        return [], []
    left, top = max(0, xx[0]-3), max(0, yy[0]-3)
    crop = np.s_[top:yy[-1]+4, left:xx[-1]+4]
    fills = color_regions(labels[crop], colors, 1, cfg)
    for mark in fills:
        mark['p'] += (left, top)
    h, w = labels.shape
    edge = np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    key = np.bincount(edge).argmax()
    if colors[key].min() < 245 and (edge == key).mean() > .47:
        rect = np.array([[-.5, -.5], [w-.5, -.5], [w-.5, h-.5], [-.5, h-.5]])
        fills.insert(0, dict(p=rect, width=np.ones(4), color=colors[key]/255., paint=True))
    lines = []
    mask = mask[crop]
    # Distance to the paper gives a variable diameter without thickening junctions.
    depth = mask.astype(np.uint8)
    interior = mask
    for _ in range(10):
        interior = grow(interior, 1, False)
        if not interior.any():
            break
        depth += interior
    skel = thin(mask)
    for path in chains(skel, rgb[crop], cfg):
        x, y = path.astype(int).T
        radius = depth[y, x].astype(np.float32)
        width = np.clip(1.75 * radius + .05, .6, cfg.max_width)
        width = blur(width, 2)
        q = blur(path, min(3, cfg.smooth)) + (left, top)
        index = np.unique(np.r_[np.arange(0, len(q), 2), len(q)-1])
        lines.append(dict(p=q[index], width=width[index]*cfg.weight, color=(np.full(3, np.percentile(peak[crop][y, x], 25)/255.) if graphite else np.zeros(3)), length=len(path)))
    return lines, fills



def split_flat_ink(u):
    """Estimate pigment under dark ink and return a soft coverage map."""
    h, w = u.shape[:2]
    colors, _ = flat_palette(u)
    peak = u.max(2).astype('int16')

    # Broad black interiors survive erosion. Keep thin branches out of the paint mask.
    dark = peak < 40
    core = grow(dark, 4, False)
    solid = grow(core, 4, True) & dark
    for _ in range(2):
        solid = grow(solid, 1, True) & (peak < 62)

    # Find valleys with bright shoulders on opposite sides in four directions.
    p = np.pad(peak, 6, mode='edge')
    shoulder = np.zeros_like(peak)
    for dy, dx in [(1, 0), (0, 1), (1, 1), (1, -1)]:
        lo = hi = peak
        for i in range(1, 7):
            a, b = (i * dy, i * dx)
            lo = np.maximum(lo, p[6 + a:6 + a + h, 6 + b:6 + b + w])
            hi = np.maximum(hi, p[6 - a:6 - a + h, 6 - b:6 - b + w])
        shoulder = np.maximum(shoulder, np.minimum(lo, hi))
    valley = shoulder - peak

    # Quantize confident seeds only. Keep thin color ridges between strokes.
    codes = np.indices((32, 32, 32), dtype=np.float32).reshape(3, -1).T * 8 + 3.5
    lut = np.zeros(len(codes), np.uint8)
    dist = np.full(len(codes), 1000000.0)
    for j, c in enumerate(colors):
        err = ((codes - c) ** 2).sum(1)
        lut[err < dist] = j
        dist = np.minimum(err, dist)
    ids = (u[:, :, 0].astype('uint16') >> 3) * 1024 + (u[:, :, 1].astype('uint16') >> 3) * 32 + (u[:, :, 2] >> 3)
    lab = lut[ids]
    unknown = (dist[ids] > 21 ** 2) | (peak < 42) | (valley > 22) & (peak < 145)

    # Require local support for pigments near antialiased ink.
    edge = grow(lab, 1, True) != grow(lab, 1, False)
    dark_seed = (peak < 80) & ~grow(peak < 80, 5, False)
    unknown |= edge & (valley > 9) | dark_seed
    lab[unknown] = 255
    lab[solid] = len(colors)
    colors = np.vstack([colors, [0, 0, 0]]).astype('float32')

    # Expand adjacent paint until meeting the opposite side.
    for _ in range(24):
        y, x = np.where(lab == 255)
        if not len(y):
            break
        pad = np.pad(lab, 1, mode='edge')
        nb = np.stack([pad[y + i, x + j] for i, j in [(0, 1), (2, 1), (1, 0), (1, 2)]])
        votes = np.stack([(nb == k).sum(0) for k in nb])
        votes[nb == 255] = 0
        lab[y, x] = nb[votes.argmax(0), np.arange(len(x))]
    lab[lab == 255] = 0

    # Remove narrow false colors with no flat interior near the ink.
    for radius in (2, 1, 1):
        y, x = np.where((grow(lab, 1, True) != grow(lab, 1, False)) & ~solid)
        pad = np.pad(lab, radius, mode='edge')
        nb = np.stack([pad[y + i, x + j] for i in range(2 * radius + 1) for j in range(2 * radius + 1)])
        votes = np.stack([(nb == k).sum(0, dtype=np.uint8) for k in range(len(colors) - 1)])
        win = votes.argmax(0)
        ok = (votes.max(0) > len(nb) * 0.48) & (votes.max(0) > (nb == lab[y, x]).sum(0))
        lab[y[ok], x[ok]] = win[ok]
    paint = colors[lab]

    # Black pigment coverage estimated against the reconstructed local substrate.
    opacity = np.clip(1 - (u * paint).sum(2) / np.maximum(1, (paint ** 2).sum(2)), 0, 1)
    ink = (valley > 8) & (opacity > 0.085) | (peak < 65) & (opacity > 0.18)
    ink &= (lab != len(colors) - 1) & ~solid
    opacity[~ink] = 0
    return (lab, colors, opacity)


def sealed_paint(labels, colors, rgb, cfg):
    """Cover seams only where the source confirms an opaque painted surface."""
    paper = colors.min(1)[labels] > 245
    if paper.all():
        return color_regions(labels, colors, 1, cfg)

    # Work on a private label map. Never feed these corrections into the ink pass.
    labels = labels.copy()
    # Do not pull colors over a real white contour, even on compressed footage.
    white = rgb.min(2) > .94
    peak = rgb.max(2)
    if white.any() and (colors.min(1) > 245).any():
        labels[white] = int(colors.min(1).argmax())
        paper[white] = True
    opaque = (peak < .84) & ~white
    # Recover paint under dark edge pixels misassigned to paper. A white
    # opening in the source is a hard stop, even if it is only one pixel wide.
    for _ in range(5):
        y, x = np.where(paper & opaque & grow(~paper, 1, True))
        if not len(y):
            break
        nearby = np.pad(np.where(paper, 255, labels), 1, mode='edge')
        choices = np.stack([nearby[y+i, x+j] for i, j in (
            (0, 1), (2, 1), (1, 0), (1, 2), (0, 0), (0, 2), (2, 0), (2, 2))])
        votes = np.stack([(choices == k).sum(0) for k in choices])
        votes[choices == 255] = 0
        labels[y, x] = choices[votes.argmax(0), np.arange(len(x))]
        paper[y, x] = False


    # Allow one side of a join to extend under its neighbor. The
    # source mask prevents overlap into the sky or white gaps between planks.
    # Skip offsetting boundaries already backed by a full-frame pigment.
    border = np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    key = np.bincount(border).argmax()
    if colors[key].min() < 245 and (border == key).mean() > .47 and paper.mean() < .5:
        return color_regions(labels, colors, 1, cfg, overlap=(None, white))
    painted = ~paper & (peak < .90)
    return color_regions(labels, colors, 1, cfg, overlap=(painted, white))


def underlap_contour(points, allowed, white):
    """Offset an interior edge outward before simplification, without adding curves."""
    tangent = np.roll(points, -2, axis=0) - np.roll(points, 2, axis=0)
    normal = np.column_stack((tangent[:, 1], -tangent[:, 0]))
    normal /= np.maximum(1., np.linalg.norm(normal, axis=1))[:, None]
    h, w = allowed.shape
    x, y = np.floor(points + .5 + normal * .8).astype(int).T
    valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
    valid &= allowed[y.clip(0, h-1), x.clip(0, w-1)]
    # Limit the overlap to confirmed foreground. Recheck at the end of
    # the offset so a diagonal cannot slip into a neighboring white pixel.
    x, y = np.floor(points + .5 + normal * 1.18).astype(int).T
    valid &= allowed[y.clip(0, h-1), x.clip(0, w-1)]
    x, y = np.floor(points + .5 + normal * .52).astype(int).T
    exterior = white[y.clip(0, h-1), x.clip(0, w-1)]
    offset = np.where(exterior, -.19, np.where(valid, 1.08, .10))
    return points + normal * offset[:, None]


def painted_frame(rgb, alpha, cfg):
    """Trace reconstructed paint separately from ink on a white substrate."""
    if alpha.min() < 1:
        rgb = rgb * alpha[..., None] + (1 - alpha[..., None])
    labels, colors, signal = split_flat_ink((rgb * 255 + .5).astype(np.uint8))
    fills = sealed_paint(labels, colors, rgb, cfg)
    # On a colored background, seams between independently simplified
    # polygons should reveal paper color rather than the white viewport.
    h, w = labels.shape
    border = np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1]))
    key = np.bincount(border).argmax()
    if (colors[key].min() < 245 and (border == key).mean() > .47
            and (colors.min(1)[labels] > 248).mean() < .5):
        rect = np.array([[-.5, -.5], [w-.5, -.5], [w-.5, h-.5], [-.5, h-.5]])
        fills.insert(0, dict(p=rect, width=np.ones(4), color=colors[key]/255., paint=True))
    lines = []
    if signal.any():
        white = np.repeat((1 - signal)[..., None], 3, axis=2)
        ink_cfg = Options(cfg, color_mode='LINES', fills=False, polarity='DARK', colors=1,
                          video_mode='INK', point_ink=False)
        try:
            _, lines, _, solids, _ = trace(white, np.ones_like(signal), ink_cfg)
            fills.extend(solids)
        except ValueError as exc:
            if not str(exc).startswith(_DENSE + _EMPTY):
                raise
            # Dense hatching can exceed the normal line-art stroke budget.
            mask = signal > cfg.threshold
            paths = chains(thin(mask), white, Options(ink_cfg, color_mode='FLAT'))
            lines = measured_ink(paths, signal, cfg, (0, 0))
            if lines:
                lines = order(lines, cfg.order)
        for line in lines:
            # Compensate for coverage lost to antialiasing thin GP lines.
            # Taper the correction away on thick strokes and keep the weight control linear.
            width = line['width'] / max(cfg.weight, 1e-6)
            line['width'] = (width + .28 * np.clip(4. - width, 0., 1.)) * cfg.weight
            c = float(np.mean(line['color'])) ** 1.55
            line['color'] = np.zeros(3)
            line.pop('tint', None)
            if c > .01:
                line['alpha'] = np.broadcast_to(line.get('alpha', 1.), (len(line['p']),)) * (1 - c)
    return None, lines, palette(lines, 1), fills, palette(fills, max(1, len(fills)))


def measured_ink(paths, signal, cfg, offset):
    """Estimate both edges independently without joining nearby hatching."""
    if not paths:
        return []
    curves = [blur(path, min(2, cfg.smooth)) for path in paths]
    points = np.concatenate(curves)
    tangent = np.concatenate([np.gradient(q, axis=0) for q in curves])
    normal = np.column_stack((-tangent[:, 1], tangent[:, 0]))
    normal /= np.maximum(.001, np.linalg.norm(normal, axis=1))[:, None]
    result = []
    # Bound temporary sampling arrays on complex frames.
    for start in range(0, len(points), 8192):
        q = points[start:start+8192]
        n = normal[start:start+8192]
        cutoff = np.clip(sample(signal, q) * .46, .225, .45)
        sides = []
        for sign in (-1, 1):
            d = np.arange(0, min(12., cfg.max_width * .5) + 1, .5)
            v = sample(signal, q[:, None, :] + n[:, None, :] * (sign * d[:, None]))
            k = np.argmax(np.column_stack((v < cutoff[:, None], np.ones(len(q), bool))), axis=1)
            k = np.clip(k, 1, len(d) - 1)
            rows = np.arange(len(q))
            a, b = v[rows, k-1], v[rows, k]
            sides.append(d[k-1] + .5 * np.clip((a-cutoff)/np.maximum(.001, a-b), 0, 1))
        l, r = sides
        result.append(2 * np.minimum(l, r) + np.minimum(1.45, abs(l-r)))
        q += n * np.clip((r-l)*.5, -.6, .6)[:, None]
    # At a T junction the normal may follow another line. Limit the
    # diameter to what the local ink footprint can actually contain.
    inside = signal > .32
    depth = np.zeros_like(signal, dtype=np.float32)
    for _ in range(7):
        inside = grow(inside, 1, False)
        if not inside.any():
            break
        depth += inside
    xy = np.concatenate(paths).astype(int)
    cap = 2.15 + 2.35 * depth[xy[:, 1], xy[:, 0]]
    widths = np.minimum(np.concatenate(result), cap)
    lines = []
    start = 0
    for curve in curves:
        end = start + len(curve)
        width = widths[start:end]
        mid = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(width, 3, mode='edge'), 7), axis=1)
        width = np.minimum(width, np.minimum(mid * 1.17 + .2, max(2., len(curve) * .65)))
        if len(width) > 8:
            for tip in (width, width[::-1]):
                tip[:3] = np.minimum(tip[:3], np.median(tip[3:8]) * 1.1 + .15)
        width = np.clip(blur(width, 2) * 1.015, .85, cfg.max_width)
        index = np.unique(np.r_[np.arange(0, len(curve), 2), len(curve)-1])
        lines.append(dict(p=points[start:end][index]+offset, width=width[index]*cfg.weight,
                          color=np.zeros(3), length=len(curve)))
        start = end
    return lines

