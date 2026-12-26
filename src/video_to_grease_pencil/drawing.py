# SPDX-License-Identifier: GPL-3.0-or-later
"""Map traced marks to Blender materials, layers, keyframes and drawing attributes."""
import json
import bpy
import numpy as np


def linear(c):
    c = np.clip(np.asarray(c), 0, 1)
    return tuple(np.where(c < .04045, c / 12.92, ((c + .055) / 1.055)**2.4).tolist())


# Blender 4.5 still exposes the legacy annotation collection separately.
def gp_data():
    return getattr(bpy.data, 'grease_pencils_v3', bpy.data.grease_pencils)


def pigment_name(c):
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*np.clip(c, 0., 1.))
    if v < .14:
        return 'Black'
    if s < .13:
        return 'White' if v > .92 else 'Gray'
    if v < .68 and .04 < h < .12:
        return 'Brown'
    return ('Red', 'Orange', 'Yellow', 'Lime', 'Green', 'Teal', 'Cyan', 'Azure', 'Blue', 'Violet', 'Magenta', 'Pink')[int(h * 12 + .5) % 12]


def compatible_material(mat, key, rgba, fill):
    if not mat or mat.library or mat.get('PSL Material') != key or not mat.users or not mat.is_grease_pencil:
        return False
    style = mat.grease_pencil
    if not style or style.show_fill != fill or style.show_stroke == fill or style.mode != 'LINE':
        return False
    if style.stroke_style != 'SOLID' or style.fill_style != 'SOLID' or mat.animation_data:
        return False
    value = style.fill_color if fill else style.color
    return all(abs(a - b) < .00001 for a, b in zip(value, rgba))


def reuse_loaded(data):
    # The offline worker has no access to the destination file's materials.
    incoming = set(data.materials)
    existing = {}
    for m in bpy.data.materials:
        if m not in incoming and m.get('PSL Material'):
            existing.setdefault(m['PSL Material'], []).append(m)
    for i, mat in enumerate(list(data.materials)):
        key = mat.get('PSL Material')
        style = mat.grease_pencil
        fill = style.show_fill
        rgba = style.fill_color if fill else style.color
        for other in existing.get(key, ()):
            if compatible_material(other, key, rgba, fill):
                data.materials[i] = other
                if not mat.users:
                    bpy.data.materials.remove(mat)
                break


def material(data, color, fill, cfg, tag=None):
    prefix = cfg.material_prefix.strip()
    role = 'Fill' if fill else 'Ink'
    name = prefix + role + ('_' + tag if tag else '')
    rgba = linear(color) + (1.,)
    key = json.dumps([prefix, role, cfg.material_mode, tag, [round(x, 6) for x in rgba]])
    if cfg.reuse_materials:
        for old in bpy.data.materials:
            if compatible_material(old, key, rgba, fill):
                data.materials.append(old)
                return
    mat = bpy.data.materials.new(name)
    mat['PSL Material'] = key
    data.materials.append(mat)
    bpy.data.materials.create_gpencil_data(mat)
    style = mat.grease_pencil
    style.show_stroke = not fill
    style.show_fill = fill
    style.color = style.fill_color = mat.diffuse_color = rgba
    style.mode = 'LINE'


def ink_material(data, name, color):
    """One material draws both the lines and the solid marks of an ink."""
    mat = bpy.data.materials.new(name)
    data.materials.append(mat)
    bpy.data.materials.create_gpencil_data(mat)
    style = mat.grease_pencil
    style.show_stroke = style.show_fill = True
    style.color = style.fill_color = mat.diffuse_color = linear(color) + (1.,)
    style.mode = 'LINE'


def limited_slots(data, banks, items, fill, cfg):
    # Keep one stable set of slots across all frames of this drawing.
    bank = banks[int(fill)]
    compact = cfg.material_mode == 'COMPACT'
    cap = 1 if compact else (cfg.max_fill_materials if fill else cfg.max_ink_materials)
    if fill and not compact and cfg.color_mode in {'FLAT', 'PLUS', 'SPLIT'}:
        cap = cfg.flat_limit
    ordered = sorted(items, key=lambda m: (not m.get('paint'), -len(m['p'])))
    if not compact and not fill and not bank and len(ordered) > cap:
        # Seed with a long stroke, then prioritize distinct hues over
        # antialiasing shades of a single color.
        candidates = np.asarray([m['color'] for m in ordered])
        nearest = np.full(len(ordered), np.inf)
        chosen = []
        k = 0
        for _ in range(cap):
            chosen.append(k)
            nearest = np.minimum(nearest, ((candidates - candidates[k])**2).sum(1))
            k = int(nearest.argmax())
            if nearest[k] <= .18**2:
                break
        picked = set(chosen)
        ordered = [ordered[i] for i in chosen] + [m for j, m in enumerate(ordered) if j not in picked]
    for s in ordered:
        c = np.asarray(s['color'])
        exact = fill and (compact or (not s.get('paint') and s.get('exact')))
        if fill:
            s['exact'] = bool(exact)
        elif compact and 'tint' not in s:
            s['tint'] = np.broadcast_to(c, (len(s['p']), 3))
        # Background shading and small marks already carry per-curve colors.
        # Reserve the palette budget for editable solid paint.
        kind = 'compact' if compact else ('detail' if exact else 'pigment')
        shade = c
        if kind != 'pigment':
            c = shade = np.array([1., 1., 1.] if fill else [0., 0., 0.])
        if kind == 'detail' and s.get('solid'):
            # Solid view ignores per-curve colors, so give ink marks an ink base.
            kind, shade = 'mark', np.asarray(s['color'])
        distances = [float(np.linalg.norm(c - t[0])) if t[2] == kind else 10. for t in bank]
        # Ink marks and washes share one place in the palette budget.
        kinds = {t[2] for t in bank}
        paired = kind in {'mark', 'detail'} and kind not in kinds and bool(kinds & {'mark', 'detail'})
        used = len(bank) - ({'mark', 'detail'} <= kinds)
        if (used < cap or paired) and min(distances, default=10.) > ((.065 if cfg.color_mode in {'FLAT', 'PLUS', 'SPLIT'} else .12) if fill else .18):
            tag = None if compact else ('Details' if exact else pigment_name(c))
            if tag:
                ordinal = 1 + sum(x[3] == tag for x in bank)
                label = tag if ordinal == 1 else tag + '_' + str(ordinal).zfill(2)
            else:
                label = None
            bank.append((c, len(data.materials), kind, tag))
            material(data, shade, fill, cfg, label)
            i = len(bank) - 1
        else:
            if min(distances) >= 10 and not exact and not compact:
                # A single allowed slot may have been used for exact shading.
                # Inline colors on earlier curves are unaffected by reassignment.
                i = 0
                old = data.materials[bank[i][1]]
                slot = bank[i][1]
                tag = pigment_name(c)
                material(data, c, fill, cfg, tag)
                new = data.materials[-1]
                data.materials[slot] = new
                data.materials.pop(index=len(data.materials) - 1)
                if old.users == 0:
                    bpy.data.materials.remove(old)
                bank[i] = (c, slot, kind, tag)
            else:
                i = int(np.argmin(distances))
        s['slot'] = bank[i][1]
        s['index'] = i
        if fill and s.get('paint') and not banks[2]:
            banks[2].append(bank[i])


# --- Layer order and attribute writes ---

def group_curves(lines, fills, cfg, swatches):
    mode = cfg.layer_mode
    if mode == 'COLOR':
        # Keep ink groups stable even when all colors share one material.
        for s in sorted(lines, key=lambda mark: -len(mark['p'])):
            c = s['color']
            dist = [np.linalg.norm(c - t) for t in swatches]
            if len(swatches) < cfg.colors and min(dist, default=10.) > .12:
                swatches.append(c)
                s['_ink'] = len(swatches)
            else:
                s['_ink'] = int(np.argmin(dist)) + 1
    # Draw opaque paint first, then open ink and closed ink accents.
    groups = {}

    def add(s, key, closed):
        s['_closed'] = closed
        s['label'] = 'Drawing' if mode == 'SINGLE' else key
        groups.setdefault(s['label'], []).append(s)
    for paint in (False, True):
        for s in fills:
            if not s.get('solid') and bool(s.get('paint')) == paint:
                label = ('Color Fills' if paint else 'Background') if mode == 'COLOR' else 'Fills'
                add(s, label, True)
    for s in lines:
        add(s, 'Ink %02d' % s['_ink'] if mode == 'COLOR' else 'Lines', False)
    for s in fills:
        if s.get('solid'):
            add(s, 'Ink Details' if mode == 'COLOR' else 'Lines', True)
    return groups


def group_inks(lines, fills, inks):
    """Collect the marks of each named ink. Inks that share a name share a layer."""
    groups = {}
    for marks, closed in ((fills, True), (lines, False)):
        for s in marks:
            s['_closed'] = closed
            s['label'] = inks[s['ink']]['name']
            groups.setdefault(s['label'], []).append(s)
    return groups


def split_objects(ob, scene):
    """Move every layer to an object of its own, with its own single material."""
    names = [layer.name for layer in ob.data.layers]
    parts = [ob]
    for _ in names[1:]:
        other = ob.copy()
        other.data = ob.data.copy()
        for collection in ob.users_collection or (scene.collection,):
            collection.objects.link(other)
        parts.append(other)
    for part, name in zip(parts, names):
        data = part.data
        for layer in [x for x in data.layers if x.name != name]:
            data.layers.remove(layer)
        mat = next(m for m in data.materials if m.get('PSL Ink') == name)
        curves = 0
        for frame in data.layers[0].frames:
            index = frame.drawing.attributes.get('material_index')
            if index and len(index.data):
                curves += len(index.data)
                index.data.foreach_set('value', np.zeros(len(index.data), np.int32))
        data.materials.clear()
        data.materials.append(mat)
        part.name = data.name = name
        part['Strokes'], part['Fills'] = curves, 0
    return parts


def arrange(data, layers):
    if not layers:
        return
    for name in ('Color Fills', 'Background', 'Fills'):
        if name in layers:
            data.layers.move_bottom(layers[name])
    for key in sorted(k for k in layers if k.startswith('Ink ') and k != 'Ink Details'):
        data.layers.move_top(layers[key])
    if 'Ink Details' in layers:
        data.layers.move_top(layers['Ink Details'])
    if 'Fills' in layers:
        layers['Fills'].lock = 'Lines' in layers
    for key in ('Lines', 'Drawing', 'Ink 01', 'Ink Details', 'Color Fills', 'Fills', 'Background'):
        if key in layers:
            data.layers.active = layers[key]
            break


def put_frame_mixed(d, strokes):
    closed = np.array([s['_closed'] for s in strokes], dtype=np.bool_)
    # An ink material can also fill, so open strokes must say they do not.
    if closed.any() or 'ink' in strokes[0]:
        for name in ('cyclic', 'hide_stroke'):
            d.attributes.new(name, 'BOOLEAN', 'CURVE').data.foreach_set('value', closed)
        d.attributes.new('fill_opacity', 'FLOAT', 'CURVE').data.foreach_set('value', closed.astype(np.float32))
        # A fill ID on an open stroke makes Blender close it with an invisible edge, which stops the Fill tool.
        ids = np.cumsum([not s.get('hole') for s in strokes], dtype=np.int32)
        ids[~closed] = 0
        d.attributes.new('fill_id', 'INT', 'CURVE').data.foreach_set('value', ids)
        if any(s.get('exact') for s in strokes):
            rgba = np.zeros((len(strokes), 4), np.float32)
            for i, s in enumerate(strokes):
                if closed[i] and s.get('exact'):
                    rgba[i] = (*linear(s['color']), 1.)
            d.attributes.new('fill_color', 'FLOAT_COLOR', 'CURVE').data.foreach_set('color', rgba.ravel())
    if any('tint' in s for s in strokes):
        rgba = np.zeros((sum(len(s['p']) for s in strokes), 4), np.float32)
        start = 0
        for s in strokes:
            end = start + len(s['p'])
            if 'tint' in s:
                colors = s['tint']
                rgba[start:end, :3] = np.where(colors < .04045, colors / 12.92, ((colors + .055) / 1.055)**2.4)
                rgba[start:end, 3] = 1.
            start = end
        d.attributes.new('vertex_color', 'FLOAT_COLOR', 'POINT').data.foreach_set('color', rgba.ravel())


def put_frame(layer, number, strokes, h, w):
    d = layer.frames.new(number).drawing
    if not strokes:
        return
    d.add_strokes([len(t['p']) for t in strokes])
    xy = np.concatenate([t['p'] for t in strokes])
    unit = 10. / max(w, h)
    pos = np.zeros((len(xy), 3), np.float32)
    pos[:, 0] = (xy[:, 0] + .5 - w * .5) * unit
    pos[:, 2] = (h * .5 - xy[:, 1] - .5) * unit
    d.attributes['position'].data.foreach_set("vector", pos.ravel())

    def attr(name, typ, domain, values):
        a = d.attributes.get(name)
        if a is None:
            a = d.attributes.new(name, typ, domain)
        a.data.foreach_set("value", values)
    radius = np.maximum(.0001, np.concatenate([t['width'] for t in strokes]) * unit * .5)
    attr('radius', 'FLOAT', 'POINT', np.asarray(radius, dtype=np.float32))
    # Most ink is opaque. Allocate one buffer per drawing instead of one per mark.
    opacity = np.ones(len(xy), np.float32)
    offset = 0
    for mark in strokes:
        end = offset + len(mark['p'])
        if 'alpha' in mark:
            opacity[offset:end] = mark['alpha']
        offset = end
    attr('opacity', 'FLOAT', 'POINT', opacity)
    attr('material_index', 'INT', 'CURVE', np.array([t['slot'] for t in strokes], np.int32))
    put_frame_mixed(d, strokes)
    d.tag_positions_changed()


class Book:
    """Keep palette and layer state for one conversion, in timeline order."""

    def __init__(self, label, cfg, w, h):
        self.cfg, self.w, self.h = cfg, w, h
        self.data = gp_data().new(label)
        self.data.stroke_depth_order = '2D'
        self.ob = bpy.data.objects.new(label, self.data)
        self.layers = {}
        self.inks = [[], [], []]
        self.last = {}
        self.total = self.fills = self.points = self.details = 0
        self.pigments = {}
        self.swatches = []
        self.first_line = None
        self.first_fill = None

    def activate(self):
        arrange(self.data, self.layers)
        for ink in reversed(getattr(self.cfg, 'inks', None) or ()):
            if ink['name'] in self.layers:
                self.data.layers.move_top(self.layers[ink['name']])
                self.data.layers.active = self.layers[ink['name']]
        slot = self.first_line if self.first_line is not None else self.first_fill
        if slot is not None:
            self.ob.active_material_index = slot

    def add(self, key):
        layer = self.data.layers.new(key, set_active=True)
        layer.use_lights = False
        layer.use_onion_skinning = False
        self.layers[key] = layer

    def assign(self, items, fill, paint=False):
        if paint and (getattr(self.cfg, 'pass_file', '') or self.cfg.color_mode == 'SPLIT'):
            for mark in items:
                color = mark['color']
                key = tuple(np.rint(color * 255).astype(int))
                if key not in self.pigments:
                    self.pigments[key] = len(self.data.materials)
                    material(self.data, color, True, self.cfg, pigment_name(color) + '_%02d' % len(self.pigments))
                mark['slot'] = self.pigments[key]
            return
        if self.cfg.material_mode != 'INDIVIDUAL':
            limited_slots(self.data, self.inks, items, fill, self.cfg)
            return
        bank = self.inks[2 if paint else int(fill)]
        limit = 32767 if paint else (16 if fill else self.cfg.colors)
        cache = {}
        for s in sorted(items, key=lambda a: -len(a['p'])):
            key = tuple(np.round(s['color'] * 24))
            if key not in cache:
                c = s['color']
                dist = [np.linalg.norm(c - t[0]) for t in bank]
                if len(bank) < limit and min(dist, default=10.) > (.12 if not fill else .035):
                    bank.append((c, len(self.data.materials)))
                    material(self.data, c, fill, self.cfg, pigment_name(c))
                    i = len(bank) - 1
                else:
                    i = int(np.argmin(dist))
                cache[key] = (bank[i][1], i)
            s['slot'], i = cache[key]
            s['index'] = i

    def assign_inks(self, marks):
        for s in marks:
            ink = self.cfg.inks[s['ink']]
            name = ink['name']
            if name not in self.pigments:
                self.pigments[name] = len(self.data.materials)
                ink_material(self.data, name, ink['color'])
                self.data.materials[-1]['PSL Ink'] = name
            s['slot'] = self.pigments[name]

    def write(self, number, lines, fills):
        inks = getattr(self.cfg, 'inks', None)
        if inks:
            self.assign_inks(lines + fills)
        else:
            self.assign(lines, False)
            self.assign([s for s in fills if s.get('paint')], True, True)
            self.assign([s for s in fills if not s.get('paint')], True)
        if lines and self.first_line is None:
            self.first_line = lines[0]['slot']
        if fills and self.first_fill is None:
            self.first_fill = fills[0]['slot']
        groups = group_inks(lines, fills, inks) if inks else group_curves(lines, fills, self.cfg, self.swatches)
        self.current_groups = groups
        for key in groups:
            if key not in self.layers:
                self.add(key)
        for key, layer in self.layers.items():
            items = groups.get(key, [])
            if items or self.last.get(key, False) or self.cfg.source == 'SEQUENCE':
                put_frame(layer, number, items, self.h, self.w)
            self.last[key] = bool(items)
        self.activate()
        self.total += len(lines)
        self.details += sum(bool(s.get('detail')) for s in lines)
        self.fills += len(fills)
        self.points += sum(len(s['p']) for s in lines + fills)


# --- Stroke-by-stroke animation for still images ---

def build(ob, lines, labels, fill, cfg, fps):
    # Each layer has a modifier on the shared drawing timeline.
    mods, total, counts = {}, dict.fromkeys(labels, 0), {}
    for mark in lines:
        total[mark['group']] += len(mark['p'])
    for key, label in labels.items():
        m = ob.modifiers.new(label, 'GREASE_PENCIL_BUILD')
        m.tree_node_filter = label
        m.mode, m.transition, m.time_mode = 'SEQUENTIAL', 'GROW', 'PERCENTAGE'
        m.use_percentage, m.show_in_editmode, m.show_expanded = True, False, False
        mods[key], counts[key] = m, 0
    f = cfg.start
    table = []
    for i, s in enumerate(lines):
        k = s['group']
        m = mods[k]
        n, a = len(s['p']), counts[k]
        duration = max(2, round(fps * (.055 + s['length'] / cfg.speed)))
        fractions = [(0, 0.), (duration, 1.)]
        if duration > 7:
            fractions[1:1] = [(2, 1.6 / duration), (duration - 2, 1 - 1.6 / duration)]
        for t, frac in fractions:
            m.percentage_factor = min(1., (a + n * frac + .01) / total[k])
            m.keyframe_insert(data_path='percentage_factor', frame=f + t, group=labels[k])
        counts[k] += n
        table.append((i + 1, f, f + duration, k + 1))
        f += duration + cfg.pause
    for bag in ob.animation_data.action.layers[0].strips[0].channelbags:
        for fc in bag.fcurves:
            for pt in fc.keyframe_points:
                pt.interpolation = 'LINEAR'
    if fill:
        fill.opacity = 0.
        fill.keyframe_insert('opacity', frame=f)
        f += max(3, round(.4 * fps))
        fill.opacity = 1.
        fill.keyframe_insert('opacity', frame=f)
    ob['Drawing Start'] = cfg.start
    ob['Drawing End'] = f
    ob['Stroke Order'] = '\n'.join('%04d   %d–%d   L%02d' % row for row in table)
    return f


# --- Per-frame diagnostics stored on the finished object ---

def record(events, number, note):
    if not note:
        return
    if events and events[-1][2] == note and events[-1][1] + 1 == number:
        events[-1][1] = number
    else:
        events.append([number, number, note])


def describe(events):
    return '\n'.join(('%d' % a if a == b else '%d to %d' % (a, b)) + ' - ' + note for a, b, note in events)


def attach_report(ob, events):
    if events:
        ob['Auto Adjustments'] = describe(events)
        ob['Adjusted Samples'] = sum(b - a + 1 for a, b, _ in events)


