# Pepe-School-Land Video to Grease Pencil 0.5.20 beta

**[⬇ Download the latest version](https://github.com/PepeSchoolLand/video-to-grease-pencil/releases/latest)**

Convert local images, image sequences and videos to editable Grease Pencil drawings. Blender 5.3 is recommended. See [Compatibility](#compatibility) for earlier versions.

## The process at a glance

![A playing video is dragged into Blender, becomes a Grease Pencil drawing and is sculpted](images/video-to-drawing.gif)

*Pencil test from the film **Wolfwalkers** (Cartoon Saloon, 2020) — see [Credits](#credits).*

The same steps with a color animation:

![Dropping a video into Blender, choosing Lines and Fills, and watching the drawings appear](images/convert.gif)

1. Drop a video into the 3D Viewport.
2. Choose Lines Only, Fills Only or Lines & Fills.
3. Check the settings and click **Convert to Grease Pencil**.
4. The drawings appear as they are traced. The videos speed this up: the 96 frames of the color animation took about five minutes.

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

### Color animation

![A color clip next to its Grease Pencil conversion](images/before-after-color.gif)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

#### Color artifacts

Since 0.5.20, Lines & Fills uses a new and much more robust algorithm to separate lines and color. See [Split Lines and Color](#split-lines-and-color).

Converting a color video is still not perfect. The add-on has to guess which pixels are ink and which are paint, so you may see artifacts:

- Very dark colors can merge into black. This happens much less since 0.5.20. The example above was recorded with the previous method, and part of the dark hair loses its shading.
- Edges around dark areas can look rough, and small color patches or gaps can appear.
- Similar shades can become one color, and the result can vary slightly from frame to frame.

If you can export lines and color as two videos, use [Separate passes](#separate-passes). This usually gives a cleaner result.

### Separate passes

**This is the best way to convert an animation with lines and color.** Export two videos from your drawing software, one with only the lines and one with only the color, and drag both into the 3D Viewport at the same time.

![Two videos, one with lines and one with color, are dragged together into Blender and converted into one drawing](images/separate-passes.gif)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).* *The two videos were prepared for this example. The players and the dragged thumbnails are illustrated. The dialog, conversion and result are recorded in Blender.*

1. **Lines video:** dark lines on white, without color. Keep hidden lines hidden by filling the shapes with white.
2. **Color video:** flat colors on white, without outlines.
3. Give both the same size, frame rate and number of frames.
4. Select both files and drag them in together. The file names and order do not matter.
5. Check the thumbnails. The add-on assigns Lines and Fills from the content. If they are the wrong way round, click the arrows between them.
6. Click **Convert to Grease Pencil**. You get one object with Lines above Fills.

**Fills Only** and separate passes use their own method for flat colors, so their dialog has no Advanced Settings. Do not use Flat Colors Plus for a video without lines, because it treats dark colors as ink. Neighboring colors overlap slightly under each other to avoid gaps.

#### Remaining gaps

**Two separate videos give a cleaner result, but not a perfect one.** Small gaps can remain, mostly around thin or very small shapes. They are easy to miss at normal size and show up when you zoom in:

![Enlarged areas of a conversion: light bits around a small buckle, gaps where fine lines meet, and patches of a similar color](images/color-gaps.png)

*Princess Mononoke fan art animation by **@tuatsss** — see [Credits](#credits).*

1. **Light bits around small dark details**, where a few pixels are read as another color.
2. **Gaps where fine lines meet**, such as hair or fur, because the color does not always reach the line.
3. **Patches of a similar color** along the border between two colors.

The add-on already fills specks of one or two pixels and very thin white gaps. Larger white highlights are kept.

To reduce them:

- Use a clean, high-quality video with flat colors and clear outlines.
- Try **Preview One Frame** and compare the Detail levels before converting the whole video.
- Fix what remains by editing the strokes, fills and materials. To hide a speck, unlock the Fills layer and delete the small light shape or extend the color around it.

#### More details

- You can also use two still images. Drop them and choose Convert Separate Passes. If you drop only one, select the other file next, even from another folder.
- The preview guesses which file is which. Check the thumbnails and swap them if needed.
- Both passes share a palette of up to 40 colors, learned from the selected range.
- The default line thickness here is 1.02.
- **Clean White Edges** is on by default. It removes the white specks on fine lines and tips, most visible over dark colors. Colored lines and wide pale lines are kept.
- Audio and camera reference use the line video, or the color video for Fills Only.

### Pencil test

![A pencil test next to its Grease Pencil conversion](images/before-after-lines.gif)

*Pencil test from the film **Wolfwalkers** (Cartoon Saloon, 2020) — see [Credits](#credits).*

Both clips use **Lines & Fills**. Lines Only rejects this pencil test with "Too much ink coverage" because the gray hill covers a large area. Use Lines & Fills when a pencil test has gray or painted areas.

<a id="one-color-per-character"></a>

### Grease Pencil layers or objects by color

![A line video of a blue parrot and a red pirate becomes two separate drawings](images/pirate-by-color.gif)

*Pirate and parrot animation by **Sergi Miranda** — see [Credits](#credits).*

Animators often draw each character in a different color. **Separate by Color** finds those colors in a single video and gives each one its own layer or object, so you can edit one character without touching the others. Here, the blue parrot and the red pirate became two objects.

1. Drag the video into the 3D Viewport and choose **Lines Only**, or use **File > Import > Pepe-School-Land Video to Grease Pencil > Lines Only**.
2. In **Separate by Color**, choose **Layers** for one drawing with a layer per character, or **Objects** for one object per character. The add-on looks for the line colors used along the video and lists them.
3. Name each character. Uncheck the colors you do not need, such as timing notes or the camera frame.
4. If one character shows up as two colors, [join them](#join-colors).
5. Press **Convert to Grease Pencil**.

![Lines Only settings with Separate by Color set to Layers and four colors listed](images/separate-by-color-options.png)

| Separate by Color | Result |
|---|---|
| **Off** (default) | All the lines stay together in one drawing |
| **Layers** | One drawing with a layer for each color. Best when the characters move together or you want to animate them in one object |
| **Objects** | One drawing object for each color. Best when you want to place or move each character on its own |

#### Join colors

Sometimes one character shows up as two colors. In the pirate video, a few darker lines are listed as **Red 2** and **Blue 2**.

![The menu of Blue 2 lists the other colors. After joining Blue 2 with Blue and Red 2 with Red, only two colors remain](images/join-colors.png)

1. Press the link button at the end of the row you want to join, here **Blue 2**.
2. In **Join With**, choose the color that should absorb it, here **Blue**. Both rows become one and their percentages are added.
3. Do the same with **Red 2** and **Red**.
4. To undo it, click the joined color below the row.

You can join as many colors as you need. They are converted as one ink, with the name and color of the row you chose, so lines are not cut where the shade changes.

#### Materials and limits

Every character gets **a single material**. Light strokes keep their softness as opacity, so you can recolor a character by changing one material. Click a color to change it before converting.

Keep in mind:

- It is only for line drawings on light paper. Do not use it for videos with color fills.
- It cannot tell apart characters drawn in the same color. If one character mixes two colors, join them in the list.
- Where two lines cross, the one below can have a small gap, and a few short marks can end up with the wrong character.

### Edit the result

These examples use a drawing made from [two videos](#separate-passes).

![Moving the points of an ear in Edit Mode](images/edit-points.gif)

![Changing the fill materials recolors all frames](images/recolor.gif)

Change the fill color of the **Ref_** materials to recolor every frame.

![Orbiting around the animated drawing](images/orbit.gif)

The result is a normal object in your 3D scene.

### Fit the drawing to your camera

**Fit Drawing to Camera** places, turns and scales the drawing so that it fills the view of the scene camera. The drawing is never stretched or cropped. If its proportions differ from the render size, it is centered with space around it.

| Where you drop the file | Default |
|---|---|
| Camera view | On. The drawing fills the camera |
| Any other view | Off. The drawing is created at the world origin, facing front |

You can change the checkbox before converting. It is also available in **File > Import**, where it starts off. Without a perspective or orthographic scene camera it is disabled.

To fit a drawing you have already converted, select it in Object Mode, right-click it and choose **Fit to Camera**. The option is also in the **Object** menu. Use it after a Video Editor conversion too.

If the camera is animated, the drawing is fitted at its start frame and does not follow the camera afterward. The button uses the current frame.

## Where to convert

Convert images, image sequences and videos into editable Grease Pencil strokes and fills in the current scene. Videos and sequences create animated drawings.

- **3D Viewport** - Choose Pepe-School-Land Convert to Grease Pencil. For one video, choose Lines Only (ink), Fills Only (Precision Fills), or Lines & Fills (Split Lines and Color). Two videos open Separate Passes directly.
- **File > Import** — Choose Pepe-School-Land Video to Grease Pencil, then Image, Video, Image Sequence or Lines Only.
- **Video Editor** — Right-click a strip to convert it, or press N and open PSL Grease Pencil for settings.

![Import menu with Image, Video, Image Sequence and Lines Only](images/import-menu.png)

## Compatibility

**Recommended: Blender 5.3.** This is the version used to test the add-on and record the videos.

It should also work in **Blender 4.5 LTS, 5.0, 5.1 and 5.2**, but these versions have only had basic automated tests. Versions before 4.5 are not supported.

The same ZIP works in all of them. In Blender 4.5 the Video Editor uses the active scene. In newer versions it may have its own editing scene.

## First frame

With Live Preview on, the first frame is traced and shown before the rest. The bar says Tracing first frame and then Batch processing, or Tracing frames in Serial. Turn off Live Preview to work in parallel from the start.

## Performance

For videos and image sequences, open Advanced Settings > Performance.

- **Processing:** Automatic uses up to four processes, depending on the clip, the CPU and the free memory. Parallel lets you choose 2–6 workers (0 is automatic). Serial uses one.
- More workers need more RAM.
- **Frame Cache** reuses up to 12 identical drawings within a conversion.

## Install

Open Edit → Preferences → Add-ons → Install from Disk, select Pepe-School-Land_Video_to_Grease_Pencil_0_5_20_beta.zip and allow Blender to replace the previous version. Keep the ZIP intact.

## Draw Mode and crossings

If a Grease Pencil object is in Draw Mode, the add-on switches it to Object Mode before importing. Other editing modes are left alone.

With High Detail, Separate Fine Lines also rebuilds the lines where they cross. It needs visible ink on both sides, so fully hidden lines are not rebuilt. Per-Point Color and Clean Junctions keep overlaps from getting too dark.

## Import and drop

In Object Mode, drop one video, one image or several images onto the 3D Viewport. Choose Pepe-School-Land Convert to Grease Pencil, pick a mode, check the settings and confirm.

- Several images are sorted by number.
- A single numbered image stays a still. To load its whole series, use Import Image Sequence.
- The Video Editor has its own controls.

## Camera background

When a full video conversion finishes, the original video is added as a background of the active camera. Turn off **Use as Camera Background** before converting to skip it.

- Change its opacity in Camera Data Properties > Background Images.
- It does not appear in final renders.
- Use a front-facing camera and matching frame rates.
- Without a camera, the drawing is still created.

## Separate Fine Lines

Keep High Detail or enable Advanced Settings > Detection > Separate Fine Lines for narrow strokes on light paper. It separates strokes that are very close together, and takes more time. Dense or oversized frames use the standard tracer.

## Color Detection

Choose Auto or Ink first. Outlines ignores this option.

- **Automatic** keeps ink and paint.
- **Lines Only** leaves out the paint.
- **Fills Only** keeps the flat color without the ink.

To recolor, open Color Fills, choose the matching Fill # material in Material Properties and change its Fill color. All the drawings that use it change, including other objects of a similar color that share the material. Ink Details holds small dark marks, and Background can hold gray washes.

It works best with broad, saturated shapes on light paper. Pastel colors, gradients, very narrow patches and colors that touch without a line may need cleanup. Import older conversions again to use the new materials.

## Digital animation

With Auto, Fine Line and Clean Junctions refine thin strokes on white, remove points that are not needed and recover flat saturated fills.

**Hold Drawings**, in Advanced Settings, controls repeated drawings in videos and image sequences:

- **Auto** holds exact repeats. In videos on white, it also ignores small compression changes.
- **Exact Only** protects subtle motion.
- **Off** writes every drawing.

Image sequences only hold identical images. Timing and audio do not change.

## Auto method

Auto is the default for new settings. Older settings and saved presets keep their own method.

1. Auto tries Ink with your settings.
2. If a frame has too much ink, it tries again with higher thresholds, up to 0.90.
3. If that fails, it traces Outlines, with one ink color and no fills.
4. If the frame is still too dense, it is left blank and the conversion goes on.

This is decided frame by frame. To see which frames changed, look at Auto Adjustments in Object Properties > Custom Properties. Adjusted Samples counts them, including repeated frames.

## Detail and presets

![The same frame converted from two videos with Draft, Balanced and High Detail](images/detail-levels.png)

### Conversion time

**High Detail can be slow**, especially with long, high-resolution or very detailed videos. As a reference, 72 color frames at 1920 px wide took about three minutes on a powerful desktop PC. A slower computer can take much longer.

To save time:

- Use **Preview One Frame** to check the settings first.
- Use **Draft** for quick tests and **Balanced** when you do not need the finest lines.
- Convert a short range, or increase **Draw Every (frames)** to trace fewer drawings.

You can cancel a conversion and keep the frames that are already done.

### Presets

| Detail | Max Side | Smallest mark | Use it for |
|---|---|---|---|
| **Draft** | 960 px | 8 px | Quick tests, with simplified details |
| **Balanced** | 1600 px | 5 px | A balance of speed and detail |
| **High Detail** (default) | 2560 px | 2 px | The finest lines. It can also pick up noise |

Max Side limits the size used for tracing. Small videos are not enlarged.

- The Detail buttons change only the tracing settings. If you edit one by hand, the level shows Custom. **Restore** goes back to the last level.
- **Reset All Settings** also resets timing and preview options.
- **Save as Preset**, in My Presets, stores your own style. Click its name to load it or X to delete it. It keeps the method and thickness, but not files, audio, timing or preview options.

## Video Editor

![The Video Editor with the PSL Grease Pencil sidebar open](images/video-editor.png)

1. Select the picture strip of a video, a still image or an image sequence.
2. Press N and open PSL Grease Pencil. Use Ink for line art or Outlines for shaded footage.
3. To convert only a part, set Range to Custom and choose From and To. From 1 and To 0 cover the whole strip. Draw Every 2 frames draws every other frame.
4. Right-click the strip and choose Pepe-School-Land · Convert to Grease Pencil, or use the button in the sidebar. Preview Frame converts a single frame.
5. Click Edit Drawing to see the result in the 3D View. In Object Mode, Back to Video Editor returns.

For stills, Animate Stroke by Stroke spreads the drawing over the selected range. Reset Settings restores the defaults.

Each conversion adds a new object to the active 3D scene, at the same timeline frames as the strip. Your strips and sound do not change, and the Video Editor preview still shows the original edit.

Limits:

- Trims are respected. Transforms, crops, effects and transitions are not.
- Use top-level strips without retiming keys.
- Only the first video stream is read.
- If the editing scene and the 3D scene have different frame rates, they can play at different speeds.

## File import

1. In Object Mode, choose File → Import → Pepe-School-Land Video to Grease Pencil → Image, Video or Image Sequence.
2. Select the files. For a sequence, select several files or one numbered image.
3. Adjust the settings in the sidebar. If you do not see them, click the gear icon.
4. Click the import button. Progress and Cancel appear in the status bar.

Use F3 → Show Drawing to frame the result. Unless it is fitted to the camera, the drawing is created at the world origin, so repeated conversions overlap. Hide the earlier ones in the Outliner.

The add-on keeps your camera, world, resolution and frame rate. It can extend the playback end to fit the animation. Videos follow the scene frame rate. For image sequences, set Frames per Image.

**Include Audio** is off by default. Turn it on before converting, or choose Add Original Audio afterward. Keep the source file. Videos with a variable frame rate may need manual sync.

## Tracing

- For faint strokes, lower Threshold or Minimum Length. Raise Relative Threshold if small specks appear.
- Enable Clean Junctions to refine intersections. Preserve Details and Isolated Dots help retain small marks such as pupils.
- For textured footage, try Outlines and adjust Contrast and Filtering.
- Reduce Max Side for quicker tests. The analysis limit affects the detail of the drawing.

Conversion runs locally. The included worker uses Blender in the background. Save your .blend to keep the editable objects. The source code is included under GPL-3.0-or-later.

## Conversion progress

The status bar shows the progress and the time left, once two frames are done. In the Video Editor, open N → PSL Grease Pencil to see the elapsed time and the source name.

- **Live Preview** adds each drawing to the scene as it is finished. **Follow Frame** moves the playhead with it. Both are on by default.
- Do not edit the drawing or change modes until the conversion ends.
- **Show Drawing** appears for 20 seconds at the end. Later, use F3 → Show Drawing.
- **Cancel** stops the conversion. Leave Keep converted frames checked to keep what is done, without audio. Before the first frame, or without Live Preview, nothing is kept.
- **Retry** uses the same settings and range.

## Background Detection

Open Advanced Settings > Detection. These options are for opaque files with dark or colored ink.

- **Auto** cleans gray or black margins around light paper, without cropping.
- **Clean Paper** also removes pale grays, which may include light pencil work.
- **Original** uses the previous method.
- **Remove Frame Guides** is off by default. It removes long red and cyan guides and rebuilds the drawing under them. Check crossings and notes afterward.

The camera reference always shows the original video.

## Materials

Advanced Settings > Materials applies to new drawings.

| Option | Result |
|---|---|
| **Palette** (default) | Up to four ink and eight fill materials for the whole animation. Extra colors use the nearest one |
| **Compact** | Two materials at most. The colors are stored in the strokes and fills |
| **Individual** | The previous method |

- **Per-Point Color** keeps the variations of the ink and can hide the color of the material. Turn it off before converting if you want to recolor ink by material.
- **Material Prefix** is Ref_ by default.
- **Reuse Existing Materials** is off by default. If you turn it on, several drawings can share a material, and changing it affects all of them.

## Layer Mode

Advanced Settings > Layer Mode:

- **Simple** puts the ink in Lines, above a locked Fills layer. A drawing with only fills stays unlocked.
- **Single Layer** puts everything in Drawing.
- **By Color** makes one layer per ink color, plus layers for details and paint.

## Flat Colors

For dark outlines over solid colors, not gradients or photographs. Choose Auto or Ink and select Flat Colors in Color Detection, with High Detail and Palette materials.

- Max Flat Colors is 40 by default.
- Parts that share a color also share the material.
- Broad black shapes become fills.
- Small details, similar shades and translucent lines may merge.

## Split Lines and Color

This separation algorithm is new in 0.5.20. It is much more robust than Flat Colors Plus, above all in drawings with dark areas, but it is not perfect.

**Lines & Fills** uses it by default when you drop one video. It separates the dark lines from the color of each frame and then traces each part on its own. Outlines next to dark hair or clothes stay in Lines, and dark grays keep their color.

Known limits:

- It only recognizes black or very dark lines. Gray pencil sketches do not separate well with either method.
- Lines can come out slightly thinner than in the original.
- Small marks of line can remain in the color, and the edge of a solid black shape is also drawn as a line.
- The saved .blend file can be larger.

If a clip does not convert well, try Color Detection > Flat Colors Plus. Clips without dark lines use it automatically.

## Flat Colors Plus

Choose Color Detection > Flat Colors Plus for painted animation with dark ink. It reconstructs paint under hatching and measures the width across each stroke. Select Flat Colors for the 0.5.4 result. Automatic remains the default.

## Credits

- **Wolfwalkers** (2020): pencil test from the film by Cartoon Saloon, directed by Tomm Moore and Ross Stewart.
- **Princess Mononoke fan art**: animation by **@tuatsss**, based on the film by Studio Ghibli.
- **Pirate and parrot**: animation by **Sergi Miranda**.

The footage belongs to its respective owners. It is shown only to demonstrate the conversion, is not included in the add-on and is not covered by its GPL license.
