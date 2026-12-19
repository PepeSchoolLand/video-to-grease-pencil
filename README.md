# Pepe-School-Land Video to Grease Pencil

A free Blender add-on that converts 2D animation into **editable Grease Pencil drawings**. Give it a video, an image sequence or a single image and get real strokes and fills you can edit, sculpt and recolor in your 3D scene.

![Source video, the converted Grease Pencil drawing and the same drawing recolored by material](docs/images/demo.gif)

*Synthetic demo clip, converted with version 0.5.12 and rendered in Blender 5.2.*

## Download and install

1. Open [**Releases**](https://github.com/PepeSchoolLand/video-to-grease-pencil/releases/latest) and download `Pepe-School-Land_Video_to_Grease_Pencil_0_5_13.zip`. Do not unzip it.
2. In Blender, open **Edit > Preferences > Add-ons > Install from Disk** and select the ZIP.

Do not use the green **Code > Download ZIP** button to install. That is the source code, not the add-on.

Requires **Blender 4.5 LTS to 5.3**. Tested on Windows. Linux and macOS have not been tested.

## Quick start

In Object Mode, drag a video into the 3D Viewport and choose what it contains:

| Option | Use it for |
|---|---|
| **Lines Only** | Pencil tests and line art on white |
| **Fills Only** | A flat color pass without outlines |
| **Lines & Fills** | Finished flat-color animation with dark outlines |

Got separate line and color videos? Drag **both at once**. This gives the cleanest result. Both files must match in size, frame rate and length.

You can also use **File > Import > Pepe-School-Land Video to Grease Pencil**, or right-click a strip in the Video Editor.

## Features

- Strokes with variable width and color, on separate Lines and Fills layers
- Shared materials, so one change recolors a fill across the whole animation
- Live preview while converting, with progress and cancel
- Repeated drawings held automatically
- Optional audio, and the source video as a camera background
- Runs locally: no AI, no account, no uploads

## Best results

Use clean digital animation on white or light paper, with dark lines and flat colors. Photographic footage, gradients, heavy texture and difficult scans may need a lot of cleanup. Try **Preview One Frame** before converting a long video.

The add-on traces each frame. It does not create in-betweens.

See the [full manual](src/psl_autodraw/README.md) for every setting.

## Report a problem

Open an [issue](https://github.com/PepeSchoolLand/video-to-grease-pencil/issues) with your Blender version, operating system, the settings you used and the error message. A short clip or frame helps, but only share material you have permission to publish.

## Development

```
python tests/run.py "path/to/blender"
python tools/build.py
```

Both need Python 3.11 or later. Tests run in a temporary Blender profile. Design notes are in [docs/es](docs/es) (Spanish).

## License

[GPL-3.0-or-later](LICENSE). Made by [Pepe-School-Land](https://pepe-school-land.com).

### Name and logo

The GPL covers the code. It does not grant trademark rights to the Pepe-School-Land name or logo. Do not use them to promote or sell your own version, or to suggest that it is official. Mark modified versions as changed and keep the original copyright and license notices.
