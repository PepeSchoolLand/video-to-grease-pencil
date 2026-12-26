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

Drop two matching videos into the 3D Viewport. Choose Pepe-School-Land Convert to Grease Pencil to preview both passes. For two still images choose Convert Separate Passes.
With one image, choose Convert Separate Passes and select the other file. The second file may be in another folder.
The preview estimates the order from sampled coverage. Check the thumbnails and swap if needed.
Use lines on white with white occluders, and flat colors without outlines on white.
The selected range shares a palette of up to 40 colors by default, learned before tracing.
A single drawing receives Lines above Fills. The line thickness default here is 1.02. Clean White Edges removes the white specks that can appear on fine lines and at their tips, most visible over dark colors. It gives those points the ink color and turns the paper mixed into them into transparency. Colored lines and wide pale lines are kept. It is on by default. Turn it off to keep the original pale color of fine lines.
Audio and camera reference use the line video, or the color video for Fills Only.

### Pencil test

![A pencil test next to its Grease Pencil conversion](images/before-after-lines.gif)

*Pencil test from the film **Wolfwalkers** (Cartoon Saloon, 2020) — see [Credits](#credits).*

Both clips use **Lines & Fills**. Lines Only rejects this pencil test with "Too much ink coverage" because the gray hill covers a large area. Use Lines & Fills when a pencil test has gray or painted areas.

<a id="one-color-per-character"></a>

### Grease Pencil layers or objects by color

![A line video of a blue parrot and a red pirate becomes two separate drawings](images/pirate-by-color.gif)

*Pirate and parrot animation by **Sergi Miranda** — see [Credits](#credits).*

Animators often draw each character in a different color. **Separate by Color** finds those line colors in a single video and gives each one its own layer or its own object, so you can hide, edit, move or recolor one character without touching the others. In this example, the parrot is blue and the pirate is red, and each one became its own object.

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

Use the same ZIP in Blender 4.5 LTS and Blender 5.0–5.3. The extension selects the available Grease Pencil data collection and strip timing properties automatically. In Blender 4.5 the Video Editor uses the active scene. In newer versions the workspace may have a separate editing scene. The extension uses the Python interpreter bundled with the running Blender.

## First frame

With Live Preview enabled, the coordinator traces the first frame directly and publishes it before starting parallel work. The bar shows Tracing first frame with elapsed time, then Batch processing for parallel work. Later frames are delivered in order as soon as possible. Serial jobs use Tracing frames. Disable Live Preview to process in parallel from the start.

## Performance

For videos and image sequences, open Advanced Settings > Performance. Automatic uses up to four tracing processes based on clip length, CPU count and available memory on Windows. Set Processing to Parallel to choose 2–6 workers (0 is automatic). Serial uses a single tracer. More workers require more RAM. Single previews stay serial. Frame Cache reuses up to 12 identical decoded drawings within a job. Holds, layer and palette assignment and delivery remain in timeline order. The coordinator decodes frames separately from the tracing processes.

## Install

Open Edit → Preferences → Add-ons → Install from Disk, select Pepe-School-Land_Video_to_Grease_Pencil_0_5_20_beta.zip and allow Blender to replace the previous version. Keep the ZIP intact.

## Draw Mode and crossings

File import, viewport drop and Sequencer conversion switch the active Grease Pencil object from Draw Mode to Object Mode before importing. Other editing modes are left alone.

High Detail includes crossing reconstruction under Separate Fine Lines. It compares direction, width and color near intersections and requires visible ink between the two sides. With Per-Point Color and Clean Junctions enabled it also adjusts local ink color to limit excessive darkening at overlaps. Fully hidden lines are not reconstructed.

## Import and drop

File > Import offers Import Image, Import Video and Import Image Sequence. In Object Mode, drop one video, one image or several images from a folder onto the 3D Viewport. Choose Pepe-School-Land Convert to Grease Pencil, select a conversion mode, review the settings and confirm. Multiple images are sorted numerically. A single numbered image stays a still. To expand its series, use Import Image Sequence. The Video Sequencer keeps its own import and conversion controls.

## Camera background

Live Preview updates the drawing without a floating thumbnail. The original video is attached to the active camera when conversion finishes if enabled. Use as Camera Background is enabled by default for full video conversions. Disable it before converting to skip the reference. If the scene has no camera, the drawing is still created. Adjust its opacity in Camera Data Properties > Background Images. The camera reference is excluded from final renders. Use a front-facing camera and matching frame rates.

## Separate Fine Lines

Keep High Detail or enable Advanced Settings > Detection > Separate Fine Lines for narrow strokes on light paper. This mode costs extra processing time. Dense or oversized frames use the standard tracer.

## Color Detection

Choose Auto or Ink. Automatic keeps ink and paint. Lines Only excludes detected paint. Fills Only keeps flat color without the ink. Outlines ignores this option.

On new imports, open Color Fills and choose the matching Fill # material in Material Properties. Change its Fill color to recolor all drawings using that material. The material is shared within the converted object. Distinct objects of a similar color may use the same material. Ink Details retains compact dark marks. Background can contain gray washes.

Best for broad, saturated shapes on light paper. Rings support inner cutouts. Adjacent colors without a dividing line, pastel colors, very narrow patches and gradients may require cleanup. Reimport older conversions to use the new materials.

## Digital animation

Auto with Fine Line and Clean Junctions refines narrow strokes on white backgrounds, removes redundant points using shape, pressure and color limits, and recovers uniform saturated fills. Ink retains the previous tracing behavior.

For videos and image sequences, Advanced Settings → Hold Drawings controls exposure. Auto holds exact repeats and also tolerates small compression changes in white-background video. Exact Only protects subtle motion. Image sequences always require matching pixels and alpha for automatic holds. Off writes every sampled drawing. Timing, audio, source indices and strip boundaries stay unchanged. Exact Repeats and Compression Holds are recorded on the drawing.

## Auto method

Auto is the default for new settings, including still images. Existing explicit Ink and Outlines selections and saved presets keep their methods. Select Auto or reset settings to switch.

Auto first tries Ink with your settings. When the ink coverage or complexity limits are exceeded, it retries with progressively higher thresholds up to 0.90. If those attempts fail it traces Outlines. These changes apply to the current frame only. Outline frames use a single ink color without fills. An unrecoverable dense frame is marked blank so later frames can still be processed. An entirely empty conversion or a file decoding failure can still stop the job.

The Video Editor shows Auto Adjustments on the resulting drawing. In Object Properties → Custom Properties, Auto Adjustments lists affected timeline frames and the chosen threshold, Outlines or a blank fallback. Adjusted Samples counts processed samples, including repeated frames.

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

High Detail is the default for new scenes and Reset All Settings. Balanced retains the 1600 px limit. Draft uses a 960 px cap, 8 px minimum and simplified details. High Detail uses a 2560 px cap, 2 px minimum and lighter smoothing. Max Side limits analysis resolution and does not upscale small sources. High Detail can recover noise as well as fine strokes. Test one frame first.

The three Detail buttons reset tracing parameters and preserve method, line thickness, source and timing. Manual edits to tracing settings show Custom. Restore reapplies the last built-in level. Reset All Settings also resets timing and preview preferences.

Advanced Settings groups Detection, Stroke, Color & Fills, Follow Frame and My Presets. Save as Preset stores a named style in psl_grease_pencil_presets.json in the Blender configuration folder. Click its name to load it or X to delete after confirmation. A style includes method and thickness but excludes files, audio, timing and preview options. All methods are available for image, video and sequence import.

## Video Editor

![The Video Editor with the PSL Grease Pencil sidebar open](images/video-editor.png)

1. Select the picture strip of a video, a still image or an image sequence.
2. Open the sidebar with N and choose PSL Grease Pencil. Use Ink for line art or Outlines for shaded footage. Fine Line is enabled by default in Ink mode. Existing saved settings take precedence. Reset Settings restores all conversion defaults.
3. Choose Custom in Range to set From and To relative to the visible strip. From 1 and To 0 cover the whole strip. Draw Every 2 frames draws every other frame. For stills, Animate Stroke by Stroke distributes the drawing over the selected range.
4. Right-click the strip and choose Pepe-School-Land · Convert to Grease Pencil or use the conversion button in the sidebar. Preview Frame creates a separate single-frame drawing.
5. Click Edit Drawing to inspect the result in the 3D View. In Object Mode, choose Back to Video Editor in the 3D View header to return.

Each run adds a Grease Pencil object to the active 3D scene, even if the Video Editor uses a separate sequence scene. The object uses the timeline frame numbers of the selected range. A blank key ends the exposure at the right handle. The Video Editor keeps its strips and sound intact. Open the 3D View to see the drawing. The Video Editor preview still displays the original edit.

The converter reads source media in strip order, including trims. Use top-level strips without retiming keys. Strip transforms, crops, effects and transitions are not baked into the drawing. Only the first video stream is supported. If the two scenes use different frame rates, matching frame numbers may play at different speeds.

## File import

Choose File → Import → Pepe-School-Land Video to Grease Pencil → Image, Video or Image Sequence. In Object Mode, select the source files and adjust the settings in the file browser sidebar. Click the gear icon if the options are hidden. Click Import Image, Import Video or Import Image Sequence to add the drawing to the current scene. For sequences, select multiple files or one numbered image. Preview One Frame creates a separate drawing. Progress and cancellation are available in the status bar.

Use F3 → Show Drawing to frame the latest result. Unless it is fitted to the camera, the drawing lies on the XZ plane at the world origin. Repeated conversions can overlap. Use the Outliner to hide earlier versions.

The add-on keeps the scene camera, world, render resolution and frame rate. File conversions can extend the playback end to fit the animation. Videos are sampled at the current scene rate. For image sequences, set Frames per Image. Direct file selection uses numeric order. A single numbered file detects the matching sequence.

For a video file, Include Audio is optional and off by default. Enable it before converting to link the soundtrack, or choose Add Original Audio afterward. Keep the source file available. Variable frame rate videos may require manual sync.

## Tracing

- For faint strokes, lower Threshold or Minimum Length. Raise Relative Threshold if small specks appear.
- Enable Clean Junctions to refine intersections. Preserve Details and Isolated Dots help retain small marks such as pupils.
- For textured footage, try Outlines and adjust Contrast and Filtering.
- Reduce Max Side for quicker tests. The analysis limit affects the detail of the drawing.

Conversion runs locally. The included worker uses Blender in the background. Save your .blend to keep the editable objects. The source code is included under GPL-3.0-or-later.

## Conversion progress

The status bar shows completed samples, percentage and estimated time remaining for video and sequence conversions. With Step above 1 only sampled frames count. Estimates start after two samples. The Video Editor header shows a compact indicator. Open N → PSL Grease Pencil to see elapsed time and the source name.

The final stage stays below 100% until the editable object is in the scene. Click Show Drawing in the completion notice within 20 seconds, or use F3 → Show Drawing later. Live Preview adds each completed video or sequence drawing to one object in the current scene. Follow Frame advances the playhead. Both default to on. The Video Editor shows a temporary stroke preview while processing. Disable Live Preview for a single import at completion. Wait until conversion ends before editing the drawing or changing modes.

Cancel stops the conversion. With completed live frames, leave Keep converted frames checked for a partial drawing without audio, or uncheck it to discard. Before the first frame or with preview disabled, cancel discards the job. Retry uses the original settings and media range.

High Detail uses luminance profiles to separate tightly packed parallel strokes before color fills are detected. Spacing is estimated when compression obscures the gaps.

## Background Detection
Under Advanced Settings > Detection, Auto neutralizes neutral gray or black margins around light paper without cropping. Clean Paper also removes pale neutral tones, which may include light pencil work. Original uses the previous background handling. Remove Frame Guides is independent and off by default. It targets long red and cyan rectangular guides and estimates crossing artwork from both sides. Check intersections and annotations. These options apply to opaque sources with dark or colored ink. The camera reference always uses the unmodified source.

Video decoding matches both rounded output dimensions to prevent artificial dark borders at reduced resolutions.

## Materials
Advanced Settings > Materials applies to new drawings. Palette defaults to four ink and eight fill slots across the entire animation. It assigns new pigments in order of appearance and maps overflow to nearby existing colors. Solid paint is recolorable by material. Per-Point Color preserves ink variations and can override ink material color. Turn it off before conversion to recolor ink by material. Compact uses at most two materials with colors on points and fill curves. Individual retains the previous allocation. Material Prefix defaults to Ref_. Reuse Existing Materials is off by default. When enabled, matching tagged materials may be shared across drawings, so later edits affect all users. Existing drawings are not consolidated.

## Layer Mode
Advanced Settings > Layer Mode is independent of material allocation. Simple puts open strokes and closed ink details in Lines above locked Fills. A fills-only drawing stays editable. Single Layer combines everything in Drawing. By Color uses ink palette groups plus separate detail and paint layers. Layers appear on first use and are kept throughout the animation. Blank frames end an exposure. Existing objects are unchanged.

## Flat Colors

Choose Auto or Ink and select Flat Colors in Color Detection. Use High Detail and Palette materials. Max Flat Colors defaults to 40. Palette estimation runs locally on each frame and nearby colors reuse slots across frames. The first matching material controls all associated shapes. A shared color can affect several parts of a character. This mode targets dark outlines over solid colors, not gradients or photographs. Broad black shapes become fills. Small details, similar shades and translucent lines may merge. The Automatic setting keeps the previous line art workflow.

## Split Lines and Color

This is the new separation algorithm, added in 0.5.20. It is much more robust than Flat Colors Plus, above all in drawings with dark areas, but it is not perfect.

**Lines & Fills** uses it by default when you drop one video. It first separates the dark lines from the color of each frame, and then traces both like two separate passes. Outlines next to dark hair or clothes stay in Lines, and dark grays keep their own color. Line width, ink color and palette are measured once for the whole range, and repeated drawings are still found.

Known limits:

- It only recognizes black or very dark lines. Gray pencil sketches do not separate well with either method.
- Lines can come out slightly thinner than in the original.
- Small marks of line can remain in the color, and the edge of a solid black shape is also drawn as a line.

If a clip does not convert well, try Color Detection > Flat Colors Plus. Clips without dark lines switch to Flat Colors Plus automatically. The saved .blend file can be larger than with Flat Colors Plus.

## Flat Colors Plus

Choose Color Detection > Flat Colors Plus for painted animation with dark ink. It reconstructs paint under hatching and measures the width across each stroke. Select Flat Colors for the 0.5.4 result. Automatic remains the default.

## Credits

- **Wolfwalkers** (2020): pencil test from the film by Cartoon Saloon, directed by Tomm Moore and Ross Stewart.
- **Princess Mononoke fan art**: animation by **@tuatsss**, based on the film by Studio Ghibli.
- **Pirate and parrot**: animation by **Sergi Miranda**.

The footage belongs to its respective owners. It is shown only to demonstrate the conversion, is not included in the add-on and is not covered by its GPL license.
