# SPDX-License-Identifier: GPL-3.0-or-later
"""Local conversion worker running in a separate Blender process."""
from collections import deque, OrderedDict
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
import hashlib
import io
import subprocess
import importlib.util
import json
import math
import os
import sys
import time
import traceback
if __name__ != '__main__' or sys.argv[-1] != 'trace':
    import bpy
import numpy as np

if __name__ != '__main__':
    from . import tracing
    from .drawing import Book, record, attach_report
    ad = sys.modules[__package__]


def write_json(folder, name, data):
    tmp = folder / (name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    retry_io(os.replace, tmp, folder / name)


def same_drawing(previous, rgb, previous_alpha, alpha, mode, sequence):
    return classify_hold(previous, rgb, previous_alpha, alpha, mode, sequence)[0]


def classify_hold(previous, rgb, previous_alpha, alpha, mode, sequence):
    """Return (held, compression_only) using a single exact RGB comparison."""
    if mode == 'OFF' or previous is None or previous.shape != rgb.shape:
        return False, False
    if sequence and not np.array_equal(previous_alpha, alpha):
        return False, False
    if np.array_equal(previous, rgb):
        return True, False
    # Keep distinct sequence files pixel-exact. Compare compressed video to
    # the last actual key, so slow cumulative movements cannot drift away.
    if sequence or mode != 'AUTO' or not tracing.white_page(rgb):
        return False, False
    delta = np.abs(rgb - previous)
    if delta.max() > .25 or delta.mean() > .00165:
        return False, False
    d = delta.max(axis=2)
    if d.max() > .07:
        y, x = np.where(d > .07)
        local = np.pad(d, 1)
        if max(sum(local[y + j, x + i] for j in range(3) for i in range(3)), default=0) > .90:
            return False, False
    return True, True


def retry_io(operation, *args):
    # Windows may temporarily lock a file immediately after an atomic rename.
    for attempt in range(50):
        try:
            return operation(*args)
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(.025)


@lru_cache(maxsize=1)
def wire():
    spec = importlib.util.spec_from_file_location('psl_stream', Path(__file__).with_name('stream.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def serve(slot):
    # A closed pipe also ends this process if the coordinator goes away.
    cfg = SimpleNamespace(**json.loads((slot / 'config.json').read_text('utf8')))
    stream = wire()
    for msg in sys.stdin.buffer:
        if msg.strip() != b'trace' or (slot.parent / 'stop').exists():
            break
        with np.load(slot / 'pixels.npz', allow_pickle=False) as data:
            rgb, alpha = data['rgb'], data['alpha']
        lines, fills, note = tracing.sample_frame(rgb, alpha, cfg)
        retry_io(stream.publish, slot, 0, dict(note=note), lines, fills)
        del rgb, alpha, lines, fills


def worker_count(cfg, size, w, h):
    mode = getattr(cfg, 'processing', 'SERIAL')
    if mode == 'SERIAL' or size < 2 or cfg.sample_only:
        return 1
    requested = getattr(cfg, 'parallel_workers', 0)
    if mode == 'PARALLEL' and requested:
        return min(size, 6, max(1, requested))
    if size < 4:
        return 1
    count = min(4, max(1, (os.cpu_count() or 2) // 2), size)
    if sys.platform == 'win32':
        try:
            import ctypes
            mem = (ctypes.c_ulonglong * 8)()
            mem[0] = ctypes.sizeof(mem)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
                count = min(count, max(1, (mem[2] - 850_000_000) // (150_000_000 + 220 * w * h)))
        except (AttributeError, OSError):
            return 1
    return count


@contextmanager
def pipeline(folder, cfg, count, inputs):
    """Bound queued frames, reuse exact matches and release workers on every exit."""
    # All Blender scene access, exposure decisions and palette writes stay ordered.
    workers = []
    stream = wire()
    cache = OrderedDict()
    pending = deque()
    stopped = folder / 'stop'

    def launch():
        slot = folder / ('slot%d' % len(workers))
        slot.mkdir(exist_ok=True)
        for file in ('error.json', '0.npz'):
            (slot / file).unlink(missing_ok=True)
        write_json(slot, 'config.json', vars(cfg))
        exe = Path(sys.prefix) / ('bin/python.exe' if os.name == 'nt' else 'bin/python%d.%d' % sys.version_info[:2])
        if exe.is_file():
            args = [str(exe), '-I', str(Path(__file__).resolve()), '--', str(slot), 'trace']
        else:
            args = [bpy.app.binary_path, '--background', '--factory-startup', '--disable-autoexec',
                    '--offline-mode', '-t', '1', '--python-exit-code', '1', '--python',
                    str(Path(__file__).resolve()), '--', str(slot), 'trace']
        with (slot / 'worker.log').open('wb') as log:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        workers.append([slot, proc, None])
        return workers[-1]

    def collect():
        for worker in workers:
            slot, proc, item = worker
            if item is None:
                continue
            result = slot / '0.npz'
            if result.exists():
                item['data'] = retry_io(result.read_bytes)
                retry_io(result.unlink)
                worker[2] = None
            elif (slot / 'error.json').exists():
                msg = json.loads((slot / 'error.json').read_text('utf8'))['message']
                raise ValueError('Frame %s. %s' % (item['frame'], msg))
            elif proc.poll() is not None:
                raise RuntimeError('Trace worker stopped at frame %s. Try Serial processing.' % item['frame'])

    def schedule():
        for row, rgb, alpha in inputs:
            if stopped.exists():
                return
            item = {'frame': row[1]}
            if rgb is None:
                item['data'] = None
            else:
                key = None
                if getattr(cfg, 'frame_cache', False):
                    digest = hashlib.sha256()
                    for a in (rgb, alpha):
                        digest.update(repr((a.dtype, a.shape)).encode())
                        digest.update(np.ascontiguousarray(a))
                    key = digest.digest()
                if key in cache:
                    item = cache[key]
                    cache.move_to_end(key)
                else:
                    # Publish the first live drawing before starting any pool workers.
                    if count == 1 or (row[0] == 0 and getattr(cfg, 'stream_frames', False)):
                        lines, fills, note = tracing.sample_frame(rgb, alpha, cfg)
                        item['data'] = (lines, fills, note)
                    else:
                        while True:
                            collect()
                            free = next((x for x in workers if x[2] is None), None)
                            if free is None and len(workers) < count:
                                free = launch()
                            if free is not None:
                                break
                            if stopped.exists():
                                return
                            time.sleep(.015)
                        retry_io(lambda: np.savez(free[0] / 'pixels.npz', rgb=rgb, alpha=alpha))
                        free[2] = item
                        free[1].stdin.write(b'trace\n')
                        free[1].stdin.flush()
                    if key is not None:
                        cache[key] = item
                        if len(cache) > 12:
                            cache.popitem(last=False)
            yield row, item

    def output():
        jobs = iter(schedule())
        done = False
        while pending or not done:
            if stopped.exists():
                return
            collect()
            if pending and 'data' in pending[0][1]:
                row, item = pending.popleft()
                data = item['data']
                if isinstance(data, bytes):
                    head, lines, fills = stream.unpack(io.BytesIO(data))
                    data = (lines, fills, head['note'])
                elif data is not None:
                    # Book assigns material slots in place.
                    data = ([m.copy() for m in data[0]], [m.copy() for m in data[1]], data[2])
                yield row, data
            elif not done and len(pending) < 2 * count and (len(workers) < count or any(x[2] is None for x in workers)):
                job = next(jobs, None)
                if job is None:
                    done = True
                else:
                    pending.append(job)
            else:
                time.sleep(.015)
    try:
        yield output()
    finally:
        for slot, proc, item in workers:
            if item and proc.poll() is None:
                proc.terminate()
            try:
                proc.stdin.close()
            except OSError:
                pass
        for slot, proc, item in workers:
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            (slot / 'pixels.npz').unlink(missing_ok=True)


def convert(folder, settings):
    """Decode in source order, trace independent keys and commit in timeline order."""
    cfg = SimpleNamespace(**settings)
    vse = settings.get('vse')
    if not vse or not vse['draw']:
        cfg.order = 'TOP'
    if cfg.video_mode == 'EDGE':
        cfg.fine = False
    sequence = cfg.source == 'SEQUENCE'
    single = cfg.sample_only
    if sequence:
        names = json.loads(cfg.seq_names)
        first = cfg.seq_first
        last = first if single else min(cfg.seq_last or len(names), len(names))
        step = 1
        exposure = 1 if single else cfg.exposure
        fps = cfg.scene_rate
        indexes = range(first, last + 1)
        if not indexes:
            raise ValueError('The selected image range is empty')
        directory = Path(cfg.seq_dir)

        def read_image(number):
            name = names[number - 1]
            if not name or Path(name).name != name or Path(name).suffix.lower() not in ad._IMAGE_EXT:
                raise ValueError('Invalid image file name')
            try:
                return ad.read_pixels(str(directory / name), cfg.resolution)
            except Exception as exc:
                raise ValueError('Image %d · %s. %s' % (number, name, exc)) from exc
        first_frame = read_image(first)
        h, w = first_frame[1].shape
        label = ('PSL Preview • ' if single else 'PSL Sequence • ') + (directory.name or names[first - 1])[:36]
        end = cfg.start + len(indexes) * exposure - 1
    else:
        video = Path(cfg.video_path)
        w0, h0, fps, frames = ad.movie_info(str(video))
        scale = min(cfg.resolution / max(w0, h0), 1.)
        w, h = max(4, round(w0 * scale)), max(4, round(h0 * scale))
        first, last, step = cfg.video_in, min(cfg.video_out or frames, frames), cfg.video_step
        if first > last:
            raise ValueError("The selected video range is empty")
        indexes = range(first, last + 1, step)
        if single:
            indexes = range(first, first + 1)
            last = first
        source = bpy.context.scene
        rr = source.render
        rr.resolution_x = w
        rr.resolution_y = h
        rr.resolution_percentage = 100
        rr.fps = max(1, round(fps))
        rr.fps_base = rr.fps / fps
        rr.image_settings.file_format = 'PNG'
        rr.image_settings.compression = 0
        rr.image_settings.color_mode = 'RGB'
        rr.dither_intensity = 0.
        rr.use_sequencer = True
        source.view_settings.view_transform = 'Standard'
        source.view_settings.look = 'None'
        strip = source.sequence_editor_create().strips.new_movie("Source", str(video), 1, 1, fit_method='FIT')
        # Fit each rounded output dimension exactly. Uniform FIT can leave
        # partial black rows that bias the estimated paper color.
        if scale < 1. and min(w0 * scale, h0 * scale) >= 4:
            strip.transform.scale_x = w / w0
            strip.transform.scale_y = h / h0
        if ad.strip_value(strip, 'duration') < last:
            raise ValueError("The video ends earlier than expected. Set To to %d" % ad.strip_value(strip, 'duration'))
        label = ('PSL Preview • ' if single else 'PSL Video • ') + video.stem[:36]
        duration = max(1, round((last - first + 1) * cfg.scene_rate / fps))
        end = cfg.start + duration - 1
        if single:
            end = cfg.start
        if not vse and not single and cfg.scene_rate < fps:
            # Map sample times to the current frame rate, keeping the first sample.
            positions = {}
            for f in indexes:
                positions.setdefault(min(duration - 1, round((f - first) * cfg.scene_rate / fps)), f)
            indexes = list(positions.values())
        exposure = 1
        image = folder / 'frame.png'
        rr.filepath = str(image)
    if vse:
        if not sequence:
            indexes = vse['indexes']
        step = vse['step']
        end = cfg.start + vse['end'] - vse['first'] - 1
        label = ('PSL Preview • ' if single else 'PSL GP • ') + vse['name'][:42]
    pass_file = settings.get('pass_file')
    if pass_file:
        precision = importlib.import_module(ad.__package__ + '.precision')
        fill_only = settings.get('fill_only', False)
        if not fill_only:
            ad.validate_pair(str(video), pass_file)
            paint = source.sequence_editor.strips.new_movie("Fills", pass_file, 2, 1, fit_method='FIT')
            paint.transform.scale_x = strip.transform.scale_x
            paint.transform.scale_y = strip.transform.scale_y
        else:
            paint = strip

        def read_paint(frame):
            paint.mute = False
            if not fill_only:
                strip.mute = True
            try:
                source.frame_set(frame)
                image.unlink(missing_ok=True)
                bpy.ops.render.render(write_still=True, scene=source.name)
                rgb, _ = ad.read_pixels(str(image), max(w, h))
                return np.rint(rgb * 255).astype('u1')
            finally:
                paint.mute = True
                if not fill_only:
                    strip.mute = False

        # Learn one stable palette for this range, without retaining video frames.
        hist = np.zeros(256**3, np.int64)
        for j, frame in enumerate(indexes):
            if (folder / 'stop').exists():
                return
            write_json(folder, 'state.json', dict(index=j, count=len(indexes), frame=frame,
                                                  seconds=0, palette=True))
            precision.accumulate(hist, read_paint(frame))
        table = precision.prepare(precision.palette(hist, cfg.flat_limit))
        del hist
        label = ('PSL Fills · ' if fill_only else 'PSL Passes · ') + video.stem[:36]
    if not sequence:
        def read_movie(frame):
            source.frame_set(frame)
            image.unlink(missing_ok=True)
            ok = bpy.ops.render.render(write_still=True, scene=source.name)
            if 'FINISHED' not in ok or not image.exists():
                raise ValueError("Blender could not decode frame %d" % frame)
            return ad.read_pixels(str(image), max(w, h))

    if cfg.color_mode == 'SPLIT' and cfg.video_mode != 'EDGE':
        # Learn one stroke width, one ink and one palette for the whole range.
        separate = importlib.import_module(ad.__package__ + '.separate')
        spread = [indexes[k] for k in np.unique(np.linspace(0, len(indexes) - 1, min(7, len(indexes))).round().astype(int))]
        others = [indexes[k] for k in np.unique(np.linspace(0, len(indexes) - 1, min(40, len(indexes))).round().astype(int))]
        samples = spread + [f for f in others if f not in spread]

        def pages():
            for j, frame in enumerate(samples):
                if (folder / 'stop').exists():
                    return
                write_json(folder, 'state.json', dict(index=j, count=len(samples), frame=frame, seconds=0, palette=True))
                rgb, alpha = read_image(frame) if sequence else read_movie(frame)
                yield np.rint(255 * (1 - (1 - rgb) * alpha[:, :, None])).clip(0, 255).astype('u1')
        cfg.split = separate.learn(pages(), len(spread), cfg.flat_limit)
        if (folder / 'stop').exists():
            return
        if cfg.split is None:
            # No dark outlines in this clip.
            cfg.color_mode = 'PLUS'
    live = settings.get('stream_frames')
    stream = wire() if live else None
    book = Book(label, cfg, w, h)
    events = []
    note = ''

    def send(repeat, lines, fills):
        header = dict(near=near, note=note, number=number, source=int(f), repeat=repeat, w=w, h=h, label=label, fps=fps,
                      end=end, step=step, first=first, first_ink=first_ink, held=held)
        stream.publish(folder, i, header, lines, fills)
    start = time.monotonic()
    previous = previous_alpha = None
    near = 0
    held = blank = 0
    first_ink = None

    def inputs():
        nonlocal previous, previous_alpha, first_frame
        for i, f in enumerate(indexes):
            if (folder / 'stop').exists():
                return
            if vse:
                number = cfg.start + i * step
            elif sequence:
                number = cfg.start + (f - first) * exposure
            else:
                number = cfg.start + min(end - cfg.start, round((f - first) * cfg.scene_rate / fps))

            if pass_file and fill_only:
                yield (i, f, number, (h, w), False), None, None
                continue
            if sequence:
                if i == 0:
                    rgb, alpha = first_frame
                    first_frame = None
                else:
                    rgb, alpha = read_image(f)
            else:
                rgb, alpha = read_movie(f)
            repeat, near_hold = classify_hold(previous, rgb, previous_alpha, alpha, cfg.hold_mode, sequence)
            row = (i, f, number, alpha.shape, near_hold)
            if repeat and not pass_file:
                yield row, None, None
            else:
                previous, previous_alpha = rgb, alpha
                yield row, rgb, alpha

    count = worker_count(cfg, len(indexes), w, h)
    write_json(folder, 'state.json', dict(index=0, workers=count, count=len(indexes), frame=indexes[0], seconds=0))
    with pipeline(folder, cfg, count, inputs()) as results:
        for (i, f, number, shape, near_hold), data in results:
            if pass_file:
                # A line hold does not imply a color hold.
                strokes, accents, message = data or ([], [], '')
                color_marks = precision.marks(read_paint(f), table)
                data = strokes, accents + color_marks, message
            if data is None:
                held += 1
                near += int(near_hold)
                record(events, number, note)
                if live:
                    send(True, [], [])
            else:
                lines, fills, note = data
                record(events, number, note)
                if sequence and shape != (h, w):
                    # Fit curves into the first image canvas without stretching them.
                    ih, iw = shape
                    factor = min(w / iw, h / ih)
                    shift = .5 * (np.array([w - 1, h - 1]) - factor * np.array([iw - 1, ih - 1]))
                    for mark in lines + fills:
                        mark['p'] = mark['p'] * factor + shift
                        mark['width'] = mark['width'] * factor
                if not lines and not fills:
                    blank += 1
                elif first_ink is None:
                    first_ink = number
                if live:
                    send(False, lines, fills)
                    book.total += len(lines)
                    book.fills += len(fills)
                    book.points += sum(len(m['p']) for m in lines + fills)
                    book.details += sum(bool(m.get('detail')) for m in lines)
                else:
                    book.write(number, lines, fills)
                if vse and vse['draw'] and lines:
                    # Distribute strokes over the available time without extending the strip.
                    if cfg.layer_mode != 'COLOR':
                        lines = book.current_groups.get('Drawing', book.current_groups.get('Lines', lines))
                    by_layer = {}
                    for mark in lines:
                        by_layer.setdefault(mark['label'], 0.)
                        by_layer[mark['label']] += len(mark['p'])
                    mods = {}
                    pos = {key: 0. for key in by_layer}
                    length = sum(by_layer.values())
                    span = end - cfg.start
                    for key in by_layer:
                        m = book.ob.modifiers.new(key, 'GREASE_PENCIL_BUILD')
                        m.tree_node_filter = key
                        m.mode, m.transition, m.time_mode = 'SEQUENTIAL', 'GROW', 'PERCENTAGE'
                        m.use_percentage = True
                        m.show_in_editmode = False
                        m.show_expanded = False
                        mods[key] = m
                    done = 0
                    for mark in lines:
                        key = mark['label']
                        m = mods[key]
                        n = len(mark['p'])
                        for inc in (0, n):
                            m.percentage_factor = min(1., (pos[key] + inc) / by_layer[key])
                            m.keyframe_insert('percentage_factor', frame=cfg.start + span * (done + inc) / length)
                        pos[key] += n
                        done += n
                    for bag in book.ob.animation_data.action.layers[0].strips[0].channelbags:
                        for fc in bag.fcurves:
                            for pt in fc.keyframe_points:
                                pt.interpolation = 'LINEAR'
                    for key in ('Ink Details', 'Color Fills', 'Background', 'Fills'):
                        if key in book.layers:
                            l = book.layers[key]
                            for frame, alpha_value in ((max(cfg.start, end - 2), 0.), (end, 1.)):
                                l.opacity = alpha_value
                                l.keyframe_insert('opacity', frame=frame)
            write_json(folder, 'state.json', dict(index=i + 1, workers=count, count=len(indexes), frame=f, seconds=time.monotonic() - start))
    if (folder / 'stop').exists():
        return
    if first_ink is None and not (sequence and single):
        if cfg.color_mode == 'FILLS' and cfg.video_mode != 'EDGE':
            raise ValueError('No flat colors found on light paper. Try Automatic.')
        raise ValueError("No strokes detected. Lower the threshold, change the method or select another range.")
    write_json(folder, 'state.json', dict(index=len(indexes), count=len(indexes), frame=indexes[-1], seconds=time.monotonic() - start))
    ob = book.ob
    book.activate()
    attach_report(ob, events)
    ob['Method'] = cfg.video_mode
    ob[ad.ADDON_NAME] = ad.VERSION
    ob['Strokes'] = book.total
    ob['Fills'] = book.fills
    ob['Recovered Details'] = book.details
    ob['Drawing Start'] = cfg.start
    ob['Drawing End'] = end
    if sequence:
        ob['Source Sequence'] = directory.name
        ob['Frames per Image'] = exposure
        ob['Files by Frame'] = '\n'.join('%d  %s' % (cfg.start + j * exposure, names[n - 1]) for j, n in enumerate(indexes))
    else:
        ob['Source Video'] = video.name
        ob['Video Path'] = str(video)
    if pass_file:
        ob['Fills Path'] = pass_file
        ob['Pass Mode'] = 'Precision Fills' if fill_only else 'Separate Passes'
    ob['Source Range'] = [first, last]
    ob['Source Size'] = [w, h]
    if vse:
        ob['Source Strip'] = vse['name']
        ob['Timeline Range'] = [vse['first'], vse['end'] - 1]
        if sequence and vse['kind'] == 'STILL':
            ob['Source Image'] = names[0]
    ob['Step'] = step
    ob['Samples'] = len(indexes)
    ob['Exact Repeats'] = held - near
    ob['Compression Holds'] = near
    ob['Source FPS'] = fps
    # Show the finished still when its first key starts with an empty build.
    ob['Focus Frame'] = end if vse and vse['draw'] else (first_ink if first_ink is not None else cfg.start)
    ob['Fine Line'] = bool(cfg.fine)
    ob['Preview'] = bool(single)
    if vse:
        # A blank key ends the exposure at the right handle.
        for layer in book.layers.values():
            layer.frames.new(end + 1)
    if (folder / 'stop').exists():
        return
    if live:
        write_json(folder, 'properties.json', {k: v.to_list() if hasattr(v, 'to_list') else v for k, v in ob.items()})
    else:
        bpy.data.libraries.write(str(folder / 'drawing.blend'), {ob}, compress=True)
    write_json(folder, 'done.json', dict(count=len(indexes), held=held, blank=blank, first=first_ink,
                                         strokes=book.total, points=book.points, seconds=time.monotonic() - start))


if __name__ == "__main__":
    folder = Path(sys.argv[sys.argv.index('--') + 1])
    try:
        # An isolated Python worker needs only the tracing modules. The coordinator
        # loads the package without registering UI classes in background Blender.
        trace_only = sys.argv[-1] == 'trace'
        name = 'psl_trace_only' if trace_only else 'psl_engine'
        path = Path(__file__).with_name('__init__.py')
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        if trace_only:
            # An empty package, so the tracing modules can import each other.
            tracing = importlib.import_module(name + '.tracing')
            serve(folder)
        else:
            spec.loader.exec_module(module)
            ad = module
            tracing = ad.tracing
            Book = ad.Book
            record = ad.record
            attach_report = ad.attach_report
            convert(folder, json.loads((folder / 'input.json').read_text(encoding="utf-8")))
    except Exception as exc:
        traceback.print_exc()
        write_json(folder, 'error.json', dict(message=str(exc)[:480]))
        raise
