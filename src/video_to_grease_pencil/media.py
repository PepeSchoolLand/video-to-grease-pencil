# SPDX-License-Identifier: GPL-3.0-or-later
"""Read source media and map Video Editor strip properties across Blender versions."""
import json
import math
import os
from pathlib import Path
import bpy
import numpy as np


def read_pixels(path, limit):
    if not os.path.isfile(path):
        raise ValueError("Select a valid local image")
    img = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = img.size
        if min(w, h) < 3 or w * h > 64000000:
            raise ValueError("Choose an image at least 3 × 3 pixels and at most 64 megapixels")
        scale = min(1., limit / max(w, h))
        if scale < 1:
            w, h = max(3, round(w * scale)), max(3, round(h * scale))
            img.scale(w, h)
        a = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(a)
        a = a.reshape(h, w, 4)[::-1].copy()
        rgb = np.maximum(0, a[:, :, :3])
        if img.is_float:
            rgb = np.where(rgb <= .0031308, 12.92 * rgb, 1.055 * rgb**(1 / 2.4) - .055)
        return np.clip(rgb, 0, 1), a[:, :, 3]
    finally:
        bpy.data.images.remove(img)


# Prefer native strip properties and fall back to their pre-5.1 names.
_legacy_strip_names = {
    'left_handle': 'frame_final_start', 'right_handle': 'frame_final_end',
    'duration': 'frame_final_duration', 'content_duration': 'frame_duration',
    'content_start': 'frame_start', 'content_trim_start': 'animation_offset_start',
    'content_trim_end': 'animation_offset_end',
}


def strip_key(strip, key):
    return key if hasattr(strip, key) else _legacy_strip_names[key]


def strip_value(strip, key):
    return getattr(strip, strip_key(strip, key))


def set_strip_value(strip, key, value):
    setattr(strip, strip_key(strip, key), value)


def movie_info(path):
    if not os.path.isfile(path):
        raise ValueError("Select a local video file")
    clip = bpy.data.movieclips.load(path, check_existing=False)
    try:
        w, h = tuple(clip.size)
        fps, n = float(clip.fps), int(clip.frame_duration)
        if clip.source != 'MOVIE' or min(w, h) < 4 or n < 1 or fps <= 0 or not math.isfinite(fps):
            raise ValueError("Blender could not read this video. Try a constant frame rate H.264 MP4")
        return w, h, fps, n
    finally:
        bpy.data.movieclips.remove(clip)


import re

_IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.bmp', '.tga', '.tif', '.tiff', '.webp', '.exr', '.hdr', '.jp2'}
_IMAGE_GLOB = ';'.join('*' + x for x in sorted(_IMAGE_EXT))


def image_sort_key(name):
    parts = re.split(r'([0-9]+)', name.casefold())
    return tuple(int(v) if i % 2 else v for i, v in enumerate(parts)), name


def sequence_files(directory, selected):
    # A suffix can follow the last group of digits, as in 01_.png.
    folder = Path(directory)
    if not directory or not folder.is_dir():
        raise ValueError('Choose a valid image folder')
    names = set(selected)
    if any(Path(n).name != n or Path(n).suffix.lower() not in _IMAGE_EXT for n in names):
        raise ValueError('Select supported image files only')
    if not names:
        names = {p.name for p in folder.iterdir() if p.suffix.lower() in _IMAGE_EXT and not p.name.startswith('.') and p.is_file()}
    elif len(names) == 1:
        name = next(iter(names))
        match = re.fullmatch(r'(.*?)([0-9]+)([^0-9]*)', name)
        if match and (folder / name).is_file():
            rule = re.compile(re.escape(match[1]) + r'[0-9]+' + re.escape(match[3]), re.IGNORECASE)
            names = {p.name for p in folder.iterdir() if rule.fullmatch(p.name) and p.is_file()}
    if not names:
        raise ValueError('No images found in this folder')
    return sorted(names, key=image_sort_key)


def set_sequence(cfg, directory, selected):
    names = sequence_files(directory, selected)
    if len(names) > 1048574:
        raise ValueError('Too many files for the timeline')
    cfg.seq_dir = str(Path(directory).resolve())
    cfg.seq_names = json.dumps(names, ensure_ascii=False)
    cfg.seq_count = len(names)
    cfg.seq_label = names[0] if len(names) == 1 else names[0] + ' … ' + names[-1]
    cfg.seq_first = 1
    cfg.seq_last = 0
    cfg.source = 'SEQUENCE'
