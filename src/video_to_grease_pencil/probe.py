# SPDX-License-Identifier: GPL-3.0-or-later
"""Sample movies in an isolated Blender session for the import dialogs."""
import importlib.util
import json
from pathlib import Path
import sys
import bpy
import numpy as np


def open_scene(w, h, fps, size):
    scene = bpy.context.scene
    r = scene.render
    scale = min(size / max(w, h), 1)
    r.resolution_x, r.resolution_y = max(4, round(w * scale)), max(4, round(h * scale))
    r.resolution_percentage = 100
    r.fps = max(1, round(fps))
    r.fps_base = r.fps / fps
    r.image_settings.file_format = 'PNG'
    r.image_settings.color_mode = 'RGB'
    r.image_settings.compression = 1
    r.dither_intensity = 0
    scene.view_settings.view_transform = 'Standard'
    return scene, r


def read_frame(scene, frame, path):
    r = scene.render
    scene.frame_set(frame)
    r.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(r.filepath, check_existing=False)
    try:
        buf = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(buf)
        return buf.reshape(r.resolution_y, r.resolution_x, 4)[::-1, :, :3]
    finally:
        bpy.data.images.remove(im)


def find_colors(folder, options):
    """List the ink colors used along a line drawing video."""
    spec = importlib.util.spec_from_file_location('psl_probe_tracing', Path(__file__).with_name('tracing.py'))
    tracing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tracing)
    w, h, fps, n = options['spec']
    first, last = options['range']
    scene, _ = open_scene(w, h, fps, 1920)
    scene.sequence_editor_create().strips.new_movie("Preview", options['paths'][0], 1, 1, fit_method='FIT')
    frames = sorted({round(first + (last - first) * x / 5) for x in range(6)})
    images = (read_frame(scene, f, folder / 'color.png') for f in frames)
    inks = [dict(color=k['color'].tolist(), share=k['share'], ways=[dict(way=x['way'].tolist(), amount=x['amount']) for x in k['ways']])
            for k in tracing.find_inks(images)]
    (folder / 'result.json').write_text(json.dumps(inks), encoding='utf8')


def probe(folder):
    options = json.loads((folder / 'request.json').read_text('utf8'))
    if 'range' in options:
        find_colors(folder, options)
        return
    w, h, fps, n = options['spec']
    scene, r = open_scene(w, h, fps, 512)
    frames = sorted({1 + round((n - 1) * x) for x in (.12, .48, .8)})
    scores = []
    for j, path in enumerate(options['paths']):
        seq = scene.sequence_editor_create()
        seq.strips.new_movie("Preview", path, 1, 1, fit_method='FIT')
        values = []
        for f in frames:
            rgb = read_frame(scene, f, folder / f'{j}_{f}.png')
            # Area and broad interiors distinguish gray fills from colored ink.
            mask = rgb.min(2) < .91
            interior = mask.copy()
            for axis in (0, 1):
                for step in (-2, 2):
                    interior &= np.roll(mask, step, axis)
            values.append(float(mask.mean() + 3 * interior.mean()))
        scores.append(values)
        scene.sequence_editor_clear()
    ranks = np.median(scores, axis=1)
    frame = frames[int(np.argmax(np.sum(scores, axis=0)))]
    result = dict(frame=frame, swap=bool(ranks[0] > ranks[1]),
                  unsure=bool(abs(ranks[0] - ranks[1]) < max(.02, max(ranks) * .17)))
    (folder / 'result.json').write_text(json.dumps(result), encoding='utf8')


if __name__ == '__main__':
    probe(Path(sys.argv[-1]))
