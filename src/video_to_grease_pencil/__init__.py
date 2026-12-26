# SPDX-License-Identifier: GPL-3.0-or-later
"""Pepe-School-Land Video to Grease Pencil. User interface and conversion lifecycle."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, PointerProperty, StringProperty)
import numpy as np

from .drawing import (Book, record, attach_report, arrange, build, gp_data, group_curves, limited_slots, material,
                      pigment_name, put_frame, reuse_loaded, split_objects)
from .media import (_IMAGE_EXT, _IMAGE_GLOB, movie_info, read_pixels, set_sequence,
                    strip_value, set_strip_value)
from .tracing import trace_frame

SCHOOL_NAME = "Pepe-School-Land"
ADDON_NAME = SCHOOL_NAME + " Video to Grease Pencil"
VERSION = "0.5.21-beta"
VERSION_LABEL = VERSION.replace("-", " ")
SIDEBAR = "PSL Grease Pencil"
CONVERT_LABEL = SCHOOL_NAME + " · Convert to Grease Pencil"
DROP_LABEL = SCHOOL_NAME + " Convert to Grease Pencil"
PANEL_TITLE = ADDON_NAME + " " + VERSION_LABEL


def is_drawing(ob):
    # Keep recognizing objects saved before the extension was renamed.
    return any(ob.get(key) for key in (
        ADDON_NAME,
        "Pepe School Land Video to Grease Pencil",
        "Pepe Schoolland Video to Grease Pencil",
        "Pepe School Land Convert to Grease Pencil",
        "Pepe School Land Conver to Grease Pencil",
        "PSL AutoDraw",
    ))


# --- Single-image conversion ---

def generate(ctx, cfg, fit=False):
    """Trace a still and roll back newly created Blender data if drawing fails."""
    path = bpy.path.abspath(cfg.filepath)
    rgb, alpha = read_pixels(path, cfg.resolution)
    h, w = alpha.shape
    if min(w, h) < 4:
        raise ValueError("Image is too narrow")
    (_, lines, colors, fills, washes), note = trace_frame(rgb, alpha, cfg)
    if not lines and not fills and cfg.color_mode == 'FILLS':
        raise ValueError('No flat colors found on light paper. Try Automatic.')
    if not lines and not fills:
        raise ValueError('No drawing detected. Try lowering Contrast in Advanced Settings.')

    label = 'PSL • ' + bpy.path.display_name_from_filepath(path)[:40]
    data = gp_data().new(label)
    ob = bpy.data.objects.new(label, data)
    data.stroke_depth_order = '2D'
    dst = ctx.scene
    try:
        if cfg.material_mode == 'INDIVIDUAL':
            for c in colors:
                material(data, c, False, cfg, pigment_name(c))
            for c in washes:
                material(data, c, True, cfg, pigment_name(c))
        else:
            banks = [[], [], []]
            limited_slots(data, banks, lines, False, cfg)
            limited_slots(data, banks, fills, True, cfg)
        for s in lines:
            s.setdefault('slot', s['index'])
        for s in fills:
            s.setdefault('slot', len(colors) + s['index'])
        groups = group_curves(lines, fills, cfg, [])
        layers = {}
        labels = {}
        for k, (name, items) in enumerate(groups.items()):
            l = data.layers.new(name, set_active=True)
            layers[name] = l
            l.use_lights = False
            l.use_onion_skinning = False
            put_frame(l, cfg.start, items, h, w)
            if name in ('Lines', 'Drawing') or (name.startswith('Ink ') and name != 'Ink Details'):
                labels[k] = name
                for item in items:
                    item['group'] = k
                    item.setdefault('length', 0.)
        animated = [s for s in lines if 'group' in s] if cfg.layer_mode == 'COLOR' else groups.get('Drawing', groups.get('Lines', []))
        fill = layers.get('Fills') or layers.get('Color Fills') or layers.get('Background')
        last_layer = layers.get('Ink Details')
        arrange(data, layers)
        if lines:
            ob.active_material_index = lines[0]['slot']
        elif fills:
            ob.active_material_index = fills[0]['slot']
        dst.collection.objects.link(ob)
        ob['Strokes'], ob['Fills'] = len(lines), len(fills)
        ob[ADDON_NAME] = VERSION
        ob['Method'] = cfg.video_mode
        if note:
            attach_report(ob, [[cfg.start, cfg.start, note]])
        ob['Source Size'] = [w, h]
        ob['Fine Line'] = bool(cfg.fine and cfg.video_mode != 'EDGE' and note != 'Outlines')
        ob['Clean Junctions'] = bool(ob['Fine Line'] and cfg.clean)
        ob['Recovered Details'] = sum(bool(t.get('detail')) for t in lines)
        fps = dst.render.fps / dst.render.fps_base
        end = build(ob, animated, labels, fill, cfg, fps) if cfg.animate and lines else cfg.start
        if last_layer and cfg.animate:
            last_layer.opacity = 0
            last_layer.keyframe_insert('opacity', frame=end - 3)
            last_layer.opacity = 1
            last_layer.keyframe_insert('opacity', frame=end)
        ob['Focus Frame'] = end
        if not cfg.animate or not lines:
            ob['Drawing Start'] = ob['Drawing End'] = cfg.start
        if fit:
            fit_to_camera(dst, ob, cfg.start)
        select_drawing(ob, ctx.window)
        remember(dst, ob)
        if cfg.animate:
            dst.frame_end = max(dst.frame_end, end + round(fps))
        dst.frame_set(end)
        return ob
    except Exception:

        mats = list(data.materials)
        bpy.data.objects.remove(ob, do_unlink=True)
        gp_data().remove(data)
        for mat in mats:
            if not mat.users:
                bpy.data.materials.remove(mat)
        raise


def reset_metadata(self, context):
    self.video_info = ''
    self.video_in = 1
    self.video_out = 0


# --- Presets, controls and saved settings ---
# Quality changes tracing only. User presets also remember the method and line thickness.
_TRACE = ('resolution minimum smooth spacing angle pressure taper polarity threshold fine clean '
          'point_ink fine_floor details detail_size detail_power dots max_width jitter colors '
          'parallel fills area close fill_delta edge_limit edge_blur').split()
_MATERIAL_DEFAULTS = dict(layer_mode='SIMPLE', material_mode='PALETTE', max_ink_materials=4, max_fill_materials=8, flat_limit=40, material_prefix='Ref_', reuse_materials=False)
_STYLE = _TRACE + list(_MATERIAL_DEFAULTS) + ['weight', 'video_mode', 'color_mode', 'paper_mode', 'remove_guides']
_BALANCED = dict(resolution=1600, minimum=5, smooth=3, spacing=1.6,
                 fine_floor=.36, parallel=False, detail_size=18, edge_blur=2, edge_limit=.038)
_LEVELS = {
    'Draft': dict(_BALANCED, resolution=960, minimum=8, smooth=4, spacing=2.2, details=False, edge_blur=3),
    'Balanced': _BALANCED,
    'High Detail': {}}
_NOTES = {'Draft': 'Fast tests with fewer small strokes',
          'Balanced': 'Balance speed and detail',
          'High Detail': 'Default: finer lines, longer processing time'}


def level_values(cfg, name):
    return {k: _LEVELS[name].get(k, cfg.bl_rna.properties[k].default) for k in _TRACE}


def matches(cfg, values):
    return all(math.isclose(getattr(cfg, k), v, abs_tol=1e-6) if isinstance(v, float)
               else getattr(cfg, k) == v for k, v in values.items())


def current_level(cfg):
    return next((name for name in _LEVELS if matches(cfg, level_values(cfg, name))), 'Custom')


def preset_path():
    return Path(bpy.utils.user_resource('CONFIG')) / 'psl_grease_pencil_presets.json'


def read_styles():
    path = preset_path()
    if not path.exists():
        return {}
    styles = json.loads(path.read_text(encoding='utf8'))
    if not isinstance(styles, dict) or not all(isinstance(v, dict) for v in styles.values()):
        raise ValueError('Invalid preset collection')
    return styles


def write_styles(styles):
    path = preset_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, encoding='utf8', delete=False) as f:
        json.dump(styles, f, ensure_ascii=False, indent=2, allow_nan=False)
    tmp = Path(f.name)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


class PSL_OT_style(bpy.types.Operator):
    bl_idname = "psl.style"
    bl_label = "Tracing Preset"
    bl_description = "Change tracing settings without changing the source or timing"
    action: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    owner: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    title: StringProperty(name="Preset Name", maxlen=64, options={'SKIP_SAVE'})
    image: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        if self.action == 'SAVE':
            return context.window_manager.invoke_props_dialog(self, title='Save Tracing Preset', confirm_text='Save')
        if self.action == 'DELETE':
            return context.window_manager.invoke_confirm(self, event, title="Delete preset?",
                message=self.title, confirm_text="Delete")
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, 'title')
        self.layout.label(text="Includes tracing settings and line thickness.")

    def execute(self, context):
        try:
            scene = next((x for x in bpy.data.scenes if str(x.session_uid) == self.owner), None)
            if not scene or not scene.is_editable or _job:
                raise ValueError('Select an editable scene and finish the current conversion')
            cfg = scene.psl_auto
            name = self.title.strip()
            if self.action == 'LEVEL':
                values = level_values(cfg, name)
                cfg.base_level = name
            else:
                styles = read_styles()
                if self.action == 'SAVE':
                    if not name or name.casefold() in {s.casefold() for s in [*styles, *_LEVELS, 'Custom']}:
                        raise ValueError('Choose a unique preset name')
                    values = {k: getattr(cfg, k) for k in _STYLE}
                    styles[name] = values
                    write_styles(styles)
                    self.report({'INFO'}, 'Saved ' + name)
                elif self.action == 'DELETE':
                    del styles[name]
                    write_styles(styles)
                elif self.action == 'LOAD':
                    values = styles[name]
                    if 'split' in values:
                        values.setdefault('layer_mode', 'COLOR' if values.pop('split') else 'SIMPLE')
                    for key, value in _MATERIAL_DEFAULTS.items():
                        values.setdefault(key, value)
                    values.setdefault('color_mode', 'AUTO')
                    values.setdefault('parallel', False)
                    values.setdefault('paper_mode', 'AUTO')
                    values.setdefault('remove_guides', False)
                    if set(values) != set(_STYLE):
                        raise ValueError('Incompatible preset')
                else:
                    raise ValueError('Unknown preset action')
            if self.action in {'LEVEL', 'LOAD'}:
                before = {k: getattr(cfg, k) for k in values}
                try:
                    for k, v in values.items():
                        setattr(cfg, k, v)
                except Exception:
                    for k, v in before.items():
                        setattr(cfg, k, v)
                    raise
            if context.area:
                context.area.tag_redraw()
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc)[:180])
            return {'CANCELLED'}


def style_button(row, cfg, action, title='', text='', icon='NONE', active=False, image=False):
    row.operator_context = 'INVOKE_DEFAULT'
    op = row.operator('psl.style', text=text, icon=icon, depress=active)
    op.action = action
    op.owner = str(cfg.id_data.session_uid)
    op.title = title
    op.image = image


def fold(layout, cfg, key, title):
    box = layout.box()
    opened = getattr(cfg, key)
    box.prop(cfg, key, text=title, icon='TRIA_DOWN' if opened else 'TRIA_RIGHT', emboss=False)
    return box if opened else None


def draw_basic(layout, cfg, image=False):
    box = layout.box()
    box.row(align=True).prop(cfg, 'video_mode', expand=True)
    box.label(text={'AUTO': 'Adapts to each frame', 'INK': 'For drawings on a plain background',
                    'EDGE': 'For shaded or textured footage'}[cfg.video_mode])
    if cfg.video_mode != 'EDGE':
        box.prop(cfg, 'color_mode')
        if cfg.color_mode in {'FLAT', 'PLUS'}:
            box.label(text="Automatic palette for dark ink and solid colors")
        elif cfg.color_mode == 'SPLIT':
            box.label(text="Separates dark lines from color, then traces both")
    level = current_level(cfg)
    box.label(text='Detail' if level != 'Custom' else 'Detail · Custom')
    row = box.row(align=True)
    for name in _LEVELS:
        style_button(row, cfg, 'LEVEL', name, name, active=level == name)
    box.label(text=_NOTES.get(level, 'Using custom tracing settings'))
    box.prop(cfg, 'weight', text='Line Thickness', slider=True)


def draw_advanced(layout, cfg, image=False, live=False, reset='psl.autodraw_reset'):
    box = fold(layout, cfg, 'ui_advanced', 'Advanced Settings')
    if box is None:
        return
    if live:
        group = fold(box, cfg, 'ui_performance', 'Performance')
        if group is not None:
            group.prop(cfg, 'processing')
            if cfg.processing == 'PARALLEL':
                group.prop(cfg, 'parallel_workers')
            group.prop(cfg, 'frame_cache')
        box.prop(cfg, 'hold_mode')
        if cfg.live_preview:
            box.prop(cfg, 'follow_frame')
    ink = cfg.video_mode != 'EDGE'
    box.prop(cfg, 'layer_mode')
    group = fold(box, cfg, 'ui_detection', 'Detection')
    if group is not None:
        group.prop(cfg, 'paper_mode')
        group.prop(cfg, 'remove_guides')
        group.prop(cfg, 'resolution')
        group.prop(cfg, 'minimum')
        if ink:
            for k in ('polarity', 'threshold', 'fine'):
                group.prop(cfg, k)
            if cfg.fine:
                for k in ('clean', 'parallel', 'fine_floor', 'point_ink'):
                    group.prop(cfg, k)
            group.prop(cfg, 'details')
            if cfg.details:
                for k in ('detail_size', 'detail_power', 'dots'):
                    group.prop(cfg, k)
        if cfg.video_mode != 'INK':
            if ink:
                group.label(text='Outline fallback')
            group.prop(cfg, 'edge_limit')
            group.prop(cfg, 'edge_blur')
    group = fold(box, cfg, 'ui_stroke', 'Stroke')
    if group is not None:
        for k in ('angle', 'spacing', 'smooth', 'pressure', 'taper'):
            group.prop(cfg, k)
        if ink:
            group.prop(cfg, 'max_width')
            group.prop(cfg, 'jitter')
    if ink:
        group = fold(box, cfg, 'ui_colors', 'Color & Fills')
        if group is not None:
            for k in (('colors', 'fills') if cfg.color_mode == 'AUTO' else ('colors',)):
                group.prop(cfg, k)
            if cfg.fills or cfg.color_mode != 'AUTO':
                for k in ('area', 'close', 'fill_delta'):
                    group.prop(cfg, k)
    group = fold(box, cfg, 'ui_materials', 'Materials')
    if group is not None:
        group.prop(cfg, 'material_mode')
        if cfg.material_mode == 'PALETTE':
            group.prop(cfg, 'max_ink_materials')
            group.prop(cfg, 'flat_limit' if cfg.color_mode in {'FLAT', 'PLUS', 'SPLIT'} else 'max_fill_materials')
            if cfg.point_ink:
                group.label(text='Disable Per-Point Color for editable ink.')
        group.prop(cfg, 'material_prefix')
        group.prop(cfg, 'reuse_materials')
    group = fold(box, cfg, 'ui_styles', 'My Presets')
    if group is not None:
        try:
            styles = read_styles()
            for name, values in sorted(styles.items(), key=lambda x: x[0].casefold()):
                row = group.row(align=True)
                active = set(values) == set(_STYLE) and matches(cfg, values)
                style_button(row, cfg, 'LOAD', name, name, 'PRESET', active, image)
                style_button(row, cfg, 'DELETE', name, icon='X')
            style_button(group, cfg, 'SAVE', text='Save as Preset', icon='ADD', image=image)
        except (OSError, ValueError, TypeError):
            group.label(text='Cannot read presets', icon='ERROR')
    style_button(box, cfg, 'LEVEL', cfg.base_level, 'Restore ' + cfg.base_level, icon='LOOP_BACK')
    box.operator(reset, text='Reset All Settings', icon='FILE_REFRESH')


def range_control(box, cfg, prefix, hint=True):
    first, last = _RANGES[prefix]
    key = 'range_' + prefix
    box.prop(cfg, key, text='Range')
    if getattr(cfg, key) == 'CUSTOM':
        row = box.row(align=True)
        row.prop(cfg, first)
        row.prop(cfg, last)
        if hint:
            box.label(text='To 0 includes the last frame')


_RANGES = {'strip': ('strip_first', 'strip_last'), 'video': ('video_in', 'video_out'), 'seq': ('seq_first', 'seq_last')}


def range_property(prefix, label):
    first, last = _RANGES[prefix]
    key = 'custom_' + prefix

    def get_range(self):
        return int(self.get(key, False) or getattr(self, first) != 1 or getattr(self, last) != 0)

    def set_range(self, value):
        self[key] = bool(value)
        if not value:
            setattr(self, first, 1)
            setattr(self, last, 0)
    return EnumProperty(name="Range", items=[('ALL', label, 'Use the full range', 0),
                        ('CUSTOM', 'Custom', 'Set the first and last positions', 1)], get=get_range, set=set_range)


class PSL_Settings(bpy.types.PropertyGroup):
    base_level: StringProperty(default="High Detail", options={'HIDDEN'})
    range_strip: range_property('strip', 'Entire Strip')
    range_seq: range_property('seq', 'Entire Sequence')
    range_video: range_property('video', 'Entire Video')
    ui_report: BoolProperty(name='Auto Adjustments', options={'SKIP_SAVE'})
    ui_advanced: BoolProperty(name='Advanced Settings', options={'SKIP_SAVE'})
    ui_detection: BoolProperty(name='Detection', options={'SKIP_SAVE'})
    ui_stroke: BoolProperty(name='Stroke', options={'SKIP_SAVE'})
    ui_performance: BoolProperty(name='Performance', options={'SKIP_SAVE'})
    processing: EnumProperty(name='Processing', items=[('AUTO', 'Automatic', 'Choose workers based on resources and clip length'), ('SERIAL', 'Serial', 'Trace one drawing at a time'), ('PARALLEL', 'Parallel', 'Set the number of tracing processes')], default='AUTO')
    parallel_workers: IntProperty(name='Parallel Workers', min=0, max=6, default=0, description='0 for automatic, 1 for serial, 2 to 6 for parallel tracing')
    frame_cache: BoolProperty(name='Frame Cache', default=True, description='Reuse identical decoded drawings within this conversion')
    ui_materials: BoolProperty(name='Materials', options={'SKIP_SAVE'})
    material_mode: EnumProperty(name="Material Mode", default='PALETTE', items=[
        ('COMPACT', 'Compact', 'One ink and one fill material at most, with colors stored on the drawing'),
        ('PALETTE', 'Palette', 'Group similar pigments and limit material counts across frames'),
        ('INDIVIDUAL', 'Individual', 'Use the original per-color material allocation')])
    max_ink_materials: IntProperty(name="Max Ink Materials", default=4, min=1, max=24)
    flat_limit: IntProperty(name="Max Flat Colors", default=40, min=1, max=64)
    max_fill_materials: IntProperty(name="Max Fill Materials", default=8, min=1, max=64)
    material_prefix: StringProperty(name="Material Prefix", default="Ref_", maxlen=32)
    reuse_materials: BoolProperty(name="Reuse Existing Materials", default=False,
        description="Share compatible PSL materials. Editing a shared material affects every drawing using it")
    ui_colors: BoolProperty(name='Color & Fills', options={'SKIP_SAVE'})
    ui_styles: BoolProperty(name='My Presets', options={'SKIP_SAVE'})
    strip_first: IntProperty(name="From", default=1, min=1, max=1048574,
        description="The first visible frame after trimming is frame 1")
    strip_last: IntProperty(name="To", default=0, min=0, max=1048574,
        description="Include this position or use 0 to reach the right handle")

    strip_draw: BoolProperty(name="Animate Stroke by Stroke", default=False,
        description="Spread the strokes of a still image over the selected strip range")

    source: EnumProperty(name="Input", items=[('IMAGE', "Image", "Draw a single image"), ('VIDEO', "Video", "Convert video frames into drawings"), ('SEQUENCE', "Sequence", "Turn a series of images into Grease Pencil drawings")])
    seq_dir: StringProperty(name="Source Folder", subtype='DIR_PATH', options={'HIDDEN'})
    seq_names: StringProperty(default='[]', options={'HIDDEN'})
    seq_count: IntProperty(default=0, options={'HIDDEN'})
    seq_label: StringProperty(options={'HIDDEN'})
    seq_first: IntProperty(name="From", default=1, min=1, max=1048574, description="Position in the sorted list of images, starting at 1")
    seq_last: IntProperty(name="To", default=0, min=0, max=1048574, description="Last image to include. Use 0 for the end of the sequence")

    exposure: IntProperty(name="Frames per Image", default=1, min=1, max=1000, description="Use 1 for a drawing on every frame or 2 to hold each drawing for two frames")
    video_path: StringProperty(name="Video", subtype='FILE_PATH', update=reset_metadata)
    video_info: StringProperty(default='', options={'SKIP_SAVE'})
    video_in: IntProperty(name="From", default=1, min=1, max=1048574, description="First source frame, starting at 1")
    video_out: IntProperty(name="To", default=0, min=0, max=1048574, description="Last frame to include. Use 0 for the end of the video")
    camera_reference: BoolProperty(name="Use as Camera Background", default=True,
        description="After conversion, fit the original movie behind the drawing in the active camera")
    reference_alpha: FloatProperty(name="Reference Opacity", default=.45, min=0., max=1., subtype='FACTOR')
    live_preview: BoolProperty(name="Live Preview", default=True, description="Add editable frames while tracing")
    follow_frame: BoolProperty(name="Follow Frame", default=True, description="Move the playhead to the latest converted drawing")
    video_audio: BoolProperty(name="Include Audio", default=False,
        description="Link the original sound in the Video Editor when converting a video file")
    hold_mode: EnumProperty(name="Hold Drawings", default='AUTO', items=[
        ('AUTO', 'Auto', 'Hold exact repeats and ignore small compression differences on white video backgrounds'),
        ('EXACT', 'Exact Only', 'Hold only identical samples including transparency'),
        ('OFF', 'Off', 'Create a key for each sampled drawing')])
    video_step: IntProperty(name="Step", default=1, min=1, max=120, description="Draw every Nth frame while keeping the duration of the selected range")
    # Keep the numeric identifiers used by existing Blender files.
    color_mode: EnumProperty(name="Color Detection", default='AUTO', items=[
        ('AUTO', "Automatic", "Separate ink from flat color on light paper"),
        ('LINES', "Lines Only", "Keep ink and ink details without flat paint"),
        ('FILLS', "Fills Only", "Only extract flat color shapes on light paper"),
        ('FLAT', "Flat Colors", "Separate flat artwork and dark ink using an automatic palette"),
        ('PLUS', "Flat Colors Plus", "Reconstruct paint under ink and measure stroke edges at subpixel precision"),
        ('SPLIT', "Split Lines and Color", "Separate the ink from the paint before tracing them. Keeps outlines next to dark areas")])
    video_mode: EnumProperty(name="Method", default='AUTO', items=[
        ('AUTO', "Auto", "Try Ink, raise the threshold for dense frames, then try Outlines", 2),
        ('INK', "Ink", "Keep ink and fills on a uniform background", 0),
        ('EDGE', "Outlines", "Extract edges from shaded footage", 1)])
    edge_limit: FloatProperty(name="Contrast", default=0.03, min=.008, max=.45, precision=3, description="Lower to detect more edges or raise to clean up the background")
    edge_blur: IntProperty(name="Filtering", default=1, min=0, max=6, description="Smooth textures before detecting edges")

    filepath: StringProperty(name="Image", subtype='FILE_PATH')

    paper_mode: EnumProperty(name="Background Detection", default='AUTO', items=[
        ('AUTO', 'Auto', 'Neutralize a gray or black border around light paper without cropping'),
        ('CLEAN', 'Clean Paper', 'Also remove very light neutral shading and faint background artwork'),
        ('ORIGINAL', 'Original', 'Use the previous background handling, including black letterbox detection')])
    remove_guides: BoolProperty(name="Remove Frame Guides", default=False,
        description="Remove long red and cyan framing rules and interpolate across them")
    polarity: EnumProperty(name="Ink", items=[('AUTO', 'Color Contrast', 'Detect differences from the image border'),
        ('DARK', 'Dark', 'Dark lines on a light background'), ('LIGHT', 'Light', 'Light lines on a dark background')])
    threshold: FloatProperty(name="Threshold", default=.21, min=.02, max=.98, precision=2,
        description="Raise the required contrast against the paper to exclude shadows and background noise")
    resolution: IntProperty(name="Max Side (px)", default=2560, min=128, max=3072,
        description="Maximum length of the longest side during analysis, in pixels")
    minimum: IntProperty(name="Minimum Length", default=2, min=2, max=100, description="Discard strokes with a shorter centerline, measured in pixels")
    angle: FloatProperty(name="Continuity (°)", default=58., min=0., max=110., precision=0,
        description="Maximum turn at an intersection. Raise to connect more branches")
    smooth: IntProperty(name="Smoothing", default=2, min=0, max=24)
    spacing: FloatProperty(name="Spacing (px)", default=1.0, min=.7, max=12., description="Distance between points. Increase to simplify strokes")
    weight: FloatProperty(name="Thickness", default=1., min=.15, max=4.)
    fine: BoolProperty(name="Fine Line", default=True,
        description="Refine thin strokes, per-point color and small features")
    parallel: BoolProperty(name="Separate Fine Lines", default=True,
        description="Use a half-pixel grid to resolve close strokes on light paper. Slower on detailed drawings")
    clean: BoolProperty(name="Clean Junctions", default=True,
        description="Fit centerlines, tips and widths to the source and reduce specks at junctions. Takes longer")
    point_ink: BoolProperty(name="Per-Point Color", default=True, description="Preserve local ink variations. Disable to use palette materials only")
    fine_floor: FloatProperty(name="Relative Threshold", default=0.3, min=.12, max=1., subtype="FACTOR",
        description="Fraction of the main threshold used for faint strokes. Raise to reduce noise")
    details: BoolProperty(name="Preserve Details", default=True,
        description="Fit short, thick strokes to the local ink silhouette")
    detail_size: IntProperty(name="Size (px)", default=24, min=4, max=48,
        description="Maximum short stroke length or dot diameter in analysis pixels")
    detail_power: FloatProperty(name="Strength", default=1., min=0., max=1., subtype='FACTOR',
        description="Amount of rounded tips and dots to recover")
    dots: BoolProperty(name="Isolated Dots", default=True,
        description="Recover compact areas of at least nine pixels that thin down to a single point")
    max_width: IntProperty(name="Max Width (px)", default=24, min=3, max=80)
    pressure: FloatProperty(name="Variable Pressure", default=1., min=0., max=1., subtype='FACTOR')
    taper: FloatProperty(name="Taper Ends", default=.12, min=0., max=1., subtype='FACTOR')
    jitter: FloatProperty(name="Jitter (px)", default=0., min=0., max=2.)
    colors: IntProperty(name="Max Ink Colors", default=8, min=1, max=24)
    layer_mode: EnumProperty(name="Layer Mode", default='SIMPLE', items=[
        ('SIMPLE', 'Simple', 'Keep Lines active over locked Fills when both are present'),
        ('SINGLE', 'Single Layer', 'Place all curves in one editable Drawing layer'),
        ('COLOR', 'By Color', 'Separate ink by palette index and keep paint and details on dedicated layers')])
    fills: BoolProperty(name="Detect Flat Fills", default=True)
    area: IntProperty(name="Minimum Area (px²)", default=24, min=4, max=50000)
    close: IntProperty(name="Close Gaps (px)", default=2, min=0, max=12)
    fill_delta: FloatProperty(name="Fill Contrast", default=.021, min=.005, max=.5, precision=3)
    animate: BoolProperty(name="Animate Stroke by Stroke", default=True)
    order: EnumProperty(name="Order", items=[('NEAR', 'Nearest', 'Minimize pen travel'),
        ('TOP', 'Top to Bottom', 'Sort by vertical position'), ('LONG', 'Outlines First', 'Draw longer strokes first')])
    speed: IntProperty(name="Speed (px/s)", default=430, min=30, max=4000)
    pause: IntProperty(name="Pause (frames)", default=1, min=0, max=48)
    start: IntProperty(name="Start", default=1, min=1, max=100000)


# --- Results, selection and audio ---

class PSL_OT_reset(bpy.types.Operator):
    bl_idname = "psl.autodraw_reset"
    bl_label = "Reset Settings"
    bl_options = {'UNDO'}

    def execute(self, context):
        reset_options(context.scene.psl_auto)
        return {'FINISHED'}


def reset_options(settings):
        for prefix in _RANGES:
            setattr(settings, 'range_' + prefix, 'ALL')
        for prop in settings.bl_rna.properties:
            if not prop.identifier.startswith('range_') and prop.identifier not in ('rna_type', 'filepath', 'name', 'source', 'video_path', 'video_info', 'seq_names', 'seq_label', 'seq_count', 'seq_dir'):
                settings.property_unset(prop.identifier)


class PSL_OT_review(bpy.types.Operator):
    bl_idname = "psl.autodraw_review"
    bl_label = "Review Drawing"
    bl_description = "Show the result or play from the first stroke"
    final: BoolProperty(default=False)

    def execute(self, context):
        ob = context.active_object
        if not ob or 'Drawing End' not in ob:
            return {'CANCELLED'}
        if context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        context.scene.frame_set(int(ob['Drawing End' if self.final else 'Drawing Start']))
        if not self.final:
            bpy.ops.screen.animation_play()
        return {'FINISHED'}


_job = None
_status = ''
_failed = False


def redraw_video():
    for win in bpy.context.window_manager.windows:
        if win.screen:
            # The global status bar is outside screen.areas.
            if not bpy.app.background and not getattr(win, 'modal_operators', ()):
                win.workspace.status_text_set(None)
            for area in win.screen.areas:
                if area.type in {'VIEW_3D', 'SEQUENCE_EDITOR', 'STATUSBAR', 'DOPESHEET_EDITOR'}:
                    area.tag_redraw()


def video_settings(cfg):
    values = {p.identifier: getattr(cfg, p.identifier) for p in cfg.bl_rna.properties
            if not p.identifier.startswith(('ui_', 'range_')) and p.identifier not in ('base_level', 'rna_type', 'name', 'filepath', 'video_info')}
    values['video_path'] = os.path.abspath(bpy.path.abspath(cfg.video_path)) if cfg.video_path else ''
    return values


def read_status(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_results = {}


def remember(scene, ob):
    _results[scene.session_uid] = ob.session_uid


def latest(scene, strip_only=False):
    key = _results.get(scene.session_uid)
    candidates = [ob for ob in scene.objects if ob.type == 'GREASEPENCIL' and
                is_drawing(ob) and 'Drawing End' in ob and
                (not strip_only or 'Source Strip' in ob)]
    return next((o for o in candidates if o.session_uid == key), candidates[-1] if candidates else None)


def select_drawing(ob, window):
    layer = window.view_layer
    layer.update()
    if ob.name not in layer.objects:
        return
    for other in list(layer.objects.selected):
        other.select_set(False, view_layer=layer)
    layer.objects.active = ob
    ob.select_set(True, view_layer=layer)


def focus_drawing(context, ob):
    if context.screen.is_animation_playing:
        bpy.ops.screen.animation_cancel(restore_frame=False)
    select_drawing(ob, context.window)
    context.scene.frame_set(int(ob.get('Focus Frame', ob['Drawing Start'])))
    if not bpy.app.background and context.area and context.area.type == 'VIEW_3D':
        from mathutils import Quaternion
        sp = context.area.spaces.active
        view = sp.region_3d
        if view and ob.get('Fitted Camera') and context.scene.camera:
            view.view_perspective = 'CAMERA'
        elif view and not getattr(view, 'lock_rotation', False):
            view.view_perspective = 'ORTHO'
            view.view_rotation = Quaternion((1., 1., 0., 0.)).normalized()
            view.view_location = ob.matrix_world.translation
            view.view_distance = 10.
        context.area.tag_redraw()


class PSL_OT_open_result(bpy.types.Operator):
    bl_idname = "psl.open_result"
    bl_label = "Show Drawing"
    bl_description = "Select the latest drawing and show it from the front"

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and not _job

    def execute(self, context):
        ob = latest(context.scene)
        if ob is None:
            self.report({'WARNING'}, "Drawing not found in the current scene")
            return {'CANCELLED'}
        focus_drawing(context, ob)
        return {'FINISHED'}


def video_audio_strip(scene, path):
    if not scene.sequence_editor or not path:
        return None

    def key(name):
        return os.path.normcase(os.path.realpath(bpy.path.abspath(name)))
    for strip in scene.sequence_editor.strips:
        if strip.type == 'SOUND' and strip.sound and key(strip.sound.filepath) == key(path):
            return strip
    return None


def attach_video_audio(scene, path, first, last, start, fps):
    """Link the original audio independently of the drawing step."""
    path = os.path.abspath(bpy.path.abspath(path))
    if not os.path.isfile(path):
        raise ValueError("Original video file not found")
    existing = video_audio_strip(scene, path)
    if existing is not None:
        return existing
    rate = scene.render.fps / scene.render.fps_base
    import aud
    try:
        info = aud.Sound(path)
        freq, channels = info.specs
        if freq <= 0 or channels <= 0:
            return None
    except Exception:
        return None
    left = int(start)
    right = left + max(1, round((last - first + 1) * rate / fps))
    # Source frame 1 marks the start of the file.
    origin = left - round((first - 1) * rate / fps)
    editor = scene.sequence_editor_create()
    used = {s.channel for s in editor.strips if strip_value(s, 'left_handle') < right and strip_value(s, 'right_handle') > left}
    channel = next((i for i in range(1, 129) if i not in used), None)
    if channel is None:
        raise ValueError("No audio channel available")
    label = "PSL Audio · " + Path(path).stem[:42]
    strip = editor.strips.new_sound(label, path, channel, origin)
    try:
        if not strip.sound or strip.sound.samplerate <= 0 or strip_value(strip, 'right_handle') <= left:
            editor.strips.remove(strip)
            return None
        stop = min(right, strip_value(strip, 'right_handle'))
        set_strip_value(strip, 'left_handle', left)
        set_strip_value(strip, 'right_handle', stop)
        if strip_value(strip, 'left_handle') != left or strip_value(strip, 'right_handle') != stop:
            raise ValueError("Could not set the audio range")
        strip.show_waveform = True
        return strip
    except Exception:
        editor.strips.remove(strip)
        raise


def audio_from_result(scene, ob):
    first, last = ob['Source Range']
    path = ob.get('Video Path') or scene.psl_auto.video_path
    if not path or os.path.normcase(os.path.basename(path)) != os.path.normcase(ob['Source Video']):
        raise ValueError("Select the original video " + ob['Source Video'])
    return attach_video_audio(scene, path, first, last, ob['Drawing Start'], ob['Source FPS'])


class PSL_OT_link_audio(bpy.types.Operator):
    bl_idname = "psl.link_audio"
    bl_label = "Add Original Audio"
    bl_description = "Link the video soundtrack without tracing the frames again"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return not _job and context.mode == 'OBJECT' and context.active_object is not None and 'Source Video' in context.active_object

    def execute(self, context):
        try:
            scene = context.scene
            ob = context.active_object
            strip = audio_from_result(scene, ob)
            if strip is None:
                self.report({'WARNING'}, "No compatible audio track in this range")
                return {'CANCELLED'}
            self.report({'INFO'}, "Audio in the Video Editor · %d to %d" % (strip_value(strip, 'left_handle'), strip_value(strip, 'right_handle') - 1))
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, str(exc)[:240])
            return {'CANCELLED'}


def destination(job):
    sc = next((x for x in bpy.data.scenes if x.session_uid == job['destination']), None)
    if not sc or not sc.is_editable:
        raise RuntimeError("The destination scene is no longer available")
    return sc


# --- Live preview and camera reference ---

def live_window(job):
    return next((w for w in bpy.context.window_manager.windows if w.as_pointer() == job['window']
                 and w.scene.session_uid == job['destination']), None)


def start_live(job, context):
    from types import SimpleNamespace
    v = job['values']
    sc = destination(job)
    name = 'PSL • ' + job['name'][:42]
    book = Book(name, SimpleNamespace(**v), 1, 1)
    job.update(book=book, uid=book.ob.session_uid, received=0, original=sc.frame_current,
               selected=[o.session_uid for o in context.selected_objects or ()],
               active=context.active_object.session_uid if context.active_object else None,
               handlers=[])
    if v.get('vse') and vse_scene(context) and vse_scene(context) != sc:
        owner = vse_scene(context)
        job.update(owner_uid=owner.session_uid, owner_frame=owner.frame_current)
    sc.collection.objects.link(book.ob)
    book.ob['Drawing Start'] = v['start']
    select_drawing(book.ob, context.window)
    if not bpy.app.background:
        space = bpy.types.SpaceSequenceEditor
        handler = space.draw_handler_add(draw_live, (), 'PREVIEW', 'POST_PIXEL')
        job['handlers'].append((space, 'PREVIEW', handler))


def reference_slot(cam):
    if cam and cam.type == 'CAMERA':
        return next((bg for bg in cam.data.background_images if bg.source == 'IMAGE'
                     and bg.image and bg.image.get('PSL Camera Reference')), None)


def camera_placement(sc, cam, ob, w, h):
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    # Trace coordinates span ten local units along the longest side.
    k = 5. / max(w, h)

    def project(x, y):
        return world_to_camera_view(sc, cam, ob.matrix_world @ Vector((x * k, 0., y * k)))
    a, b, c, d = project(-w, -h), project(w, -h), project(-w, h), project(w, h)
    if min(p.z for p in (a, b, c, d)) <= 0 or b.x <= a.x or c.y <= a.y:
        return 1., (0., 0.), False
    width, height = b.x - a.x, c.y - a.y
    center = (a + b + c + d) * .25
    r = sc.render
    ratio = (r.resolution_x * r.pixel_aspect_x) / (r.resolution_y * r.pixel_aspect_y)
    offset = ((center.x - .5) * min(1., ratio), (center.y - .5) * min(1., 1. / ratio))
    aligned = max(abs(b.y - a.y), abs(c.x - a.x), abs(d.x - b.x), abs(d.y - c.y)) < .002
    aligned = aligned and abs(width * ratio / height - w / h) < .005
    return max(width, height), offset, aligned


def in_camera_view(context):
    """Tell whether the viewport under the pointer looks through the scene camera."""
    space = context.space_data
    if not space or space.type != 'VIEW_3D' or not can_fit(context.scene):
        return False
    view = context.region_data or space.region_3d
    camera = space.camera if space.use_local_camera else context.scene.camera
    return bool(view and view.view_perspective == 'CAMERA' and camera == context.scene.camera)


def can_fit(sc):
    cam = sc.camera
    return bool(cam and cam.type == 'CAMERA' and cam.data.type in {'PERSP', 'ORTHO'})


def drawing_size(ob, sc):
    size = ob.get('Source Size')
    if size:
        return tuple(size)
    # Drawings made before 0.5.14 only remember where their source was.
    for key in ('Video Path', 'Lines Path', 'Fills Path'):
        path = ob.get(key)
        if path and os.path.isfile(path):
            try:
                return still_size(path) if is_still(path) else movie_info(path)[:2]
            except (RuntimeError, ValueError):
                pass
    r = sc.render
    return r.resolution_x * r.pixel_aspect_x, r.resolution_y * r.pixel_aspect_y


def place_in_frame(sc, cam, ob, keep_depth):
    from mathutils import Matrix, Vector
    w, h = drawing_size(ob, sc)
    # Blender ignores the scale of a camera object.
    place, turn, _ = cam.matrix_world.decompose()
    base = Matrix.Translation(place) @ turn.to_matrix().to_4x4()
    corners = cam.data.view_frame(scene=sc)
    left, right = min(p.x for p in corners), max(p.x for p in corners)
    bottom, top = min(p.y for p in corners), max(p.y for p in corners)
    near, far = cam.data.clip_start, cam.data.clip_end
    depth = -(base.inverted() @ ob.matrix_world.translation).z if keep_depth else 0.
    if depth <= near:
        depth = place.length
    if depth <= near:
        depth = 10.
    depth = min(max(depth, near * 1.01), far * .99)
    factor = depth / -corners[0].z if cam.data.type == 'PERSP' else 1.
    # Trace coordinates span ten local units along the longest side.
    unit = 10. / max(w, h)
    scale = min((right - left) * factor / (w * unit), (top - bottom) * factor / (h * unit))
    center = Vector(((left + right) * .5 * factor, (bottom + top) * .5 * factor, -depth))
    ob.matrix_world = (base @ Matrix.Translation(center) @ Matrix.Rotation(-math.pi / 2, 4, 'X')
                       @ Matrix.Scale(scale, 4))
    ob['Fitted Camera'] = cam.name


def fit_to_camera(sc, ob, frame, keep_depth=False):
    """Fill the camera frame without stretching or cropping. Return False without a usable camera."""
    if not can_fit(sc):
        return False
    # An animated camera is read where the drawing starts.
    current = sc.frame_current
    if current != frame:
        sc.frame_set(frame)
    try:
        place_in_frame(sc, sc.camera, ob, keep_depth)
    finally:
        if current != frame:
            sc.frame_set(current)
    return True


def draw_fit(layout, op, context):
    row = layout.row()
    row.enabled = can_fit(context.scene)
    row.prop(op, 'fit_camera')


class PSL_OT_fit_camera(bpy.types.Operator):
    bl_idname = "psl.fit_camera"
    bl_label = "Fit to Camera"
    bl_description = "Place this converted drawing so that it fills the view of the scene camera"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return bool(not _job and context.mode == 'OBJECT' and ob and ob.type == 'GREASEPENCIL'
                    and is_drawing(ob) and can_fit(context.scene))

    def execute(self, context):
        ob = context.active_object
        sc = context.scene
        fit_to_camera(sc, ob, sc.frame_current, True)
        # Keep this drawing's source video lined up behind it.
        slot = reference_slot(sc.camera)
        path = ob.get('Video Path')
        if slot and path and os.path.normcase(bpy.path.abspath(slot.image.filepath)) == os.path.normcase(bpy.path.abspath(path)):
            context.view_layer.update()
            slot.scale, slot.offset, _ = camera_placement(sc, sc.camera, ob, *drawing_size(ob, sc))
        return {'FINISHED'}


def fit_menu(self, context):
    if PSL_OT_fit_camera.poll(context):
        self.layout.separator()
        self.layout.operator('psl.fit_camera', **school_icon())


def add_reference(sc, cam, ob, opacity):
    if not cam or cam.type != 'CAMERA' or cam.data.type not in {'PERSP', 'ORTHO'}:
        raise ValueError("Select a perspective or orthographic camera first")
    path = bpy.path.abspath(ob['Video Path'])
    w, h, fps, n = movie_info(path)
    start = int(ob['Drawing Start'])
    duration = max(1, int(ob['Drawing End']) - start + 1)
    first = int(ob.get('PSL Source Start', ob.get('Source Range', [1])[0]))
    warning = []
    if ob.get('PSL Variable Timing') or ('Source Strip' not in ob and abs(fps - sc.render.fps / sc.render.fps_base) > .01):
        warning.append("Timing differs. The background advances one source frame per scene frame")
    scale, offset, aligned = camera_placement(sc, cam, ob, w, h)
    if not aligned:
        warning.append("Check alignment for this camera angle")
    slot = reference_slot(cam)
    img = slot.image if slot and os.path.normcase(bpy.path.abspath(slot.image.filepath)) == os.path.normcase(path) else None
    if not img:
        img = bpy.data.images.load(path, check_existing=False)
        img.name = 'PSL Reference | ' + Path(path).name
        img['PSL Camera Reference'] = True
    data = cam.data
    if not slot:
        slot = data.background_images.new()
    slot.source = 'IMAGE'
    slot.image = img
    slot.frame_method = 'FIT'
    slot.display_depth = 'BACK'
    slot.alpha = opacity
    slot.scale = scale
    slot.offset = offset
    user = slot.image_user
    user.frame_start = start
    user.frame_offset = first - 1
    user.frame_duration = min(duration, n - first + 1)
    user.use_auto_refresh = True
    user.use_cyclic = False
    data.show_background_images = True
    slot.show_background_image = True
    data.update_tag()
    return '. '.join(warning)


def draw_reference_settings(layout, cfg):
    layout.prop(cfg, 'camera_reference')
    if cfg.camera_reference:
        layout.prop(cfg, 'reference_alpha', slider=True)


def draw_live():
    j = _job
    ctx = bpy.context
    if not j or 'ink' not in j or ctx.window.as_pointer() != j['window'] or ctx.scene.session_uid != j['destination']:
        return
    if ctx.area.type != 'SEQUENCE_EDITOR' or ctx.region.type != 'PREVIEW':
        return
    import gpu, blf
    from gpu_extras.batch import batch_for_shader
    rw, rh = ctx.region.width, ctx.region.height
    w, h = j['last']['w'], j['last']['h']
    scale = min((rw * .94 - 8) / w, (rh * .9 - 28) / h)
    if scale <= 0:
        return
    x = (rw - w * scale) / 2
    y = (rh - h * scale - 20) / 2
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    verts = [(x, y), (x + w * scale, y), (x + w * scale, y + h * scale), (x, y + h * scale)]
    shader.bind()
    shader.uniform_float('color', (1, 1, 1, 1))
    batch_for_shader(shader, 'TRI_FAN', {'pos': verts}).draw(shader)
    pts, index = j['ink']
    if len(index):
        shader.bind()
        shader.uniform_float('color', (.035, .025, .045, 1))
        key = (j['received'], rw, rh)
        if j.get('cache_key') != key:
            coords = np.asarray(pts[index.ravel()] * scale + (x, y), dtype=np.float32)
            j['batch'] = batch_for_shader(shader, 'LINES', {'pos': coords.tolist()})
            j['cache_key'] = key
        j['batch'].draw(shader)
    blf.position(0, x, y + h * scale + 5, 0)
    blf.size(0, 13)
    blf.color(0, 1, 1, 1, 1)
    blf.draw(0, 'Live Preview   •   Frame %d' % j['last']['number'])


def pump(job):
    """Consume complete frames within the redraw budget and update the live drawing."""
    from .stream import unpack
    sc = destination(job)
    win = live_window(job)
    book = job['book']
    if book.ob.session_uid != job['uid'] or book.ob.name not in sc.objects or book.ob.mode != 'OBJECT':
        raise RuntimeError("The preview drawing was removed or left Object Mode")
    deadline = time.monotonic() + .045
    v = job['values']
    changed = False
    while True:
        path = job['folder'] / ('%d.npz' % job['received'])
        if not path.exists():
            break
        try:
            h, lines, fills = unpack(path)
        except PermissionError:
            # Retry a short-lived Windows file lock on the next timer tick.
            if time.monotonic() - job.setdefault('locked_at', time.monotonic()) > 3:
                raise
            break
        job.pop('locked_at', None)
        if h.get('note'):
            record(job.setdefault('events', []), h['number'], h['note'])
        if not job['received']:
            book.w, book.h = h['w'], h['h']
            book.ob.name = book.data.name = h['label']
            book.ob['Source Size'] = [h['w'], h['h']]
            if v.get('fit_camera'):
                fit_to_camera(sc, book.ob, v['start'])
        if not h['repeat']:
            book.write(h['number'], lines, fills)
            if not bpy.app.background:
                paths = [m['p'] for m in lines] + [np.vstack((m['p'], m['p'][0])) for m in fills]
                pts = np.concatenate(paths) if paths else np.empty((0, 2))
                idx = np.arange(len(pts))
                if paths:
                    idx = np.delete(idx, np.cumsum([len(p) for p in paths]) - 1)
                job['ink'] = (pts * (1, -1) + (0, h['h']), np.column_stack((idx, idx + 1)).astype(np.int32))
        job.update(last=h, received=job['received'] + 1)
        path.unlink(missing_ok=True)
        changed = True
        # Give the first drawing a redraw before consuming queued holds.
        if job['received'] == 1 or time.monotonic() > deadline:
            break
    if changed:
        book.data.update_tag()
        if win and v['follow_frame'] and not win.screen.is_animation_playing:
            job['moved'] = job['last']['number']
            sc.frame_set(job['moved'])
            if 'owner_uid' in job:
                for other in bpy.data.scenes:
                    if other.session_uid == job['owner_uid']:
                        other.frame_set(job['moved'])
    return (job['folder'] / ('%d.npz' % job['received'])).exists()


def finish_live(job, sc, window, partial):
    book = job['book']
    ob = book.ob
    v = job['values']
    h = job['last']
    info = v.get('vse')
    if partial:
        n = job['received']
        exposure = info['step'] if info else (v['exposure'] if v['source'] == 'SEQUENCE' else
                 max(1, round(v['video_step'] * v['scene_rate'] / h['fps'])))
        end = min(h['end'], h['number'] + exposure - 1)
        props = {ADDON_NAME: VERSION, 'Drawing Start': v['start'], 'Drawing End': end, 'Samples': n,
               'Partial': True, 'Focus Frame': h['first_ink'] if h['first_ink'] is not None else v['start'],
               'Strokes': book.total, 'Fills': book.fills, 'Recovered Details': book.details,
               'Step': h['step'], 'Source FPS': h['fps'], 'Exact Repeats': h['held'] - h.get('near', 0), 'Compression Holds': h.get('near', 0), 'Fine Line': v['fine']}
        if info:
            props.update({'Source Strip': info['name'], 'Timeline Range': [v['start'], end]})
        if v['source'] == 'SEQUENCE':
            names = json.loads(v['seq_names'])[v['seq_first'] - 1:][:n]
            props['Source Sequence'] = Path(v['seq_dir']).name
            props['Frames per Image'] = exposure
            props['Files by Frame'] = '\n'.join('%d  %s' % (v['start'] + i * exposure, name) for i, name in enumerate(names))
        else:
            props.update({'Video Path': v['video_path'], 'Source Video': Path(v['video_path']).name,
                          'Source Range': [min(h['first'], h['source']), max(h['first'], h['source'])]})
        attach_report(ob, job.get('events', []))
        props['Method'] = v['video_mode']
        ob.name += ' (partial)'
    else:
        props = json.loads((job['folder'] / 'properties.json').read_text('utf8'))
        if props['Samples'] != job['received'] or props['Strokes'] != book.total:
            raise RuntimeError('Incomplete frame transfer')
        end = props['Drawing End']
    for key, value in props.items():
        ob[key] = value
    if info or partial:
        for layer in book.layers.values():
            layer.frames.new(end + 1)
    if not info:
        sc.frame_end = max(sc.frame_end, end)
    book.activate()
    book.data.update_tag()
    remember(sc, ob)
    job['committed'] = True
    return sc, ob


def cleanup_live(job):
    for space, region, handler in job.get('handlers', []):
        try:
            space.draw_handler_remove(handler, region)
        except (ValueError, ReferenceError):
            pass
    if 'uid' not in job or job.get('committed'):
        return
    ob = next((o for o in bpy.data.objects if o.session_uid == job['uid']), None)
    if ob and ob.mode == 'OBJECT':
        data = ob.data
        mats = list(data.materials)
        bpy.data.objects.remove(ob, do_unlink=True)
        if not data.users:
            gp_data().remove(data)
        for mat in mats:
            if mat and not mat.users:
                bpy.data.materials.remove(mat)
    win = live_window(job)
    if win:
        if win.scene.frame_current == job.get('moved'):
            win.scene.frame_set(job['original'])
        if 'owner_uid' in job:
            for other in bpy.data.scenes:
                if other.session_uid == job['owner_uid'] and other.frame_current == job.get('moved'):
                    other.frame_set(job['owner_frame'])
        layer = win.view_layer
        layer.update()
        for item in layer.objects:
            if item.session_uid in job['selected']:
                item.select_set(True, view_layer=layer)
            if item.session_uid == job['active']:
                layer.objects.active = item


def import_video(folder, job, window):
    scene = next((sc for sc in bpy.data.scenes if sc.session_uid == job['destination']), None)
    if scene is None or not scene.is_editable:
        raise RuntimeError("The destination scene is no longer editable")
    if job['values'].get('stream_frames'):
        return finish_live(job, scene, window, False)
    path = folder / 'drawing.blend'
    with bpy.data.libraries.load(str(path), link=False) as (available, target):
        if len(available.objects) != 1:
            raise RuntimeError("Expected a single drawing")
        target.objects = list(available.objects)
    ob = target.objects[0]
    if ob is None or ob.type != 'GREASEPENCIL':
        raise RuntimeError("Could not load the Grease Pencil object")
    if job['values'].get('reuse_materials'):
        reuse_loaded(ob.data)
    scene.collection.objects.link(ob)
    if job['values'].get('fit_camera'):
        fit_to_camera(scene, ob, job['values']['start'])
    remember(scene, ob)
    if not job['values'].get('vse') and not job['values']['sample_only']:
        scene.frame_end = max(scene.frame_end, ob['Drawing End'])
    if window and window.scene == scene:
        select_drawing(ob, window)
        if not job['values'].get('vse') and 'Focus Frame' in ob:
            scene.frame_set(ob['Focus Frame'])
    return scene, ob


def separate_inks(job, scene, ob, window):
    if not job['values'].get('ink_objects') or not ob.data.layers:
        return
    parts = split_objects(ob, scene)
    if window and window.scene == scene:
        window.view_layer.update()
        for part in parts:
            if part.name in window.view_layer.objects:
                part.select_set(True, view_layer=window.view_layer)


# --- Process lifecycle, cancellation and cleanup ---

def launch_job(cfg, single, window, values=None):
    if values is not None:
        return spawn_worker(values, window)
    values = video_settings(cfg)
    if values['source'] == 'SEQUENCE':
        names = json.loads(cfg.seq_names)
        n = len(names)
        if not n:
            raise ValueError('Choose an image sequence')
        values['seq_dir'] = bpy.path.abspath(cfg.seq_dir)
        first = cfg.seq_first
        last = first if single else min(cfg.seq_last or n, n)
        if first > n or first > last:
            raise ValueError('Check the range. The sequence contains %d images' % n)
        end = cfg.start + (last - first + 1) * (1 if single else cfg.exposure) - 1
    else:
        _, _, fps, n = movie_info(values['video_path'])
        first = values['video_in']
        last = first if single else min(values['video_out'] or n, n)
        if first > n or first > last:
            raise ValueError("Check the range. The video contains %d frames" % n)
        end = cfg.start + max(1, round((last - first + 1) * window.scene.render.fps / window.scene.render.fps_base / fps)) - 1
    if end > 1048574:
        raise ValueError("The range exceeds the Blender timeline limit")
    values['sample_only'] = single
    return spawn_worker(values, window)


def spawn_worker(values, window):
    values['stream_frames'] = bool(values.get('live_preview') and not values['sample_only']
                                 and (values.get('vse') or {}).get('kind') != 'STILL')
    values['scene_rate'] = window.scene.render.fps / window.scene.render.fps_base
    worker = Path(__file__).resolve().with_name('worker.py')
    if not worker.is_file():
        raise ValueError("Missing worker.py. Install the complete " + ADDON_NAME + " ZIP")
    folder = Path(tempfile.mkdtemp(prefix="psl_video_"))
    try:
        (folder / 'input.json').write_text(json.dumps(values), encoding='utf-8')
        args = [bpy.app.binary_path, '--background', '--factory-startup', '--disable-autoexec',
              '--offline-mode', '-t', str(min(8, os.cpu_count() or 2)), '--python-exit-code', '1',
              '--python', str(worker), '--', str(folder)]
        with (folder / 'worker.log').open('wb') as log:
            process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return dict(process=process, folder=folder, values=values, window=window.as_pointer() if window else 0,
                scene=window.scene.as_pointer() if window else 0, progress=0., text='Starting Blender…', cancel=False)


def dispose_job(job):
    proc = job['process']
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    shutil.rmtree(job['folder'], ignore_errors=True)


def video_tick():
    """Advance the active conversion on the Blender UI thread until cleanup."""
    global _job, _status, _failed
    job = _job
    if not job:
        return None
    proc, folder = job['process'], job['folder']
    running = proc.poll() is None
    if job['values'].get('stream_frames') and not job['cancel']:
        try:
            if pump(job):
                update_progress(job, read_status(folder / 'state.json'))
                redraw_video()
                return .03
        except Exception as exc:
            job['live_error'] = str(exc)
            job['cancel'] = True
    if running and not job['cancel']:
        state = read_status(folder / 'state.json')
        update_progress(job, state)
        redraw_video()
        return .03 if job.get('received') == 0 else .25
    if not job['cancel'] and not proc.returncode and not job.get('finishing') and not bpy.app.background:
        job['finishing'] = True
        report = read_status(folder / 'done.json')
        if report:
            update_progress(job, dict(index=report['count'], count=report['count'], seconds=report['seconds']))
            redraw_video()
            return .12
    try:
        if job['cancel']:
            if job.get('live_error'):
                raise RuntimeError(job['live_error'])
            if job.get('keep') and job.get('received'):
                scene, ob = finish_live(job, destination(job), None, True)
                separate_inks(job, scene, ob, None)
                _status = 'Kept %d samples' % job['received']
                notify_result(job, _status, ob)
                return None
            _status = 'Conversion canceled'
            notify_result(job, _status)
            return None
        err = read_status(folder / 'error.json')
        report = read_status(folder / 'done.json')
        if proc.returncode or err or not report:
            try:
                print((folder / 'worker.log').read_text(encoding='utf-8', errors='replace')[-2400:])
            except OSError:
                pass
            raise RuntimeError(err.get('message', 'Conversion stopped. Check the Blender console.'))
        window = next((win for win in bpy.context.window_manager.windows if win.as_pointer() == job['window']), None)
        if window and (window.scene.as_pointer() != job['scene'] or window.screen.is_animation_playing
                       or bpy.context.mode != 'OBJECT'):
            window = None
        info = job['values'].get('vse')
        scene, ob = import_video(folder, job, window)
        ref_note = ''
        if job['values']['source'] == 'VIDEO' and not job['values']['sample_only']:
            if info and info.get('indexes'):
                indexes = info['indexes']
                ob['PSL Source Start'] = indexes[0]
                ob['PSL Variable Timing'] = any(t != indexes[0] + i * info['step'] for i, t in enumerate(indexes))
            if job['values'].get('camera_reference'):
                try:
                    ref_note = add_reference(scene, scene.camera, ob, job['values']['reference_alpha'])
                except Exception as exc:
                    ref_note = 'Camera background skipped: ' + str(exc)[:140]
        unit = 'image' if job['values']['source'] == 'SEQUENCE' else 'sample'
        if report['count'] != 1:
            unit += 's'
        _status = '%d %s · %d strokes · %.1f s' % (report['count'], unit, report['strokes'], report['seconds'])
        if report.get('held'):
            _status += ' · %d held' % report['held']
        if report['blank']:
            _status += ' · %d blank' % report['blank']
        if not info and job['values']['source'] == 'VIDEO' and job['values']['video_audio'] and not job['values']['sample_only']:
            # Unsupported audio must never invalidate a completed drawing.
            try:
                sound = audio_from_result(scene, ob)
                if sound is not None:
                    _status += ' · Audio %d to %d' % (strip_value(sound, 'left_handle'), strip_value(sound, 'right_handle') - 1)
                else:
                    _status += ' · No compatible audio in this range'
            except Exception as exc:
                _status += ' · Could not add audio. ' + str(exc)[:180]
        _status += ' · ' + ob.name + auto_summary(ob)
        separate_inks(job, scene, ob, window)
        notify_result(job, 'Drawing ready · 100%', ob)
        if ref_note:
            _status += ' | ' + ref_note
        print(ADDON_NAME, _status)
    except Exception as exc:
        _failed = True
        _status = str(exc)[:360]
        if not bpy.app.background:
            import textwrap

            def show_error(self, context):
                for line in textwrap.wrap(_status, 56):
                    self.layout.label(text=line)
            bpy.context.window_manager.popup_menu(show_error, title="Grease Pencil Import", icon='ERROR')
        import traceback
        traceback.print_exc()
    finally:
        _job = None
        cleanup_live(job)
        dispose_job(job)
        redraw_video()
    return None


def clear_job():
    global _job, _status, _failed, _notice
    _notice = None
    if bpy.app.timers.is_registered(clear_notice):
        bpy.app.timers.unregister(clear_notice)
    if bpy.app.timers.is_registered(video_tick):
        bpy.app.timers.unregister(video_tick)
    if _job is not None:
        cleanup_live(_job)
        dispose_job(_job)
        _job = None
    _status = ''
    _failed = False


@bpy.app.handlers.persistent
def before_open(*args):
    _results.clear()
    _return_views.clear()
    clear_job()


def shutdown_video():
    clear_job()
    if before_open in bpy.app.handlers.load_pre:
        bpy.app.handlers.load_pre.remove(before_open)


# --- Import and drag-and-drop ---

def begin_job(self, context, cfg, single, values=None):
    global _job, _status, _failed, _notice
    if _job:
        return {'CANCELLED'}
    _notice = None
    try:
        _failed = False
        _status = ''
        _job = launch_job(cfg, single, context.window, values)
        _job['destination'] = context.scene.session_uid
        v = _job['values']
        v.setdefault('fit_camera', bool(getattr(self, 'fit_camera', False)))
        sequence = v['source'] == 'SEQUENCE'
        name = (v.get('vse') or {}).get('name') or (v.get('seq_label') if sequence else Path(v['video_path']).name)
        _job.update(started=time.monotonic(), name=name or 'Image sequence', done=0, total=0,
                    phase='Preparing images' if sequence else 'Preparing video')
        update_progress(_job, {})
        if v['stream_frames']:
            start_live(_job, context)
        if bpy.app.background:
            _job['process'].wait()
            while video_tick() is not None:
                pass
            if _failed:
                raise RuntimeError(_status)
        else:
            bpy.app.timers.register(video_tick, first_interval=.03)
            redraw_video()
        return {'FINISHED'}
    except Exception as exc:
        if _job:
            clear_job()
        self.report({'ERROR'}, str(exc)[:240])
        return {'CANCELLED'}


class PSL_OT_cancel_video(bpy.types.Operator):
    bl_idname = "psl.cancel_video"
    bl_label = "Cancel Conversion"
    bl_description = "Stop processing and choose what to do with converted frames"
    keep: BoolProperty(name="Keep converted frames", default=True, options={'SKIP_SAVE'})

    def draw(self, context):
        self.layout.prop(self, 'keep')
        self.layout.label(text="Only completed drawings are kept. Audio is skipped.")

    def invoke(self, context, event):
        if _job and _job.get('received'):
            return context.window_manager.invoke_props_dialog(self, width=360, title="Stop conversion?", confirm_text="Stop Conversion")
        self.keep = False
        return context.window_manager.invoke_confirm(self, event, title="Cancel conversion?", message="Discard the unfinished drawing?", confirm_text="Cancel Conversion")

    def execute(self, context):
        if _job:
            _job['keep'] = self.keep
            _job['cancel'] = True
        return {'FINISHED'}


_VIDEO_EXT = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.m4v', '.mpg', '.mpeg', '.mts', '.mxf', '.ts', '.ogv'}
_VIDEO_GLOB = ';'.join('*' + x for x in sorted(_VIDEO_EXT))


def in_draw_mode(context):
    obj = context.view_layer.objects.active
    return bool(obj and obj.type == 'GREASEPENCIL' and obj.mode == 'PAINT_GREASE_PENCIL')


def prepare_import(op, context):
    if _job:
        op.report({'WARNING'}, 'Finish the current conversion first')
        return False
    if in_draw_mode(context):
        try:
            if bpy.ops.object.mode_set.poll():
                bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError as exc:
            op.report({'WARNING'}, str(exc))
            return False
    if context.mode != 'OBJECT':
        op.report({'WARNING'}, 'Switch to Object Mode before importing')
        return False
    return True


_FIT_TIP = "Place the drawing so that it fills the view of the scene camera. It is not stretched or cropped"


class MediaImport:
    bl_description = "Create an editable Grease Pencil object in the current scene"
    bl_options = {'UNDO', 'INTERNAL'}
    filepath: StringProperty(subtype='FILE_PATH', options={'HIDDEN', 'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})
    filter_glob: StringProperty(default="", options={'HIDDEN', 'SKIP_SAVE'})
    single: BoolProperty(name="Preview One Frame", default=False, options={'SKIP_SAVE'})
    fit_camera: BoolProperty(name="Fit Drawing to Camera", default=False, description=_FIT_TIP, options={'SKIP_SAVE'})

    def invoke(self, context, event):
        if not prepare_import(self, context):
            return {'CANCELLED'}
        self.filter_glob = _VIDEO_GLOB if self.kind == 'VIDEO' else _IMAGE_GLOB
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        draw_import(self, context)

    def execute(self, context):
        if not prepare_import(self, context):
            return {'CANCELLED'}
        cfg = context.scene.psl_auto
        try:
            path = bpy.path.abspath(self.filepath)
            names = [f.name for f in self.files if f.name]
            if self.kind == 'SEQUENCE':
                if not names and os.path.isfile(path):
                    names = [Path(path).name]
                directory = bpy.path.abspath(self.directory) if self.directory else str(Path(path).parent)
                first, last = cfg.seq_first, cfg.seq_last
                set_sequence(cfg, directory, names)
                cfg.seq_first, cfg.seq_last = first, last
            else:
                if len(names) > 1:
                    raise ValueError("Choose one file or use Image Sequence")
                if not os.path.isfile(path):
                    raise ValueError("Select a media file")
                cfg.source = self.kind
                if self.kind == 'IMAGE':
                    cfg.filepath = path
                    ob = generate(context, cfg, self.fit_camera)
                    self.report({'INFO'}, "%d strokes · %d fills" % (ob['Strokes'], ob['Fills']) + auto_summary(ob))
                    return {'FINISHED'}
                first, last = cfg.video_in, cfg.video_out
                cfg.video_path = path
                cfg.video_in, cfg.video_out = first, last
            return begin_job(self, context, cfg, self.single)
        except Exception as exc:
            self.report({'ERROR'}, str(exc)[:240])
            return {'CANCELLED'}


# Keep the script API and give each file browser its own confirmation label.
class PSL_OT_import_media(MediaImport, bpy.types.Operator):
    bl_idname = "psl.import_media"
    bl_label = "Import Image"
    kind: EnumProperty(items=[('IMAGE', 'Image', 'Trace one image'), ('VIDEO', 'Video', 'Trace video frames'),
                              ('SEQUENCE', 'Image Sequence', 'Trace a numbered image sequence')], options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        return getattr(bpy.ops.psl, 'import_' + self.kind.lower())('INVOKE_DEFAULT', single=self.single)


class PSL_OT_import_image(MediaImport, bpy.types.Operator):
    bl_idname = "psl.import_image"
    bl_label = "Import Image"
    kind = 'IMAGE'


class PSL_OT_import_video(MediaImport, bpy.types.Operator):
    bl_idname = "psl.import_video"
    bl_label = "Import Video"
    kind = 'VIDEO'


class PSL_OT_import_sequence(MediaImport, bpy.types.Operator):
    bl_idname = "psl.import_sequence"
    bl_label = "Import Image Sequence"
    kind = 'SEQUENCE'


def dropped_media(op):
    names = [f.name for f in op.files if f.name]
    path = bpy.path.abspath(op.filepath) if op.filepath else ''
    if names and op.directory:
        if any(Path(n).name != n for n in names):
            raise ValueError("Drop files from one folder")
        path = os.path.join(bpy.path.abspath(op.directory), names[0])
    if not path or not os.path.isfile(path):
        raise ValueError("Drop a local image or video file")
    types = {Path(n).suffix.lower() for n in names or [path]}
    if types <= _IMAGE_EXT:
        kind = 'SEQUENCE' if len(names) > 1 else 'IMAGE'
    elif types <= _VIDEO_EXT and len(names) == 2:
        kind = 'PAIR'
    elif types <= _VIDEO_EXT and len(names) <= 1:
        kind = 'VIDEO'
    else:
        raise ValueError("Drop one or two videos or a selection of images")
    return kind, path


def is_still(path):
    return Path(path).suffix.lower() in _IMAGE_EXT


def still_size(path):
    image = bpy.data.images.load(path, check_existing=False)
    try:
        return tuple(image.size)
    finally:
        bpy.data.images.remove(image)


def set_thumbnail(index, rgb, alpha):
    if _school_icons is None or bpy.app.background:
        return
    key = 'pass%d' % index
    if key in _school_icons:
        del _school_icons[key]
    preview = _school_icons.new(key)
    preview.image_size = (rgb.shape[1], rgb.shape[0])
    preview.image_pixels_float = np.dstack((rgb, alpha))[::-1].ravel()


def still_preview(a, b):
    scores = []
    for index, path in enumerate((a, b)):
        rgb, alpha = read_pixels(path, 256)
        rgb = 1 - (1 - rgb) * alpha[:, :, None]
        set_thumbnail(index, rgb, np.ones_like(alpha))
        mask = rgb.min(2) < .91
        interior = mask.copy()
        for axis in (0, 1):
            for shift in (-1, 1):
                interior &= np.roll(mask, shift, axis)
        scores.append(float(mask.mean() + 3 * interior.mean()))
    return dict(swap=scores[0] > scores[1],
                unsure=abs(scores[0] - scores[1]) < max(.02, max(scores) * .17))


def still_passes(context, a, b, values, output, fit=False):
    """Use the same ink tracer, precision palette and layer writer as movies."""
    from types import SimpleNamespace
    from . import precision
    cfg = SimpleNamespace(**values)
    cfg.source = 'IMAGE'
    lines, fills = [], []
    if output != 'FILLS':
        rgb, alpha = read_pixels(a, cfg.resolution)
        lines, fills, _ = tracing.sample_frame(rgb, alpha, cfg)
    if output != 'LINES':
        rgb, alpha = read_pixels(b, cfg.resolution)
        pixels = np.rint(255 * (1 - (1 - rgb) * alpha[:, :, None])).astype('u1')
        hist = np.zeros(256**3, np.int64)
        precision.accumulate(hist, pixels)
        table = precision.prepare(precision.palette(hist, cfg.flat_limit))
        fills.extend(precision.marks(pixels, table))
    if not lines and not fills:
        raise ValueError("No visible drawing in the selected passes")
    h, w = alpha.shape
    book = Book("PSL Passes · " + Path(b if output == 'FILLS' else a).stem[:36], cfg, w, h)
    ob = book.ob
    try:
        book.write(cfg.start, lines, fills)
        book.activate()
        ob[ADDON_NAME] = VERSION
        ob['Strokes'], ob['Fills'] = book.total, book.fills
        ob['Drawing Start'] = ob['Drawing End'] = ob['Focus Frame'] = cfg.start
        if output != 'FILLS':
            ob['Lines Path'] = a
        if output != 'LINES':
            ob['Fills Path'] = b
        ob['Source Size'] = [w, h]
        context.scene.collection.objects.link(ob)
        if fit:
            fit_to_camera(context.scene, ob, cfg.start)
        select_drawing(ob, context.window)
        context.scene.frame_set(cfg.start)
        remember(context.scene, ob)
    except Exception:
        mats = list(book.data.materials)
        bpy.data.objects.remove(ob, do_unlink=True)
        gp_data().remove(book.data)
        for mat in mats:
            if not mat.users:
                bpy.data.materials.remove(mat)
        raise




def validate_pair(a, b):
    if os.path.samefile(a, b):
        raise ValueError("Choose two different files")
    if is_still(a) != is_still(b):
        raise ValueError("Select two images or two videos")
    if is_still(a):
        w, h = still_size(a)
        if (w, h) != still_size(b) or min(w, h) < 4:
            raise ValueError("Both image passes must have matching dimensions of at least 4 pixels")
        return w, h, 0, 1
    w, h, fps, n = movie_info(a)
    x, y, rate, count = movie_info(b)
    if (w, h) != (x, y) or abs(fps - rate) > .001 or n != count:
        raise ValueError(f"Passes must match. {w} x {h}, {fps:g} fps, {n} frames vs "
                         f"{x} x {y}, {rate:g} fps, {count} frames")
    return w, h, fps, n


def run_probe(folder, request, timeout):
    """Use a private scene outside the artist's session. No AI or network access."""
    (folder / 'request.json').write_text(json.dumps(request), encoding='utf8')
    args = [bpy.app.binary_path, '--background', '--factory-startup', '--disable-autoexec',
            '--offline-mode', '-t', '3', '--python-exit-code', '1', '--python',
            str(Path(__file__).with_name('probe.py')), '--', str(folder)]
    subprocess.run(args, check=True, timeout=timeout, stdout=subprocess.DEVNULL,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return json.loads((folder / 'result.json').read_text('utf8'))


def preview_pair(a, b, spec):
    with tempfile.TemporaryDirectory(prefix='psl_pair_') as tmp:
        folder = Path(tmp)
        result = run_probe(folder, dict(paths=[a, b], spec=spec), 30)
        if _school_icons is not None and not bpy.app.background:
            for j in (0, 1):
                set_thumbnail(j, *read_pixels(str(folder / f"{j}_{result['frame']}.png"), 256))
        return result


class PSL_InkColor(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", description="Name of the layer or object. Colors with the same name are joined")
    keep: BoolProperty(name="Convert", default=True, description="Convert the lines drawn in this color")
    color: FloatVectorProperty(name="Color", subtype='COLOR_GAMMA', size=3, min=0., max=1.,
                               description="Color of the material for these lines")
    share: FloatProperty()
    ways: StringProperty()
    join: IntProperty(default=-1)


_join_items = {}


def join_property(i):
    """Menu that joins the ink in row i with another one of the list."""
    def items(self, context):
        found = [('NONE', "Keep Separate", "Convert this color on its own", 0)]
        if i < len(self.inks):
            found += [(str(x), k.name or f"Color {x + 1}", "Join with this color. Its name and color are kept", x + 1)
                      for x, k in enumerate(self.inks) if x != i and (k.join < 0 or x == self.inks[i].join)]
        # Blender does not keep the strings of a dynamic menu alive.
        _join_items[i] = found
        return found

    def get(self):
        return self.inks[i].join + 1 if i < len(self.inks) else 0

    def set(self, value):
        if i >= len(self.inks):
            return
        self.inks[i].join = value - 1
        if value:
            for k in self.inks:
                if k.join == i:
                    k.join = value - 1

    return EnumProperty(name="Join With", description="Join this color with another one of the list",
                        items=items, get=get, set=set, options={'SKIP_SAVE'})


def joined_inks(inks):
    """Describe the inks to convert. Joined colors become a single ink."""
    return [dict(name=k.name.strip() or f"Color {i + 1}", keep=k.keep, color=list(k.color),
                 ways=[way for x, other in enumerate(inks) if x == i or other.join == i for way in json.loads(other.ways)])
            for i, k in enumerate(inks) if k.join < 0]


def update_colors(self, context):
    """Look for the line colors only when the artist asks to separate them."""
    if self.separate == 'OFF' or len(self.inks) or not self.first:
        return
    self.ink_error = ''
    try:
        context.window.cursor_set('WAIT')
        find_colors(self)
    except Exception as exc:
        self.ink_error = str(exc)[:120]
    finally:
        context.window.cursor_set('DEFAULT')


def find_colors(op):
    spec = movie_info(op.first)
    with tempfile.TemporaryDirectory(prefix='psl_inks_') as tmp:
        found = run_probe(Path(tmp), dict(paths=[op.first], spec=spec, range=(1, spec[3])), 120)
    if not found:
        raise ValueError("No line colors found. Use a line drawing on light paper")
    op.inks.clear()
    used = {}
    for ink in found:
        name = pigment_name(ink['color'])
        used[name] = used.get(name, 0) + 1
        item = op.inks.add()
        item.name = name if used[name] == 1 else f"{name} {used[name]}"
        item.color, item.share, item.ways = ink['color'], ink['share'], json.dumps(ink['ways'])


def draw_colors(layout, op):
    box = layout.box()
    row = box.row(align=True)
    row.label(text="Separate by Color")
    row.prop(op, 'separate', expand=True)
    if op.separate == 'OFF':
        return
    if op.ink_error:
        box.label(text=op.ink_error, icon='ERROR')
        return
    # Two columns keep the confirm button on screen when there are many colors.
    shown = [i for i, k in enumerate(op.inks) if k.join < 0]
    grid = box.column_flow(columns=2 if len(shown) > 4 else 1)
    for i in shown:
        item = op.inks[i]
        others = [x for x, k in enumerate(op.inks) if k.join == i]
        cell = grid.column(align=True)
        row = cell.row(align=True)
        row.prop(item, 'keep', text="")
        sub = row.row(align=True)
        sub.active = item.keep
        swatch = sub.row(align=True)
        swatch.ui_units_x = 2.5
        swatch.prop(item, 'color', text="")
        sub.prop(item, 'name', text="")
        share = sub.row()
        share.ui_units_x = 2.5
        total = item.share + sum(op.inks[x].share for x in others)
        share.label(text=f"{max(1, round(total * 100))}%")
        if len(shown) > 1:
            row.prop(op, f'join_{i}', text="", icon='LINKED', icon_only=True)
        if others:
            row = cell.row(align=True)
            row.label(text="Joined:")
            for x in others:
                row.prop_enum(op, f'join_{x}', 'NONE', text=op.inks[x].name, icon='X')


class PSL_OT_pass_settings(bpy.types.Operator):
    bl_idname = "psl.pass_settings"
    bl_label = "Convert Separate Passes to Grease Pencil"
    bl_description = "Review the settings and convert"
    bl_options = {'UNDO', 'INTERNAL'}
    standalone: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    first: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    second: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    flip: BoolProperty(name="Swap Lines and Fills", options={'SKIP_SAVE'})
    info: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    hint: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    thumbnails: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    level: EnumProperty(name="Detail", items=[(k, k, _NOTES[k]) for k in _LEVELS], default='High Detail')
    thickness: FloatProperty(name="Line Thickness", min=.15, max=4., default=1.02, options={'SKIP_SAVE'})
    clean_edges: BoolProperty(name="Clean White Edges", default=True,
        description="Reduce white fringes on short, narrowing ink segments with a consistent nearby color")
    pigments: IntProperty(name="Max Colors", default=40, min=1, max=64)
    single: BoolProperty(name="Preview One Frame", options={'SKIP_SAVE'})
    fit_camera: BoolProperty(name="Fit Drawing to Camera", description=_FIT_TIP, options={'SKIP_SAVE'})
    output: EnumProperty(name="Output", items=[('BOTH', "Both", "Lines above Fills"),
                         ('LINES', "Lines Only", "Trace only the ink"),
                         ('FILLS', "Fills Only", "Use Precision Fills only")], options={'SKIP_SAVE'})
    inks: CollectionProperty(type=PSL_InkColor, options={'SKIP_SAVE'})
    # One menu per row, for the eight colors the detection can list.
    join_0: join_property(0)
    join_1: join_property(1)
    join_2: join_property(2)
    join_3: join_property(3)
    join_4: join_property(4)
    join_5: join_property(5)
    join_6: join_property(6)
    join_7: join_property(7)
    ink_error: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    separate: EnumProperty(name="Separate by Color", options={'SKIP_SAVE'}, update=update_colors,
                           items=[('OFF', "Off", "Keep all the lines together"),
                                  ('LAYERS', "Layers", "One drawing with a layer and a single material for each line color"),
                                  ('OBJECTS', "Objects", "A separate drawing object with a single material for each line color")])

    def invoke(self, context, event):
        if not prepare_import(self, context):
            return {'CANCELLED'}
        try:
            spec = movie_info(self.first) if self.standalone else validate_pair(self.first, self.second)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        w, h, fps, n = spec
        self.info = f"{w} × {h}" + (f"    /    {fps:g} fps    /    {n} frames" if fps else "    /    Still images")
        if self.standalone:
            self.level = 'High Detail'
            self.thickness = 1.02
            self.pigments = 40
            return context.window_manager.invoke_props_dialog(self, width=440, title='', confirm_text="Convert to Grease Pencil")
        try:
            context.window.cursor_set('WAIT')
            result = preview_pair(self.first, self.second, spec) if fps else still_preview(self.first, self.second)
            self.flip = result['swap']
            self.thumbnails = True
            self.hint = "Similar passes. Check the order before converting." if result['unsure'] else "Auto-assigned from video content"
        except Exception as exc:
            print(ADDON_NAME, "Preview failed", exc)
            self.hint = "Preview unavailable. Check the order manually."
        finally:
            context.window.cursor_set('DEFAULT')
        return context.window_manager.invoke_props_dialog(self, width=520, title='', confirm_text="Convert to Grease Pencil")

    def draw(self, context):
        layout = self.layout
        cfg = context.scene.psl_auto
        layout.label(text=PANEL_TITLE, **school_icon())
        if self.standalone:
            label = "Lines Only" if self.output == 'LINES' else "Fills Only"
            layout.label(text=label + "  /  " + Path(self.first).name, icon='FILE_MOVIE')
        else:
            layout.label(text="Separate Passes", icon='IMAGE_DATA' if is_still(self.first) else 'FILE_MOVIE')
            row = layout.row()
            for index, title in enumerate(("Lines", "Fills")):
                if index:
                    mid = row.column()
                    mid.alignment = 'CENTER'
                    mid.ui_units_x = 2
                    mid.prop(self, 'flip', text="", icon='ARROW_LEFTRIGHT', toggle=True)
                j = index ^ int(self.flip)
                col = row.box().column()
                col.alignment = 'CENTER'
                col.label(text=title)
                key = 'pass%d' % j
                if self.thumbnails and _school_icons and key in _school_icons:
                    col.template_icon(icon_value=_school_icons[key].icon_id, scale=4)
                col.label(text=Path((self.first, self.second)[j]).name)
            layout.label(text=self.hint, icon='INFO')
            layout.prop(self, 'output', expand=True)
        layout.label(text=self.info, icon='CHECKMARK')
        # Keep the dialog short. Blender hides the confirm button when a dialog is taller than the window.
        lines_only = self.standalone and self.output == 'LINES'
        if lines_only:
            draw_colors(layout, self)
        box = layout.box()
        box.row(align=True).prop(self, 'level', expand=True)
        row = box.row()
        if self.output != 'FILLS':
            row.prop(self, 'thickness')
        if self.output != 'LINES':
            row.prop(self, 'pigments')
        row = box.row()
        if self.output != 'FILLS' and not (lines_only and self.separate != 'OFF'):
            row.prop(self, 'clean_edges')
        draw_fit(row, self, context)
        still = is_still(self.first)
        row = box.row()
        row.prop(cfg, 'start', text='Start Frame')
        if still:
            return
        if not self.single:
            row.prop(cfg, 'video_step', text='Draw Every (frames)')
        range_control(box, cfg, 'video', hint=False)
        row = box.row()
        row.prop(self, 'single')
        if not self.single:
            row.prop(cfg, 'live_preview')
            box.prop(cfg, 'video_audio', text='Include Audio' if self.standalone else 'Include Audio from First Output Pass')
            row = box.row()
            row.prop(cfg, 'camera_reference')
            if cfg.camera_reference:
                row.prop(cfg, 'reference_alpha', slider=True)

    def execute(self, context):
        if not prepare_import(self, context):
            return {'CANCELLED'}
        cfg = context.scene.psl_auto
        try:
            a, b = (self.second, self.first) if self.flip else (self.first, self.second)
            if self.standalone:
                if self.output not in {'LINES', 'FILLS'} or self.second or self.flip or is_still(self.first):
                    raise ValueError("Choose one video and a single pass")
                a = b = self.first
                _, _, fps, n = movie_info(a)
            else:
                _, _, fps, n = validate_pair(a, b)
            fill_only = self.output == 'FILLS'
            values = video_settings(cfg)
            values.update(level_values(cfg, self.level))
            values.update(source='VIDEO', video_path=b if fill_only else a,
                          pass_file=b if self.output != 'LINES' else '', fill_only=fill_only,
                          video_mode='INK', color_mode='LINES', weight=self.thickness, clean_edges=self.clean_edges,
                          flat_limit=self.pigments, layer_mode='SIMPLE', material_mode='PALETTE',
                          sample_only=self.single, fit_camera=self.fit_camera)
            if self.separate != 'OFF':
                if not self.standalone or self.output != 'LINES':
                    raise ValueError("Separate by Color needs one line drawing video")
                if not self.inks:
                    find_colors(self)
                inks = joined_inks(self.inks)
                if not any(k['keep'] for k in inks):
                    raise ValueError("Choose at least one color")
                values.update(polarity='DARK', clean_edges=False, inks=inks, ink_objects=self.separate == 'OBJECTS')
            if is_still(a):
                still_passes(context, a, b, values, self.output, self.fit_camera)
                return {'FINISHED'}
            first = cfg.video_in
            last = first if self.single else min(cfg.video_out or n, n)
            if first > n or last < first:
                raise ValueError(f"Choose a range within the {n} source frames")
            render = context.scene.render
            if cfg.start + max(1, round((last-first+1)*render.fps/render.fps_base/fps)) - 1 > 1048574:
                raise ValueError("The range exceeds the Blender timeline limit")
            return begin_job(self, context, cfg, self.single, values)
        except Exception as exc:
            self.report({'ERROR'}, str(exc)[:240])
            return {'CANCELLED'}


class PSL_OT_import_lines(bpy.types.Operator):
    bl_idname = "psl.import_lines"
    bl_label = "Choose Line Drawing Video"
    bl_description = "Choose a line drawing video and review the settings. Its colors can go to separate layers or objects"
    bl_options = {'INTERNAL'}
    filepath: StringProperty(subtype='FILE_PATH', options={'HIDDEN', 'SKIP_SAVE'})
    filter_glob: StringProperty(default=_VIDEO_GLOB, options={'HIDDEN'})

    def invoke(self, context, event):
        if not prepare_import(self, context):
            return {'CANCELLED'}
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        if not Path(path).is_file():
            self.report({'ERROR'}, "Choose a video file")
            return {'CANCELLED'}
        return bpy.ops.psl.pass_settings('INVOKE_DEFAULT', first=path, standalone=True, output='LINES')


class PSL_OT_second_pass(bpy.types.Operator):
    bl_idname = 'psl.second_pass'
    bl_label = "Add Second Pass"
    bl_description = "Choose the matching file with the other pass"
    bl_options = {'INTERNAL'}
    first: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})
    filepath: StringProperty(subtype='FILE_PATH', options={'HIDDEN', 'SKIP_SAVE'})
    filter_glob: StringProperty(default=_VIDEO_GLOB, options={'HIDDEN'})
    fit_camera: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        self.filter_glob = _IMAGE_GLOB if is_still(self.first) else _VIDEO_GLOB
        self.filepath = os.path.dirname(self.first) + os.sep
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        return bpy.ops.psl.pass_settings('INVOKE_DEFAULT', first=self.first, second=bpy.path.abspath(self.filepath),
                                         fit_camera=self.fit_camera)


def open_passes(op):
    if len(op.files) == 2:
        other = os.path.join(os.path.dirname(op.filepath), op.files[1].name)
        return bpy.ops.psl.pass_settings('INVOKE_DEFAULT', first=op.filepath, second=other, fit_camera=op.fit_camera)
    return bpy.ops.psl.second_pass('INVOKE_DEFAULT', first=op.filepath, fit_camera=op.fit_camera)


def pass_action(layout, first, second, fit):
    if second:
        op = layout.operator('psl.pass_settings', text="Convert Separate Passes", icon='RENDERLAYERS')
        op.second = second
    else:
        op = layout.operator('psl.second_pass', text="Convert Separate Passes", icon='RENDERLAYERS')
    op.first = first
    op.fit_camera = fit


def video_choices(layout, path, fit):
    layout.operator_context = 'INVOKE_DEFAULT'
    layout.label(text="What does this video contain?", **school_icon())
    layout.separator()
    for mode, title, icon in (('LINES', "Lines Only", 'GREASEPENCIL'), ('FILLS', "Fills Only", 'COLOR')):
        action = layout.operator('psl.pass_settings', text=title, icon=icon)
        action.first = path
        action.standalone = True
        action.output = mode
        action.fit_camera = fit
    action = layout.operator('psl.drop_media', text="Lines & Fills", icon='RENDERLAYERS')
    action.filepath = path
    action.combined = True
    action.fit_camera = fit


def draw_drop_choices(layout, kind, path, names, fit):
    """Keep the original file order until a conversion mode has been chosen."""
    layout.operator_context = 'INVOKE_DEFAULT'
    layout.label(text=SCHOOL_NAME, translate=False, **school_icon())
    layout.separator()
    label = "Convert Entire Image" if kind == 'IMAGE' else "Convert Image Sequence"
    op = layout.operator('psl.drop_media', text=label, icon='GREASEPENCIL')
    op.filepath = path
    op.fit_camera = fit
    if kind == 'SEQUENCE':
        op.selection = json.dumps(names)
    if len(names) <= 2:
        second = os.path.join(os.path.dirname(path), names[1]) if len(names) == 2 else ''
        pass_action(layout, path, second, fit)


class PSL_OT_drop_choices(MediaImport, bpy.types.Operator):
    bl_idname = "psl.drop_choices"
    bl_label = DROP_LABEL
    bl_description = "Convert one video, two video passes, or images"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        try:
            kind, path = dropped_media(self)
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        names = [f.name for f in self.files if f.name]
        # The menu runs later, so remember where the files were dropped.
        fit = in_camera_view(context)

        if kind in {'PAIR', 'VIDEO'} and not prepare_import(self, context):
            return {'CANCELLED'}
        if kind == 'PAIR':
            other = os.path.join(os.path.dirname(path), names[1])
            bpy.ops.psl.pass_settings('INVOKE_DEFAULT', first=path, second=other, output='BOTH', fit_camera=fit)
            return {'FINISHED'}

        def choices(menu, ctx):
            if kind == 'VIDEO':
                video_choices(menu.layout, path, fit)
            else:
                draw_drop_choices(menu.layout, kind, path, names, fit)

        context.window_manager.popup_menu(choices)
        return {'FINISHED'}




class PSL_OT_drop_media(MediaImport, bpy.types.Operator):
    bl_idname = "psl.drop_media"
    bl_label = CONVERT_LABEL
    bl_description = "Convert a dropped image, image sequence or video in the current scene"
    bl_options = {'UNDO'}
    kind: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    combined: BoolProperty(options={'HIDDEN', 'SKIP_SAVE'})
    selection: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def prepare(self):
        try:
            if self.selection and not self.files:
                self.directory = os.path.dirname(self.filepath) + os.sep
                for name in json.loads(self.selection):
                    self.files.add().name = name
            self.kind, self.filepath = dropped_media(self)
            return True
        except ValueError as exc:
            self.report({'ERROR'}, str(exc))
            return False

    def invoke(self, context, event):
        if not self.prepare() or not prepare_import(self, context):
            return {'CANCELLED'}
        if self.kind == 'PAIR':
            return open_passes(self)
        if self.combined and self.kind == 'VIDEO':
            cfg = context.scene.psl_auto
            for key, value in level_values(cfg, 'High Detail').items():
                setattr(cfg, key, value)
            cfg.video_mode = 'INK'
            cfg.color_mode = 'SPLIT'
            cfg.weight = 1.0
            cfg.flat_limit = 40
        return context.window_manager.invoke_props_dialog(self, width=420,
            title='', confirm_text="Convert to Grease Pencil")

    def draw(self, context):
        header = self.layout.row(align=True)
        header.label(text=CONVERT_LABEL + " " + VERSION_LABEL, **school_icon())
        self.layout.separator()
        self.layout.label(text=Path(self.filepath).name, icon='FILE')
        if self.kind == 'VIDEO' and not self.combined:
            self.layout.operator_context = 'INVOKE_DEFAULT'
            add = self.layout.operator('psl.second_pass', text="Add Second Pass", icon='ADD')
            add.first = self.filepath
            add.fit_camera = self.fit_camera
        draw_import(self, context)

    def execute(self, context):
        if not self.prepare():
            return {'CANCELLED'}
        return MediaImport.execute(self, context)


class PSL_FH_viewport_media(bpy.types.FileHandler):
    bl_idname = "PSL_FH_viewport_media"
    bl_label = DROP_LABEL
    bl_import_operator = "PSL_OT_drop_choices"
    bl_file_extensions = ';'.join(sorted(_IMAGE_EXT | _VIDEO_EXT))

    @classmethod
    def poll_drop(cls, context):
        return bool(context.area and context.area.type == 'VIEW_3D' and
                    context.region and context.region.type == 'WINDOW' and
                    (context.mode == 'OBJECT' or in_draw_mode(context)) and not _job)


def draw_import(op, context):
    layout = op.layout
    cfg = context.scene.psl_auto
    layout.use_property_split = False
    layout.use_property_decorate = False
    kind = op.kind
    layout.label(text={'IMAGE': 'Image', 'VIDEO': 'Video', 'SEQUENCE': 'Image Sequence'}[kind], icon='GREASEPENCIL')
    if context.mode != 'OBJECT':
        layout.label(text='Switch to Object Mode before importing', icon='ERROR')
    image = kind == 'IMAGE'
    draw_basic(layout, cfg, image)
    box = layout.box()
    box.prop(cfg, 'start', text='Start Frame')
    draw_fit(box, op, context)
    if image:
        box.prop(cfg, 'animate')
        if cfg.animate:
            for field in ('order', 'speed', 'pause'):
                box.prop(cfg, field)
    else:
        if kind == 'SEQUENCE':
            box.label(text=f'{len(op.files)} images in numeric order' if isinstance(op, PSL_OT_drop_media) else 'Select files or a numbered image')
            range_control(box, cfg, 'seq')
            if not op.single:
                box.prop(cfg, 'exposure')
        else:
            range_control(box, cfg, 'video')
            if not op.single:
                box.prop(cfg, 'video_step', text='Draw Every (frames)')
                box.prop(cfg, 'video_audio')
        box.prop(op, 'single')
        if not op.single:
            box.prop(cfg, 'live_preview')
            if kind == 'VIDEO':
                draw_reference_settings(box, cfg)
    draw_advanced(layout, cfg, image, not image and not op.single)


class PSL_MT_import_media(bpy.types.Menu):
    bl_idname = "PSL_MT_import_media"
    bl_label = ADDON_NAME

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_DEFAULT'
        layout.enabled = not _job
        for kind, name, icon in [('IMAGE', 'Image…', 'IMAGE_DATA'), ('VIDEO', 'Video…', 'FILE_MOVIE'),
                               ('SEQUENCE', 'Image Sequence…', 'RENDER_ANIMATION')]:
            layout.operator('psl.import_' + kind.lower(), text=name, icon=icon)
        layout.separator()
        layout.operator('psl.import_lines', text="Lines Only…", icon='GREASEPENCIL')


def import_menu(self, context):
    self.layout.separator()
    self.layout.menu("PSL_MT_import_media", **school_icon())


# --- Progress and result notifications ---

def back_header(self, context):
    if context.area.as_pointer() in _return_views:
        self.layout.operator('psl.back_strip', icon='SEQUENCE')


_notice = None


def clock(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return '%d:%02d:%02d' % (minutes // 60, minutes % 60, seconds) if minutes >= 60 else '%02d:%02d' % (minutes, seconds)


def update_progress(job, state):
    now = time.monotonic()
    job['elapsed'] = now - job['started']
    if state:
        total = max(1, int(state['count']))
        done = min(total, max(0, int(state['index'])))
        job.update(total=total, done=done, frame=state.get('frame'), progress=min(.99, done / total))
        workers = state.get('workers', 1)
        if state.get('palette'):
            job['phase'] = 'Learning fill colors'
            job['progress'] *= .25
        elif done == total:
            job['phase'] = 'Creating object'
        elif done == 0 and job.get('values', {}).get('stream_frames'):
            job['phase'] = 'Tracing first frame'
        elif workers > 1 and total - done > 1:
            job['phase'] = 'Batch processing'
        else:
            job['phase'] = 'Tracing frames'
        values = job.get('values', {})
        if not state.get('palette') and (values.get('pass_file') or values.get('color_mode') == 'SPLIT' and values.get('video_mode') != 'EDGE'):
            job['progress'] = min(.99, .25 + .75 * job['progress'])
        if 2 <= done < total and state['seconds'] > 0 and done != job.get('estimate_at'):
            job['estimate'] = now + state['seconds'] * (total - done) / done
            job['estimate_at'] = done
    if job['cancel']:
        job['phase'] = 'Canceling'
    job['percent'] = min(99, round(100 * job['progress']))
    job['count'] = '%d / %d' % (job['done'], job['total']) if job['total'] else ''
    job['eta'] = 'Estimating…'
    if job['phase'] == 'Tracing first frame':
        job['eta'] = clock(job['elapsed']) + ' elapsed'
    elif job['phase'] == 'Creating object':
        job['eta'] = 'Finalizing…'
    elif job.get('estimate'):
        job['eta'] = '~' + clock(max(1, math.ceil(job['estimate'] - now))) + ' left'


def clear_notice():
    global _notice
    _notice = None
    redraw_video()


def auto_summary(ob):
    if not ob or not ob.get('Adjusted Samples'):
        return ''
    text = ob['Auto Adjustments'].splitlines()
    return ' · Auto: ' + ', '.join(text[:3]) + (' …' if len(text) > 3 else '')


def notify_result(job, title, ob=None):
    global _notice
    if ob and ob.get('Adjusted Samples'):
        title += ' · Auto adjusted %d' % ob['Adjusted Samples']
    _notice = dict(title=title, uid=ob.session_uid if ob else None, scene=job['destination'],
                 elapsed=clock(time.monotonic() - job['started']), retry=job['values'] if job['cancel'] and not ob else None)
    if not bpy.app.background:
        if bpy.app.timers.is_registered(clear_notice):
            bpy.app.timers.unregister(clear_notice)
        bpy.app.timers.register(clear_notice, first_interval=20.0)


class PSL_OT_result_action(bpy.types.Operator):
    bl_idname = "psl.result_action"
    bl_label = "Conversion Result"
    bl_options = {'INTERNAL'}
    action: StringProperty(default='SHOW')

    def execute(self, context):
        if not _notice or _job:
            return {'CANCELLED'}
        if self.action == 'DISMISS':
            clear_notice()
            return {'FINISHED'}
        if context.scene.session_uid != _notice['scene'] or context.mode != 'OBJECT':
            self.report({'WARNING'}, 'Return to the original scene in Object Mode')
            return {'CANCELLED'}
        if self.action == 'RETRY' and _notice['retry']:
            values = _notice['retry'].copy()
            return begin_job(self, context, None, values['sample_only'], values)
        ob = next((x for x in context.scene.objects if x.session_uid == _notice['uid']), None)
        if ob is None:
            self.report({'WARNING'}, 'Drawing no longer available')
            return {'CANCELLED'}
        areas = context.screen.areas
        area = next((a for a in areas if a.type == 'VIEW_3D'), None)
        if not area:
            area = max((a for a in areas if a.type == 'SEQUENCE_EDITOR'), key=lambda a: a.width * a.height, default=None)
            if area:
                _return_views[area.as_pointer()] = context.scene.session_uid
                area.type = 'VIEW_3D'
        if area:
            with context.temp_override(area=area, region=next(r for r in area.regions if r.type == 'WINDOW')):
                focus_drawing(context, ob)
        else:
            focus_drawing(context, ob)
        clear_notice()
        return {'FINISHED'}


def draw_notice(layout):
    if not _notice:
        return
    row = layout.row(align=True)
    ready = _notice['uid'] is not None
    row.label(text=_notice['title'] + ' · ' + _notice['elapsed'], icon='CHECKMARK' if ready else 'INFO')
    if ready or _notice['retry']:
        row.operator('psl.result_action', text='Show Drawing' if ready else 'Retry').action = 'SHOW' if ready else 'RETRY'
    row.operator('psl.result_action', text='', icon='X', emboss=False).action = 'DISMISS'


def progress_header(self, context):
    if not _job:
        draw_notice(self.layout)
        return
    j = _job
    # Reserve only the left margin, keeping Blender's status widgets intact.
    width = context.region.width / max(1., 20 * context.preferences.system.ui_scale)
    compact = width < 28
    meter_width = min(7.4, max(5., width - 12.)) if compact else 7.4
    group_width = meter_width + (8.7 if compact else 11.4)
    layout = self.layout.row(align=True)
    margin = (width - group_width) / 2 - .4
    if margin > 0:
        lead = layout.row(align=True)
        lead.ui_units_x = margin
        lead.label(text="")
    row = layout.row(align=True)
    if not compact:
        icon = row.row(align=True)
        icon.ui_units_x = 1.2
        icon.label(text="", **school_icon())
    meter = row.row(align=True)
    meter.ui_units_x = meter_width
    label = '%d%%' % j['percent']
    if meter_width >= 7.4:
        label = j['phase'] + '  ' + label
    meter.progress(factor=j['progress'], type='BAR', text=label)
    # Cancel stays attached to the bar.
    cancel = row.row(align=True)
    cancel.ui_units_x = 1.5 if compact else 3.3
    cancel.operator('psl.cancel_video', text='' if compact else 'Cancel', icon='CANCEL')
    gap = row.row(align=True)
    gap.ui_units_x = .3
    gap.label(text="")
    details = row.row(align=True)
    details.ui_units_x = 6.6
    text = (j['count'].replace(' ', '') + '  ' + j['eta']).strip()
    # Long clips keep the full time and drop the last word.
    details.label(text=text.removesuffix(' left') if len(text) > 20 else text)


def strip_progress_header(self, context):
    if _job:
        row = self.layout.row(align=True)
        row.ui_units_x = 12
        row.progress(factor=_job['progress'], type='BAR', text='%s  %d%%' % (_job['phase'], _job['percent']))


def draw_progress(layout, j):
    box = layout.box()
    box.label(text=j['name'], icon='GREASEPENCIL')
    box.label(text=j['phase'])
    box.progress(factor=j['progress'], type='BAR', text='%d%%' % j['percent'])
    for title, value in [('Frames processed', j['count'] or '—'), ('Elapsed', clock(j['elapsed'])), ('Estimated remaining', j['eta'])]:
        row = box.row()
        row.label(text=title)
        row.alignment = 'EXPAND'
        row.label(text=value)
    if j.get('received'):
        box.label(text='Drawing frame %d' % j['last']['number'], icon='GREASEPENCIL')
    box.operator('psl.cancel_video', icon='CANCEL')


# Video Editor integration.
# Read the active strip from the edit and link the drawing to the current 3D scene.


# --- Video Editor integration ---

def vse_scene(context):
    return getattr(context, 'sequencer_scene', context.scene)


def vse_active(context):
    owner = vse_scene(context)
    ed = owner.sequence_editor if owner else None
    if not ed:
        return None
    st = ed.active_strip
    return st if st and (st.select or st.select_left_handle or st.select_right_handle) else None


def vse_kind(strip):
    if strip and strip.type == 'MOVIE':
        return 'VIDEO'
    if strip and strip.type == 'IMAGE' and strip.elements:
        return 'STILL' if len(strip.elements) == 1 else 'SEQUENCE'
    return ''


def strip_range(strip, cfg):
    first = strip_value(strip, 'left_handle') + cfg.strip_first - 1
    end = min(strip_value(strip, 'right_handle'), strip_value(strip, 'left_handle') + cfg.strip_last) if cfg.strip_last else strip_value(strip, 'right_handle')
    return first, end


def strip_input(context, single):
    """Map the visible strip range to source frames without modifying the edit."""
    owner = vse_scene(context)
    st = vse_active(context)
    kind = vse_kind(st)
    if not kind:
        raise ValueError('Select a video, still image or image sequence strip')
    if st.parent_meta() or owner.sequence_editor.meta_stack:
        raise ValueError('Exit the meta strip and select a top-level strip')
    cfg = owner.psl_auto
    first, end = strip_range(st, cfg)
    if first >= end:
        raise ValueError('The range falls outside the active strip. Check From and To')
    if single:
        first = min(end - 1, max(first, owner.frame_current))
        end = first + 1

    rate = owner.render.fps / owner.render.fps_base
    start = first
    if start + end - first - 1 > 1048574:
        raise ValueError('The range exceeds the Blender frame limit')
    step = 1 if kind == 'STILL' else cfg.video_step
    frames = [first] if kind == 'STILL' else range(first, end, step)
    vals = video_settings(cfg)
    vals.update(start=start, video_path='', seq_dir='', seq_names='[]', seq_count=0, seq_label='',
                video_in=1, video_out=0, seq_first=1, seq_last=0, exposure=1,
                source='VIDEO' if kind == 'VIDEO' else 'SEQUENCE', sample_only=single)
    info = dict(kind=kind, name=st.name, first=first, end=end, step=step, fps=owner.render.fps,
              draw=kind == 'STILL' and cfg.strip_draw and end - first > 1 and not single)
    if kind == 'VIDEO':
        if st.retiming_keys:
            raise ValueError('This video has retiming keys. Convert a copy without retiming keys')
        if st.stream_index != 0:
            raise ValueError('Only the first video stream is supported')
        path = os.path.abspath(bpy.path.abspath(st.filepath, library=owner.library))
        _, _, fps, n = movie_info(path)
        # Match the strip timing even when frame rates differ.
        full = strip_value(st, 'content_duration') + strip_value(st, 'content_trim_start') + strip_value(st, 'content_trim_end')
        auto = abs(full - n) > .5 and abs(full - n * rate / fps) < 1.1
        if not auto and abs(full - n) > 1:
            raise ValueError('The duration differs from the video. Reload the original strip')
        factor = fps / rate if auto else 1.

        def sample(f):
            pos = max(0, min(strip_value(st, 'content_duration') - 1, round(f - strip_value(st, 'content_start'))))
            if st.use_reverse_frames:
                pos = strip_value(st, 'content_duration') - 1 - pos
            if st.strobe > 1:
                pos -= pos % st.strobe
            return max(1, min(n, 1 + int((strip_value(st, 'content_trim_start') + pos) * factor + 1e-6)))
        indexes = [sample(f) for f in frames]
        vals.update(video_path=path, video_in=min(indexes), video_out=max(indexes))
        info.update(indexes=indexes)
    else:
        directory = os.path.abspath(bpy.path.abspath(st.directory, library=owner.library))
        names = []
        for frame in frames:
            elem = st.strip_elem_from_frame(frame)
            if elem is None and kind == 'STILL':
                elem = st.elements[0]
            if elem is None:
                raise ValueError('Could not read the strip image at frame %d' % frame)
            names.append(elem.filename)
        if not os.path.isfile(os.path.join(directory, names[0])):
            raise ValueError('Missing image file ' + names[0])
        vals.update(seq_dir=directory, seq_names=json.dumps(names), seq_count=len(names),
                    seq_label=names[0] + (' … ' + names[-1] if len(names) > 1 else ''),
                    exposure=min(1000, end - first if kind == 'STILL' else step))
    vals['vse'] = info
    return vals


def strip_menu(self, context):
    if vse_kind(vse_active(context)):
        self.layout.separator()
        self.layout.operator('psl.convert_strip', **school_icon()).single = False


class PSL_OT_convert_strip(bpy.types.Operator):
    bl_idname = "psl.convert_strip"
    bl_label = CONVERT_LABEL
    bl_description = "Convert the active strip using the PSL Grease Pencil sidebar settings"
    single: BoolProperty(name="Preview Frame", default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return not _job and bool(vse_kind(vse_active(context)))

    def execute(self, context):
        try:
            if not prepare_import(self, context):
                return {'CANCELLED'}
            values = strip_input(context, self.single)
            result = begin_job(self, context, None, self.single, values)
            if _job:
                self.report({'INFO'}, 'Converting strip. See progress in N → PSL Grease Pencil')
            return result
        except Exception as exc:
            self.report({'ERROR'}, str(exc)[:240])
            return {'CANCELLED'}


def strip_result(context):
    return latest(context.scene, strip_only=True)


class PSL_OT_edit_strip(bpy.types.Operator):
    bl_idname = "psl.edit_strip"
    bl_label = "Edit Drawing"
    bl_description = "Show the drawing here. Return to the Video Editor from the 3D View header"

    def execute(self, context):
        ob = strip_result(context)
        if not ob or context.mode != 'OBJECT':
            self.report({'WARNING'}, 'Select the drawing and switch to Object Mode')
            return {'CANCELLED'}
        if context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        area = context.area
        _return_views[area.as_pointer()] = context.scene.session_uid
        area.type = 'VIEW_3D'
        focus_drawing(context, ob)
        area.tag_redraw()
        return {'FINISHED'}


class PSL_OT_back_strip(bpy.types.Operator):
    bl_idname = "psl.back_strip"
    bl_label = "Back to Video Editor"
    bl_description = "Restore the Video Editor in this area"

    def execute(self, context):
        if context.mode != 'OBJECT':
            self.report({'WARNING'}, 'Switch to Object Mode to return to the Video Editor')
            return {'CANCELLED'}
        area = context.area
        _return_views.pop(area.as_pointer(), None)
        area.type = 'SEQUENCE_EDITOR'
        area.spaces.active.show_region_ui = True
        area.tag_redraw()
        return {'FINISHED'}


_return_views = {}


class PSL_PT_strip(bpy.types.Panel):
    bl_label = PANEL_TITLE
    bl_idname = "PSL_PT_strip"
    bl_space_type = 'SEQUENCE_EDITOR'
    bl_region_type = 'UI'
    bl_category = SIDEBAR

    def draw_header(self, context):
        self.layout.label(text="", **school_icon())

    def draw(self, context):
        import textwrap
        layout = self.layout
        owner = vse_scene(context)
        if not owner:
            layout.label(text="Select a sequence scene", icon='INFO')
            return
        cfg = owner.psl_auto
        if _job:
            draw_progress(layout, _job)
        elif _status:
            if _notice:
                draw_notice(layout)
            for part in textwrap.wrap(_status, max(23, int(context.region.width / 8))):
                layout.label(text=part, icon='ERROR' if _failed else 'INFO')
        target = None if _job else strip_result(context)
        if target:
            out = layout.box()
            out.label(text=target.name, icon='GREASEPENCIL')
            if target.get('Adjusted Samples'):
                report = fold(out, cfg, 'ui_report', 'Auto Adjustments (%d)' % target['Adjusted Samples'])
                if report is not None:
                    report.label(text='Timeline frames')
                    for line in target['Auto Adjustments'].splitlines()[:30]:
                        report.label(text=line)
                    if len(target['Auto Adjustments'].splitlines()) > 30:
                        report.label(text='Full list in Object Custom Properties')
            out.operator("psl.edit_strip", icon='GREASEPENCIL')
        st = vse_active(context)
        kind = vse_kind(st)
        body = layout.column()
        body.enabled = not _job
        if kind:
            label = {'VIDEO': 'Video', 'STILL': 'Still Image', 'SEQUENCE': 'Sequence'}[kind]
            box = body.box()
            box.label(text=label + ' · ' + st.name, icon='FILE_MOVIE' if kind == 'VIDEO' else 'IMAGE_DATA')
            box.label(text='%d – %d  ·  %d frames' % (strip_value(st, 'left_handle'), strip_value(st, 'right_handle') - 1, strip_value(st, 'duration')))
            if _job:
                return
            draw_basic(body, cfg)
            box = body.box()
            range_control(box, cfg, 'strip')
            a, b = strip_range(st, cfg)
            if kind == 'STILL':
                box.prop(cfg, 'strip_draw')
                if cfg.strip_draw:
                    box.prop(cfg, 'order')
            else:
                box.prop(cfg, 'video_step', text='Draw Every (frames)')
                box.prop(cfg, 'live_preview')
                if kind == 'VIDEO':
                    draw_reference_settings(box, cfg)
            if a >= b:
                box.label(text='Check From and To', icon='ERROR')
            else:
                count = 1 if kind == 'STILL' else len(range(a, b, cfg.video_step))
                box.label(text='%d samples · %.2f s' % (count, (b - a) * owner.render.fps_base / owner.render.fps), icon='TIME')
            draw_advanced(body, cfg, live=kind != 'STILL', reset='psl.reset_strip')
            row = body.row()
            row.enabled = a < b
            row.operator('psl.convert_strip', text='Preview Frame', icon='IMAGE_DATA').single = True
            row = body.row()
            row.enabled = a < b
            row.scale_y = 1.45
            row.operator('psl.convert_strip', text='Convert to Grease Pencil', **school_icon()).single = False
        elif not _job:
            body.label(text="Select a video or image strip", icon='INFO')


class PSL_OT_reset_strip(bpy.types.Operator):
    bl_idname = 'psl.reset_strip'
    bl_label = 'Reset Settings'
    bl_options = {'UNDO'}

    def execute(self, context):
        cfg = vse_scene(context).psl_auto
        reset_options(cfg)
        return {'FINISHED'}


# --- Preferences, icon lifetime and registration ---

class PSL_AddonPreferences(bpy.types.AddonPreferences):
    bl_idname = __package__ or __name__

    def draw(self, context):
        import textwrap
        layout = self.layout
        width = max(28, min(82, int(context.region.width / (9 * (context.preferences.system.ui_scale or 1.0))) - 12))

        def paragraph(column, text):
            for line in textwrap.wrap(text, width):
                column.label(text=line, translate=False)

        intro = layout.column(align=True)
        paragraph(intro, "Edit strokes and fills in the current scene. Videos and image sequences create animated drawings.")
        box = layout.box()
        box.label(text="Where to Convert", **school_icon())
        for title, description in (
            ("3D Viewport", f"Choose {DROP_LABEL}. Drop one video to choose its content or two for separate passes."),
            ("File > Import", "Choose " + ADDON_NAME + ", then Image, Video or Image Sequence."),
            ("Video Editor", "Right-click a strip and choose " + CONVERT_LABEL + ". Press N and open " + SIDEBAR + " for settings."),
        ):
            col = box.column(align=True)
            col.label(text=title, icon='TRIA_RIGHT', translate=False)
            paragraph(col, description)


classes = (PSL_AddonPreferences, PSL_InkColor, PSL_Settings, PSL_OT_style, PSL_OT_import_media, PSL_OT_import_image, PSL_OT_import_video, PSL_OT_import_sequence,
           PSL_OT_pass_settings, PSL_OT_import_lines, PSL_OT_second_pass, PSL_OT_drop_choices, PSL_OT_drop_media, PSL_FH_viewport_media, PSL_MT_import_media, PSL_OT_convert_strip, PSL_OT_edit_strip,
           PSL_OT_back_strip, PSL_OT_reset_strip, PSL_PT_strip, PSL_OT_reset, PSL_OT_review,
           PSL_OT_cancel_video, PSL_OT_open_result, PSL_OT_link_audio, PSL_OT_result_action, PSL_OT_fit_camera)


_school_icons = None


def load_school_icon():
    global _school_icons
    from bpy.utils import previews
    if _school_icons is not None:
        return
    icons = previews.new()
    try:
        icons.load("teapot", str(Path(__file__).with_name("icons") / "logo.png"), 'IMAGE')
    except Exception as exc:
        previews.remove(icons)
        print(ADDON_NAME, "Could not load school logo", exc)
        return
    _school_icons = icons


def school_icon():
    if _school_icons and "teapot" in _school_icons:
        return {"icon_value": _school_icons["teapot"].icon_id}
    return {"icon": 'GREASEPENCIL'}


def release_school_icon():
    global _school_icons
    from bpy.utils import previews
    if _school_icons is not None:
        previews.remove(_school_icons)
        _school_icons = None


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.psl_auto = PointerProperty(type=PSL_Settings)
    load_school_icon()
    bpy.app.handlers.load_pre.append(before_open)
    bpy.types.TOPBAR_MT_file_import.append(import_menu)
    bpy.types.VIEW3D_HT_header.append(back_header)
    bpy.types.VIEW3D_MT_object.append(fit_menu)
    bpy.types.VIEW3D_MT_object_context_menu.append(fit_menu)
    bpy.types.STATUSBAR_HT_header.prepend(progress_header)
    bpy.types.SEQUENCER_HT_header.prepend(strip_progress_header)
    bpy.types.SEQUENCER_MT_context_menu.prepend(strip_menu)
    bpy.types.SEQUENCER_MT_preview_context_menu.prepend(strip_menu)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(import_menu)
    bpy.types.VIEW3D_HT_header.remove(back_header)
    bpy.types.VIEW3D_MT_object.remove(fit_menu)
    bpy.types.VIEW3D_MT_object_context_menu.remove(fit_menu)
    bpy.types.STATUSBAR_HT_header.remove(progress_header)
    bpy.types.SEQUENCER_HT_header.remove(strip_progress_header)
    bpy.types.SEQUENCER_MT_context_menu.remove(strip_menu)
    bpy.types.SEQUENCER_MT_preview_context_menu.remove(strip_menu)
    _return_views.clear()
    _results.clear()
    shutdown_video()
    release_school_icon()
    del bpy.types.Scene.psl_auto
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()


