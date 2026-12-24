# SPDX-License-Identifier: GPL-3.0-or-later
"""Exchange complete strokes using numeric arrays only."""
import os
import json
import numpy as np


def _widths(mark):
    """Preserve scalar widths and avoid re-broadcasting per-point arrays."""
    width = mark['width']
    size = len(mark['p'])
    if isinstance(width, np.ndarray) and width.shape == (size,):
        return width
    return np.broadcast_to(width, (size,))


def publish(folder, index, header, lines, fills):
    # Lines precede fills. Flags encode solid, exact, detail, tint, paint, hole and alpha.
    marks = lines + fills
    payload = {'meta': np.array(json.dumps(header)), 'n': np.array(len(lines), dtype=np.int64)}
    if marks:
        payload.update(length=np.array([len(m['p']) for m in marks], dtype=np.int64),
                       points=np.concatenate([m['p'] for m in marks]),
                       widths=np.concatenate([_widths(m) for m in marks]),
                       colors=np.array([m['color'] for m in marks]),
                       flags=np.array([[bool(m.get(k)) for k in ('solid', 'exact', 'detail')] + ['tint' in m, bool(m.get('paint')), bool(m.get('hole')), 'alpha' in m] for m in marks]))
        if any('ink' in m for m in marks):
            payload['inks'] = np.array([m['ink'] for m in marks], dtype=np.int64)
        if any('alpha' in m for m in marks):
            payload['alpha'] = np.concatenate([m['alpha'] for m in marks if 'alpha' in m])
        if any('tint' in m for m in marks):
            payload['tints'] = np.concatenate([m['tint'] for m in marks if 'tint' in m])
    tmp = folder / 'pending.npz'
    np.savez(tmp, **payload)
    os.replace(tmp, folder / f'{index}.npz')


def unpack(path):
    with np.load(path, allow_pickle=False) as data:
        h = json.loads(str(data['meta']))
        n = int(data['n'])
        if 'length' not in data:
            return h, [], []
        p, w = data['points'], data['widths']
        t = data.get('tints')
        opacity = data.get('alpha')
        inks = data.get('inks')
        i = j = k = 0
        marks = []
        for size, c, flags in zip(data['length'], data['colors'], data['flags']):
            m = dict(p=p[i:i + size], width=w[i:i + size], color=c, solid=flags[0], exact=flags[1], detail=flags[2])
            if len(flags) > 4:
                m.update(paint=flags[4], hole=flags[5])
                if flags[6]:
                    m['alpha'] = opacity[k:k + size]
                    k += size
            if flags[3]:
                m['tint'] = t[j:j + size]
                j += size
            if inks is not None:
                m['ink'] = int(inks[len(marks)])
            marks.append(m)
            i += size
        return h, marks[:n], marks[n:]
