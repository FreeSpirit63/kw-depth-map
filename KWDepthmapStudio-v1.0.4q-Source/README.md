# KWDepthmapStudio v1.0.4q

**Creator and owner: Arthur Robert Schmitt.**

A Windows desktop app that estimates relative depth from one photo using the
included [Depth Anything V2 Small](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf)
model (Apache 2.0). It also supports optional depth models. Your images stay on your PC.
The bundled [IS-Net](https://github.com/xuebinqin/DIS) segmentation model
([ONNX artifact hosted by rembg](https://github.com/danielgatis/rembg))
can replace the background with solid black using **Remove background**.

The [third-party credits and notices](THIRD_PARTY_NOTICES.txt) identify the
model authors, runtime libraries, and software used by the installer. Upstream
license texts are in [licenses](licenses/). Setup adds the versions and notices
from the bundled runtime. The app opens this information under
**Help → Third-party credits & licenses…**.

## Install

1. Run `KWDepthmapStudio-v1.0.4q-Setup.exe` on 64-bit Windows. Use **Browse…** on the
   destination screen to install in a folder on any local drive where you
   have write access.
2. The standard setup includes Python, the CPU runtime, and the model. It
   installs and runs offline. On a compatible NVIDIA PC, select **Install
   NVIDIA acceleration** to download the optional CUDA runtime (about 3.5 GB).
   After setup, NVIDIA processing also runs offline.
3. Launch **KWDepthmapStudio** from the Start menu. Use the **Light/Dark**
   selector in the main window or any studio window to change the theme.
   All open app windows update together, and the app remembers your choice.

The app opens on **Home**, where you can launch Depth Maps, Artwork Studio,
Relief / STL, Bas-Relief, Depth & Mask Editing, Model Comparison, Border Studio, or open a saved project.
Each tool has its own illustration. The installer, app window, and shortcuts
use the gold bulldog icon.
The depth-dependent shortcuts reuse your current depth map or guide you through
opening an image and generating one first. **← Home** returns to the launcher
without clearing the open image or edits.

The first launch after installing shows an optional PayPal donation message.
Choose **Close now** to dismiss it and continue using the app. It appears only
once per Windows user. Open it again anytime via **Support → Donate with PayPal…**.

For support, contact Arthur Robert Schmitt at [best@kauwow.de](mailto:best@kauwow.de).
Choose **Email a suggestion…** on Home to open a draft addressed to Robert.
**Help → About, contact & legal…** shows the creator, owner, and software warranty and liability notice.

### Updates

Configure **Updates → Update source…** with the publisher's GitHub repository
URL, a trusted direct HTTPS URL, or an absolute path to `update.json`.
The app checks at startup and every 24 hours while it stays open. Use
**Updates → Check for updates…** to check immediately. With a GitHub repository
source, a newer release opens the release notes or the Google Drive download
in your browser. Download the ZIP, extract it and run Setup.
Newer releases are offered before downloading; the app verifies the installer
size and SHA-256 checksum before asking to launch setup. Clearing the source
turns automatic checks off, even if setup supplied a default.

The main, editing, comparison, and Relief / STL windows can be maximized.
Select **Full screen** or press **F11** for an edge-to-edge view; press
**Esc** to return to the previous window size.

If the Microsoft Visual C++ runtime is missing, setup offers to install its
included copy and Windows may request administrator approval. Windows N
editions also need Microsoft's Media Feature Pack for the image-processing
library.

## Create and refine a map

- Pick a **Preset** at the top: **Quick preview**, **Everyday**, **Fine detail**,
  **Maximum detail**, **Crisp edges**, **Smooth relief**, **Soft gradients**,
  or **High contrast**. If a photo is open, choosing a preset updates the
  preview automatically. Manual changes show **Custom**; use **Update
  preview** to apply them.
- Open an image and choose **Update preview**. Start with **High (1036 px)**;
  try **Ultra** or **Maximum (1540 px)** for fine features, or **Standard**
  for faster previews. **Flip ensemble** and **Flip + multiscale** average
  aligned predictions and may reduce errors in ambiguous regions.
- In **Refinement**, **Photo edge strength** follows boundaries in the original
  photo, and **Edge radius** controls the neighborhood it uses. Use a lower
  strength on patterned surfaces if their texture starts appearing in the map.
  **Smoothing** removes small fluctuations, while **Sharpening** increases local
  contrast at edges. **Tail clip** ignores extreme values at either end when
  setting the range. **Black point**, **White point**, and **Gamma** adjust the
  exported tones. **Invert near/far** makes closer objects darker.
- Change refinement settings and select **Update preview** again. This
  reuses the AI prediction as long as **AI quality** stays the same.
- The dimensions under each preview show the full image size. Use **Fit**
  for the whole image, **100%** for an actual-pixel view, or the mouse wheel
  to zoom in. Drag either preview to pan both together.

## Pick a depth model

In **AI quality**, open the **Depth model** dropdown. It includes:

- **Depth Anything 3 · Small**: an offline single-photo model bundled with
  the installer, using the [Apache 2.0 ONNX export](https://huggingface.co/onnx-community/depth-anything-v3-small)
  of ByteDance Seed’s [Depth Anything 3](https://github.com/ByteDance-Seed/depth-anything-3).
  It runs on the CPU at a native 504-pixel long edge, with full-size exports,
  and can be used in Model Comparison.
- **Depth Anything 3 · Mono Large**: a single-photo alternative for fine depth
  comparisons. The [Apache 2.0 ONNX export](https://huggingface.co/ohaiibuzzle/DA3-ONNX)
  downloads once (about 1.34 GB) and then runs offline on CPU. There is no
  fee, account, or API key. This export has a native input of 504 × 378;
  the app preserves the photo's aspect ratio and exports at its original size.

- **Depth Anything V2 Relative**: Small (included), Base, and Large for general photos.
- **Depth Anything V2 Indoor / Outdoor**: Small, Base, and Large for the matching
  scene type. They predict metric depth internally; this app exports normalized
  maps that can be edited with the same controls as relative predictions.
- [**MiDaS DPT Hybrid**](https://huggingface.co/Intel/dpt-hybrid-midas) (Apache 2.0)
  for an alternative relative-depth prediction, and
  [**ZoeDepth NYU + KITTI**](https://huggingface.co/Intel/zoedepth-nyu-kitti) (MIT)
  as an indoor/outdoor metric alternative. They use their own input resolutions.

If a model is not already available locally, the app asks before downloading
it when you update the preview or run a model comparison. The dialog shows
the approximate size and lets you install or cancel. New downloads go in
`downloaded-models` under its installation folder and work offline afterward.
Uninstall removes that folder. The official Depth Anything V2 Base and Large
relative weights carry a [CC BY-NC 4.0 license](https://github.com/DepthAnything/Depth-Anything-V2#license);
check the relevant weight terms before commercial use, including for
metric fine-tunes based on those backbones.

## Export

- **Export PNG** saves the selected style: 16-bit grayscale for depth data,
  8-bit grayscale, Turbo or Viridis color, or shaded relief. Every PNG uses
  the original photo dimensions after its EXIF orientation is applied.
- **Export SVG** saves editable vector paths as filled depth bands or contour
  lines. **Contour levels** sets the number of thresholds; **Simplify** reduces
  points, and **Minimum area** filters small shapes. SVG traces the depth map,
  rather than the colors of the source photo.
- **Remove background** is checked by default. Keep it checked to replace
  the background with solid black, even when inverting depth. Clear it to
  keep the full depth map. For transparent input images, removal uses
  the existing alpha channel as the foreground mask.
- Export applies the current settings. Depth values are relative and
  normalized for each image; they do not represent physical distances.
  Exporting at 4K preserves the photo's pixel dimensions, but the model
  estimates depth at the inference resolution set in **AI quality**.

## Edit, compare, and save your work

After generating a preview, choose **Optimize Depth Map…**:

- **Refine selected area:** brush over a feature on the photo and choose **Preview correction**.
  The current map's model runs on a crop with surrounding context. The estimate is aligned to
  the existing map and feathered inside the painted area. Orange highlighting indicates
  where the aligned crop and the current map differ by more than 5% of the full depth range, not measured accuracy.
- **Near / far pins:** click the nearer point first, then the farther one. Set the minimum depth
  gap as a percentage of the map's range and the radius of influence in pixels. Existing depth
  order is left alone if the gap is already sufficient.
- **Shape & surface detail:** brush a region and adjust broad shape contrast separately from
  small surface variation. Both controls are neutral at 100%.

Use the before/after split and shaded relief to inspect the result. **Apply preview** keeps the
correction; **Cancel** discards it. Corrections are saved in `.kwdepth` before the existing
depth and mask strokes are replayed. Reopen the optimizer to make another correction or preview
**Reset all optimization** to remove these corrections without removing brush edits.

**Raised layers…** in Artwork Studio and Border Studio builds height from artwork geometry.
Select a frame, lettering, pattern, or vector fill group, enter its height in millimeters, and
choose **Flat**, **Beveled**, or **Rounded** edges. Heights are measured above the backing;
overlapping layers take the taller height. Equal SVG fills are grouped together. An untraced
raster supplies its silhouette rather than editable internal shapes. Set the finished longest
side and edge width, then **Build relief / STL…** to inspect or export a 16-bit PNG and STL.
Keep the initial size, relief height and zero source blend for the assigned dimensions.
**Check selected layer at size** highlights ridges and gaps that a disk of the specified laser
spot or cutter diameter may not resolve; it does not change the design or simulate a machine.

- Start with **Best quality (auto)** for a final export. It uses Ultra inference
  and **Auto quality check**, which compares the selected model's predictions
  at different views or scales. It checks flipped-image disagreement, rewards
  depth edges supported by the photo, and penalizes inconsistent shapes and
  roughness. When the photo is large enough, it also tests a tiled candidate.
  Poorly exposed or low-contrast photos can get an alternate exposure pass;
  the source photo stays unchanged.
- Read the result under **AI quality** or **Activity**. Flip disagreement
  measures consistency relative to the map's depth range, not accuracy or
  distance. Check areas with moderate or high disagreement manually or use
  **Compare…** with another model.
- **Auto-correct depth** is also available separately under **Refinement**.
  It reduces isolated speckles and roughness on flat areas while protecting
  strong boundaries. Toggle it and update the preview to compare before
  exporting a 16-bit PNG. For fine relief features, check the STL using
  **Fine detail** mesh quality.

- Generate a preview and open **Edit depth & mask…**. Paint on the right
  preview to raise, lower, smooth, flatten, keep, or remove parts of the map.
  Set the brush radius in source pixels, zoom in as needed, and use **Undo**
  or **Redo**. **Apply edits** updates the depth map and exports without closing
  the editor. Keep painting or choose **Back to Depth Maps** for more refinement.
  **Feather** controls how gradually depth strokes fade into the surrounding map;
  try 65–100% for blending. **Blend across seam** smooths a broader neighborhood,
  and **Restore original depth** gently paints back the depth from before brushing.
  Foreground mask brushes keep a crisp cutout edge.
- Open **Compare…** to run another model on the same photo. Zoom and pan the
  results together. **Show disagreements** identifies areas where the
  predictions differ after tonal alignment. The comparison excludes manual
  strokes and does not measure model confidence.
- For large photos, choose **Tiled high detail** in **AI quality → Passes**.
  This uses overlapping crops to add local detail to a global prediction.
  It takes longer and is available for Depth Anything V2 models.
- **File → Save project…** creates a portable `.kwdepth` file with the photo,
  cached depth, brush edits, settings, and relief preferences. Open it later
  without needing the original photo. Model weights are not stored in projects.

## Create image or vector artwork

Open **File → Artwork studio…**, or open it from **Image & vector**. Choose a
creator, style, and output size, then select **Create artwork**. Save the
image as a PNG or save the vector paths as an editable SVG.

**Save artwork pair…** asks for one filename and writes a PNG, the available
artwork SVG, and an editable `.kwframe` project beside each other. Choose a
new name to preserve any existing files. **Save all PNG + SVG…** uses a common
name for a numbered batch and includes editable projects. Closing Artwork
Studio, sending a design to Depth Maps or starting a replacement batch prompts
you to save pending designs and changes. Cancel keeps the current gallery open.
Automatically saved originals remain available in the batch folder.

In **Free · Local artwork**, choose **Guilloché rosette**, **Harmonic rings**,
or **Wave medallion** to create a smooth geometric design. Enter a **Pattern
seed** to repeat the same variation. The PNG is rendered from the native
SVG curves. Use **Vector sections…** to recolor or isolate paths and **Save
artwork pair…** to name the PNG, SVG, and editable project together.
The curve generator uses more Bézier segments where the curve bends sharply
and fewer where a longer segment fits, keeping the editable SVG compact.

**Open original AI images** opens the separate `Original AI Images` folder.
Each cloud image is saved in the format delivered by the provider before
resizing, cleanup, or tracing. A PNG is also saved to `Created Images` before
SVG conversion, so a tracing error doesn't lose the image. The two locations
use matching batch and file names.

OpenAI and Gemini each have a model picker. For OpenAI, choose Flare for
iteration or Sunburst for demanding layouts; lower quality reduces cost. For
Gemini, Nano Banana 2.1 at **1K** is a good starting point; Flash Lite favors
speed, while Pro targets complex detail. The app shows estimated image-output
costs before sending requests. Input and reasoning charges can be additional;
see [OpenAI pricing](https://developers.openai.com/api/docs/pricing) and
[Google pricing](https://ai.google.dev/gemini-api/docs/pricing) for current
rates. Gemini's native generation resolution is independent of the final
export size. Available models depend on the API account. **SVG detail** controls
the VTracer conversion: **Clean** simplifies small marks, **High** preserves
more detail, and **Fine** retains the most detail at the cost of larger files
and more processing. The SVG preview is rendered from the actual paths.
Tracing a photograph is still an approximation.

The spending strip shows estimated USD for the current batch, this month, and
all tracked API requests. **Costs → Image spending history…** lists individual
requests, models, and the basis of each estimate. Amounts use provider-reported
tokens when available, or a marked image-output estimate when usage is missing.
The log starts with this release, stays on this PC, and excludes unconfirmed
charges from totals. Consult the provider's billing page for the actual invoice.

- **Free · Local artwork** creates rosettes, mosaics, layered landscapes,
  engraving patterns, sunbursts, and Art Deco fans offline. Use an optional
  seed to reproduce a design.
  **Floral mandala**, **Geometric mandala**, and **Engraving mandala** use
  native vector shapes and automatically save both PNG and editable SVG
  in the Created Images batch folder.
  Click **Add your design…** to load a photo, PNG logo, SVG or SVGZ, or use
  **Use current photo** to bring in the open Depth Maps image. Pick a built-in
  pattern or **Blank canvas**. **Place design** puts the import in the center,
  four corners, a ring, or a 3 × 3 tile. **Size (%)** controls the stamp size,
  **Rotate (°)** sets its angle, and **Ring copies** sets 2–16 repetitions.
  Click **Create artwork** to review the composite PNG on the left and traced
  SVG on the right. Imported art is composited as pixels in the PNG and traced
  locally for SVG; original SVG path structure is not carried through.
  Open **Adjust design…** to preview and drag the import into position, or
  enter horizontal and vertical offsets as percentages of the canvas. Set
  its overall size, width and height independently, rotate, or flip it.
  **Arch** is signed: positive bends upward and negative bends downward.
  Moving or reshaping a repeat applies to every copy. Keep the stamp inside
  the preview if you do not want it clipped at the canvas edge.
  Select a composed result and click **Adjust placed design…** to edit it
  again against its original pattern. Applying this saves a new PNG/SVG pair.
  Save an editable `.kwframe` project to reopen the design placement later.
  Do layout edits before editing individual vector paths in **Vector sections…**.
  For a mandala built from one imported design, choose **Mandala from image…**.
  Pick **Floral rosette**, **Geometric rings**, or **Spiral petals**, then set
  1–4 rings and 2–16 copies per ring. Choose original color, grayscale, or
  black and white. Use **Blank canvas** for only the imported motif or select
  a built-in pattern for a decorative backing.
- **Free · Trace an image** turns the current photo or an imported image into
  black-and-white, limited-palette, or detailed-color artwork. The full image
  fits inside the selected dimensions without cropping. Trace mode starts with
  background removal off; PNG transparency is carried through as a mask.
  SVG tracing can still simplify very small marks; choose **Fine** to keep more.
- For text-to-image, choose **OpenAI** or **Google Gemini** in
  **Creator**. Enter only the selected provider's API key. **Save key** encrypts
  it for your Windows account; **Forget key** deletes the saved copy from the app.
  You can also set `OPENAI_API_KEY` or `GEMINI_API_KEY`
  before starting the app. API access, quota, and billing depend on the provider.
  Only the selected provider receives the prompt. Photos are not uploaded, and
  SVG tracing runs locally from the generated image.

For batch work, pick **Choose several…** in the **Style** dropdown. In any cloud
creator, enter a main prompt and optionally list poses or variations, one per line.
Use **Poses & themes** to choose an action or a themed variation such as
Vikings, Greek mythology, or Dragons. Click **Add pose** for each variation
you want. The text stays editable. Styles
and poses are separate: combine a style with action presets such as an agility
hurdle jump, scent tracking, search and find, a full-speed sprint, wall climbing,
or a Frisbee throw or catch.
Styles include wildlife photography, pet portraits, fashion editorials, and character
sheets; combining those with pose presets works with both cloud creators.
**Copies per combination** repeats each selected style and pose. For example,
two styles × two poses × two copies makes eight images. Each generation is
independent, so details can vary across a batch. Review the request count
before confirming; API charges may apply. Each submitted cloud batch is archived
as matching JSON and UTF-8 plain text files under `Documents\KW-DepthmapStudio\Prompts`, including
prompt, styles, variations, size, and provider. API keys are never stored there.
Click **Open prompts folder** in a cloud creator to find the files.

In **Free · Trace images**, select several photos in the import dialog to run
the same styles on each photo. Batches support up to 12 results. Use **Previous**
and **Next** to review them or **Save all PNG + SVG…** to export every completed
result into a new folder. **Stop batch** keeps finished results and stops after
the current image.

**Remove background → black** is on by default for local artwork and cloud
generation. Artwork Studio uses existing
transparency or detects the subject locally and makes the background solid black.
Clear the checkbox to retain the original background. Each completed PNG is
saved automatically in a new batch folder under
`Documents\KW-DepthmapStudio\Created Images`, separate from `Prompts`.
Each successful vector is saved beside its PNG in the batch folder. Click
**Open artwork folder (PNG + SVG)** to find both, or **Save artwork SVG…** to
choose a different location. The **laser cut SVG** is a separate outline-only
file for cutting, not the editable artwork SVG.

Select a traced or generated vector in the gallery and open **Vector sections…**.
The editor groups paths by fill color without changing their drawing order.
Rename, recolor or hide a group. Select a path number and turn on **Highlight
path** to see it in pink. Use **Split path into new section** to edit that path
independently. **Apply sections** saves a new PNG/SVG pair; the original pair
stays in the batch. To reopen those edits inside Artwork Studio, save an
editable `.kwframe` project. The artwork SVG can also be reused in another
vector editor.

Choose a **Border shape** (rectangle, rounded rectangle, oval, circle,
hexagon, diamond, or shield) and a **Style** (solid, double line, dashed
stitch, beaded, rope, Celtic braid, Greek key, Art Deco, or floral). Set the
width in pixels and choose a color. **Shape cutout** crops the artwork and
border to the same outline, leaving the area outside transparent. **Integrated**
overlays it without cropping; **Outside frame** adds space around the original.
Both PNG and artwork SVG include the decorative border.
**Outside frame** is the default: imported and generated images keep their
aspect ratio within the requested size, and the frame expands the canvas.
Integrated overlays and cropped shapes must be selected explicitly.

After creation, select a gallery result and choose **Edit border…**. Drag the
preview to move the frame, drag the blue corner to resize, or set precise
size, horizontal/vertical offset, thickness, style, color and shape. Outside
placement reserves enough space for the full image even when you move the
frame off center. **Center border** removes the offset; **Reset edits** restores
the settings from when you opened the editor. Choose **None** to remove it.
**Apply border** updates only the selected gallery result; use **Save PNG…**,
**Save editable SVG…**, or **Save all…** to write the changes. Original
autosaves are not replaced. **Borders → Save editable border project…** saves
the unframed artwork and settings in a `.kwframe` file so you can reopen it
from **Borders → Open border project…** and continue editing after a restart.
Older flat PNGs do not contain the original border layer.

After generating a bordered result, choose **Save laser cut SVG…**. Export
only the outside contour, or add the inside opening for a standalone frame.
Set the finished width in millimeters; height follows the shape. The cut
file contains closed, unfilled red paths only. In your laser software, assign
those paths to a cut operation, check the imported size, and configure
material and kerf settings there.

Use **Send to Depthmap Studio** on a selected result to load it directly
into the depth workspace and start a preview with your current settings.
Transparent cutout edges are carried over as the foreground mask.

## Create a standalone border

Open **Border Studio** from Home or the File menu. Choose from 12 shapes,
21 decorative patterns, 13 finishes, and 24 color presets or a custom color.
Set the border thickness and pick a size preset (including A4 and 4K), or
enter custom dimensions up to 8192 px per side and 24 megapixels total.
The preview updates as you adjust the settings. Export a transparent PNG or a
high-quality JPG with a solid background color you choose. Export DPI sets the
print metadata; pixel dimensions determine the actual resolution.

Border colors, background and motif colors, lettering, and the JPG background
have a native Windows color picker: click the color swatch, choose a preset,
or enter an exact hex value such as `#4080BF`. Artwork Studio borders have
the same control.

Use **Frame design** to start with combinations such as a Laurel portrait,
Riveted steel, or Art Deco plaque. **Inset** moves the design inward without
changing the canvas size. **Save flat SVG…** exports a standalone frame as
editable vector geometry. Use PNG or JPG to keep shading and imported artwork.

In **Border** mode, use **Background behind artwork** to add a solid color or
a repeating pattern under an imported image or SVG. Choose base and motif
colors separately and adjust **Motif density**. **Image size (%)** reduces
the imported image without cropping it. The fill is limited to the frame band
set by **Thickness (px)**; it does not fill the center.
Use **Text on design** in **Border**, **Pattern in layout**, or **Seamless tile**.
Choose **Place text…**, click a spot on the preview, and drag the **+** handle
to fine-tune the position. Free placement can put text outside a frame or layout.
In a seamless tile, lettering that crosses an edge wraps onto the opposite edge.
In **Border**, choose **On frame · top**,
**bottom**, **left**, or **right** to snap the label to the frame. Drag the handle
to slide the label along the outline. Turn on **Follow outline** to curve the
lettering around the selected shape. **Twist** rotates the lettering (each
character in curved mode); **Stretch** adjusts width, and **Letter spacing**
adds space between characters. Use a thicker frame for larger lettering.
PNG/JPG render the result; flat SVG retains editable text on standalone frames,
with transformed lettering exported as individually positioned text characters.
Type a name in the **Font** picker to find an installed TrueType or OpenType
font and choose its style. Fonts installed for your Windows account are included.
Border Studio scans again when it opens and whenever you open the **Font**
dropdown, so newly installed fonts appear without restarting the app.
SVG references the font by name; install the same font on another PC to retain
its appearance, or use PNG/JPG to preserve the rendered lettering.
In **Border** mode, increase **Frame fade (%)** to soften the frame pattern
just around the letters. Use 0% for no fade. The artwork and background fill
are unaffected. Flat SVG includes the fade as a mask and keeps the lettering
editable; changing the text in another editor does not move that saved mask.

Use **Light canvas**, **Dark canvas**, or **Checkerboard** for preview contrast.
These options do not change the export. Import accepts SVG and compressed SVGZ,
including older SVG declarations, common print units, and UTF-16 files.
Embed referenced images before importing; external resources are not loaded.

Use **+**, **−**, or the mouse wheel to zoom. Drag the preview to pan, and
choose **Fit** to reset. **Import image / SVG…** places your own artwork
inside the border. SVGs are rendered locally for the PNG/JPG export.
**Randomize** generates a new combination of border settings.

Choose **Create → Seamless tile** to repeat built-in shapes or your imported
design. Set the pattern, repeat density, motif scale, and seed, or choose
**Randomize**. **Preview 3 × 3 repeats** shows the joins. Export saves one
tile, which wraps across both edges and can be repeated in either direction.
Choose from 20 patterns including bold florals, Greek key, Greek laurel, lotus
petals, Celtic knots, and Moroccan stars. Lower the repeat density for larger motifs.

For a custom silhouette or template, choose **Create → Pattern in layout**
and select **Upload layout SVG…**. The layout defines where the pattern
appears. Use **Import image / SVG…** separately to choose the repeating
motif, or use the built-in motifs. The layout is centered without stretching.
**SVG fill / transparency** preserves transparent holes, **Enclosed outlines**
fills closed outline drawings, and **Dark areas** or **Light areas** masks
by tone. Toggle **Invert layout** to use the opposite area. Save the composed
design as a transparent PNG or a JPG with your selected background.
The cyan **Show layout guide** shows the boundary used to clip the repeats
on the preview. The pattern and guide use the same mask. Toggling the guide
does not change the exported pattern, and the guide itself is not exported.
Use **Enclosed outlines** to fill closed black outlines on transparent or white backgrounds.
**Auto detect** fills many thin, enclosed outlines automatically. It can bridge
small gaps from rasterization; wider gaps need to be closed in the SVG.
Repeats are fitted to the selected region instead of the entire canvas.

## Convert a depth map to a 3D relief or STL

Choose **Bas-Relief** on Home or select a **Surface preset** in **Relief / STL…**:

- **Portrait** uses the photo's depth map for large shapes and reduces small
  ripples in the surface. **Photo texture** starts at zero so the app does not
  add the photo's brightness as height. You can add a limited amount of small
  texture separately. **Flatten background** uses the existing foreground mask
  or detects the subject locally if needed.
- **Illustration** keeps stronger depth contours and starts with less smoothing
  and a small amount of fine image texture.
- **Coin / Logo** raises marks as a single layer at the relief height you set.
  Auto uses transparency or chooses bright or dark marks against the canvas
  border. Override this with **Dark marks** or **Light marks** and adjust
  **Contrast** if any lettering is missing. For beveled or rounded relief,
  **Edge width** is measured at the finished size. For separate heights on multiple
  layers, use **Raised layers…** in Artwork Studio or Border Studio.
- **Depth map** keeps the standard source blend and inversion workflow.

Use **Build & view 3D**, then toggle **Show original in 3D** to compare the depth
map and the new surface at the same dimensions and viewing angle. Export a 16-bit
PNG or STL without changing the original depth map. The surface preset and controls
are saved with the relief settings in `.kwdepth`. The presets run locally; photo
texture is optional and cannot reliably tell the difference between surface texture
and lighting in every image.

1. Generate a depth preview and open **Relief / STL…**.
2. Move the slider to mix source-image brightness into the current depth map.
   Select **Invert adjusted depth** if needed. Click **Preview adjustment**
   to see the result in **Adjusted depth map** without saving a PNG or STL.
3. Choose a material preset as a starting point. The list includes stone and
   ceramic, metals such as copper and bronze, woods such as oak and walnut,
   glass, acrylic, and 3D printing materials such as PLA, PETG, and resin.
   Adjust the relief height and backing thickness in millimeters.
   The longest side can be up to 100 mm, and the other side follows the aspect
   ratio. **Fast / Light** uses fewer triangles than **Standard** or **Fine
   detail**.
4. Select **Cut backing to subject outline** to replace the rectangular plate
   with a backing that follows the subject shape. Both styles have a closed base.
5. Select **Build & view 3D**. Choose **Rotate** or **Move** to control what
   dragging does. Use the on-view **X**, **Y**, **Rotate**, and **Zoom** handles
   for direct control. **Precise** speed is the default; use the Speed menu
   to switch to **Normal** or **Fast**. Right-drag or use the arrow buttons to
   move the relief, and scroll to zoom. The viewer returns to full detail when
   you stop moving.
   **Save STL…**
   writes a binary STL and opens its simplified view. Geometry is in millimeters;
   STL does not store units, colors, or material metadata. The presets set
   starting dimensions and the viewer appearance.
   **Boost height in preview** makes shallow details easier to see without
   changing the dimensions or STL. Switch from **Relief shading** to
   **Height colors** or **Wireframe** to inspect the height or mesh detail.
   Relief shading blends lighting across the surface; Wireframe overlays thin
   lines on the same smooth shading.
   Open **Inspection** for a movable cross-section, thickness range, connected
   components, and a map that flags areas below your chosen thickness.
6. **Output folder…** starts in the latest depth export folder for this photo,
   or the source folder if no depth map was saved. You can change it there or
   browse to another location in either Save dialog.
7. **Convert & save PNG + STL** saves a matched 16-bit PNG and binary STL in the
   selected folder and opens the 3D viewer. The app numbers duplicate names
   rather than replacing earlier exports. You can still save either format
   separately using its **Save…** button.

## Run from source

From PowerShell with 64-bit Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
New-Item -ItemType Directory -Force model | Out-Null
curl.exe --fail --location https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx --output model/isnet-general-use.onnx
```

These commands install the NVIDIA CUDA build of PyTorch. On a CPU-only
computer, replace `cu128` in the URL with `cpu` for a smaller install.
Double-click `Launch KW-DepthmapStudio.bat`. This source version downloads
and caches the model if it is not already present.

## Build the installer

With 64-bit Python 3.12 and Inno Setup installed:

```powershell
.\installer\Build-Setup.ps1 -Compiler 'C:\Path\To\ISCC.exe' -BuildDirectory 'E:\DepthMapStudioBuild'
```

The script copies a private Python runtime, stages the CPU dependencies and
models, and builds the versioned setup executable plus `update.json` for
local and direct HTTPS update sources.

### Publish through GitHub Releases

1. Make `https://github.com/FreeSpirit63/kw-depth-map` publicly accessible.
2. Build setup. It includes this repository as the default update source.
   Pass `-GitHubRepo` to `Build-Setup.ps1` only if you want a different repository.
3. Put the versioned installer in a ZIP and upload it to Google Drive. Give
   intended users permission to view and download it, then copy its sharing URL.
4. Create a full GitHub release with a tag matching the installer version, such as
   `v1.0.4l`. Mark it as latest and put your message and this Markdown link in
   the release notes:

   `[Download ZIP](https://drive.google.com/file/d/FILE_ID/view)`

   Replace the example URL with the ZIP's sharing URL.
5. Users on v1.0.4k or earlier can download this ZIP manually and run the extracted
   setup once. A saved update source takes precedence over the installer default.
   To enable GitHub notifications, set **Updates → Update source…** to the
   publisher's repository URL. Later GitHub releases use the tag and release notes.

### Publish to a website

For shared updates, publish the versioned installer and `update.json` in the
same trusted HTTPS folder, without redirects. Publish the installer first,
then replace `update.json`. The app does not discover hosted releases by itself.
