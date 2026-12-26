# Pepe-School-Land Video to Grease Pencil

**[⬇ Download the latest version (beta)](https://github.com/PepeSchoolLand/video-to-grease-pencil/releases/latest)** · [Manual](docs/manual.md)

A free Blender add-on that converts 2D animation into **editable Grease Pencil drawings**. Give it a video, an image sequence or a single image and get real strokes and fills you can edit, sculpt and recolor in your 3D scene.

![A playing video is dragged into Blender, becomes a Grease Pencil drawing and is sculpted](docs/images/video-to-drawing.gif)

*Pencil test from the film **Wolfwalkers** (Cartoon Saloon, 2020) — see [Credits](#credits).*

It also works with color animation:

![Dropping a video into Blender, choosing Lines and Fills, and watching the drawings appear](docs/images/convert.gif)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

| Color animation | Pencil test |
|---|---|
| ![A color clip next to its Grease Pencil conversion](docs/images/before-after-color.gif) | ![A pencil test next to its Grease Pencil conversion](docs/images/before-after-lines.gif) |
| Princess Mononoke fan art by **@tuatsss** | From the film **Wolfwalkers** (Cartoon Saloon, 2020) |

## Download and install

1. Open [**Releases**](https://github.com/PepeSchoolLand/video-to-grease-pencil/releases/latest) and download `Pepe-School-Land_Video_to_Grease_Pencil_0_5_20_beta.zip`. Do not unzip it.
2. In Blender, open **Edit > Preferences > Add-ons > Install from Disk** and select the ZIP.

Do not use the green **Code > Download ZIP** button to install. That is the source code, not the add-on.

### Blender versions

**Recommended: Blender 5.3.** This is the version used to test the add-on and record the videos.

It should also work in **Blender 4.5 LTS, 5.0, 5.1 and 5.2**, but these versions have only had basic automated tests. Versions before 4.5 are not supported.

Tested on Windows. Linux and macOS have not been tested.

## Quick start

In Object Mode, drag a video into the 3D Viewport and choose what it contains:

| Option | Use it for |
|---|---|
| **Lines Only** | Pencil tests and line art on white. It can also give [each line color its own layer or object](docs/manual.md#grease-pencil-layers-or-objects-by-color) |
| **Fills Only** | A flat color pass without outlines |
| **Lines & Fills** | Finished flat-color animation with dark outlines |

### New line and color separation

Since 0.5.20, **Lines & Fills** uses a new algorithm to separate the lines from the color of a single video. It is much more robust than the previous one, above all in drawings with dark hair or clothes: outlines stay complete, dark shades keep their own color and fewer bits of line end up in the color.

It is not perfect. It needs black or very dark lines, and gray pencil sketches still do not separate well. The previous method is still available. See [the manual](docs/manual.md#split-lines-and-color).

### Best way to bring in lines and color

Export your animation as **two videos, one with only the lines and one with only the color**, and drag **both at once**. The add-on detects which is which and creates a single drawing with Lines above Fills. This gives the cleanest result, because nothing has to be guessed.

![Two videos, one with lines and one with color, are dragged together into Blender and converted into one drawing](docs/images/separate-passes.gif)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

Both videos need a white background and the same size, frame rate and length. See [Separate passes](docs/manual.md#separate-passes).

### Other ways to import

You can also use **File > Import > Pepe-School-Land Video to Grease Pencil**, or right-click a strip in the Video Editor.

> **Color conversion is not perfect.** It can leave small gaps between colors, patches of a similar color, rough edges or dark shades merged into black, even when you use separate line and color videos. Expect some cleanup. See [Color artifacts](docs/manual.md#color-artifacts) and [Remaining gaps](docs/manual.md#remaining-gaps) with two videos.

![Enlarged areas of a conversion: light bits around a small buckle, gaps where fine lines meet, and patches of a similar color](docs/images/color-gaps.png)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

## Grease Pencil layers or objects by color

If a line drawing uses a different color for each character, **Lines Only** can send each one to its own layer or object. If a character shows up as two colors, you can join them before converting. See [the manual](docs/manual.md#grease-pencil-layers-or-objects-by-color).

![A line video of a blue parrot and a red pirate becomes two separate drawings](docs/images/pirate-by-color.gif)

*Pirate and parrot animation by **Sergi Miranda** — see [Credits](#credits).*

## Edit the result

**Move points.** Lines and fills are real Grease Pencil geometry.

![Moving the points of an ear in Edit Mode](docs/images/edit-points.gif)

**Sculpt.** Push and pull the lines with the Grease Pencil brushes, as in the first video on this page.

**Recolor.** Change the materials and the whole animation follows.

![Changing the fill materials recolors all frames](docs/images/recolor.gif)

**Use it in 3D.** The drawing is a normal object in your scene.

![Orbiting around the animated drawing](docs/images/orbit.gif)

## Features

- Strokes with variable width and color, on separate Lines and Fills layers
- Shared materials, so one change recolors a fill across the whole animation
- Live preview while converting, with progress and cancel
- Repeated drawings held automatically
- Fits the drawing to the camera when you drop the file in camera view
- Optional audio, and the source video as a camera background
- Runs locally: no AI, no account, no uploads

## Best results

Use clean digital animation on white or light paper, with dark lines and flat colors. Photographic footage, gradients, heavy texture and difficult scans may need a lot of cleanup. Try **Preview One Frame** before converting a long video.

**High Detail can be slow.** It is the default and gives the finest lines, but long, high-resolution or very detailed videos can take a long time. See [Conversion time](docs/manual.md#conversion-time) for faster options.

The add-on traces each frame. It does not create in-betweens.

See the [manual](docs/manual.md) for every setting.

## Report a problem

Open an [issue](https://github.com/PepeSchoolLand/video-to-grease-pencil/issues) with your Blender version, operating system, the settings you used and the error message. A short clip or frame helps, but only share material you have permission to publish.

## Development

```
python tests/run.py "path/to/blender"
python tools/build.py
```

Both need Python 3.11 or later. Tests run in a temporary Blender profile. Design notes are in [docs/es](docs/es) (Spanish).

## Credits

- **Wolfwalkers** (2020): pencil test from the film by Cartoon Saloon, directed by Tomm Moore and Ross Stewart.
- **Princess Mononoke fan art**: animation by **@tuatsss**, based on the film by Studio Ghibli.
- **Pirate and parrot**: animation by **Sergi Miranda**.

The footage belongs to its respective owners. It is shown only to demonstrate the conversion, is not included in the add-on and is not covered by its GPL license.

## License

[GPL-3.0-or-later](LICENSE). Made by [Pepe-School-Land](https://pepe-school-land.com).

### Name and logo

The GPL covers the code. It does not grant trademark rights to the Pepe-School-Land name or logo. Do not use them to promote or sell your own version, or to suggest that it is official. Mark modified versions as changed and keep the original copyright and license notices.
