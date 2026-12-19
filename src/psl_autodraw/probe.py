# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample both movies in an isolated Blender session for the assignment dialog."""
import json
from pathlib import Path
import sys
import bpy
import numpy as np


def probe(folder):
    options = json.loads((folder / 'request.json').read_text('utf8'))
    w, h, fps, n = options['spec']
    scene = bpy.context.scene
    r = scene.render
    scale = min(512 / max(w, h), 1)
    r.resolution_x, r.resolution_y = max(4, round(w * scale)), max(4, round(h * scale))
    r.resolution_percentage = 100
    r.fps = max(1, round(fps))
    r.fps_base = r.fps / fps
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.compression = 1
    r.dither_intensity = 0
    scene.view_settings.view_transform = 'Standard'
    frames = sorted({1 + round((n - 1) * x) for x in (.12, .48, .8)})
    scores = []
    for j, path in enumerate(options['paths']):
        seq = scene.sequence_editor_create()
        seq.strips.new_movie("Preview", path, 1, 1, fit_method='FIT')
        values = []
        for f in frames:
            scene.frame_set(f)
            r.filepath = str(folder / f'{j}_{f}.png')
            bpy.ops.render.render(write_still=True)
            im = bpy.data.images.load(r.filepath, check_existing=False)
            try:
                buf = np.empty(len(im.pixels), np.float32)
                im.pixels.foreach_get(buf)
                rgb = buf.reshape(r.resolution_y, r.resolution_x, 4)[:, :, :3]
                # Area and broad interiors distinguish gray fills from colored ink.
                mask = rgb.min(2) < .91
                interior = mask.copy()
                for axis in (0, 1):
                    for step in (-2, 2):
                        interior &= np.roll(mask, step, axis)
                values.append(float(mask.mean() + 3 * interior.mean()))
            finally:
                bpy.data.images.remove(im)
        scores.append(values)
        scene.sequence_editor_clear()
    ranks = np.median(scores, axis=1)
    frame = frames[int(np.argmax(np.sum(scores, axis=0)))]
    result = dict(frame=frame, swap=bool(ranks[0] > ranks[1]),
                  unsure=bool(abs(ranks[0] - ranks[1]) < max(.02, max(ranks) * .17)))
    (folder / 'result.json').write_text(json.dumps(result), encoding='utf8')


if __name__ == '__main__':
    probe(Path(sys.argv[-1]))
