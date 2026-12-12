<p align="center">
  <img src="docs/images/hero.svg" alt="Tree Wind Paint — wind vertex colours for Blender" width="100%">
</p>

<p align="center">
  A Blender add-on for painting wind vertex colours on trees.<br>
  Auto-paint your tree, draw gradients inside 3D bounds, or paint through shared UVs.
</p>

<p align="center">
  <a href="https://github.com/zloy-pingvin/tree_wind_paint/releases"><strong>Download</strong></a>
  &nbsp; · &nbsp;
  <a href="#quick-start">Quick start</a>
  &nbsp; · &nbsp;
  <a href="#gradients-with-bounds">3D gradients</a>
  &nbsp; · &nbsp;
  <a href="#painting-through-uvs">UV painting</a>
  &nbsp; · &nbsp;
  <a href="#wind-preview">Wind preview</a>
  &nbsp; &middot; &nbsp;
  <a href="https://github.com/zloy-pingvin/tree_wind_paint/issues">Report a bug</a>
</p>

<p align="center">Blender 4.5+ · English & Russian UI</p>

## What it does

Tree Wind Paint finds the trunk and branches, works out which branch each leaf belongs to, and paints the colours a wind shader needs. Twigs and leaves inherit their parent’s values at the joints, so the colours stay continuous where they meet.

**Paint within a volume:** draw a gradient along a branch and use its bounds to control exactly which vertices change. **Paint through UVs:** work on one leaf card in the UV Editor and update its copies together. You can also use Blender’s usual Vertex Paint brushes on each channel.

Use [Wind Preview](#wind-preview) to compare two UNIGINE wind models on the same painted tree. You can switch models during playback without repainting. The final motion in your engine depends on its shader.


<p align="center">
  <a href="https://youtu.be/7BApt4axcUg">
    <img src="https://github.com/zloy-pingvin/tree_wind_paint/raw/main/docs/images/hero.svg" alt="Quick overview" width="600">
  </a>
  <br>
  <a href="https://youtu.be/7BApt4axcUg">▶ Quick overview</a>
</p>


## Installation

1. Download the extension ZIP from [Releases](https://github.com/zloy-pingvin/tree_wind_paint/releases).
2. In Blender, open **Edit → Preferences → Get Extensions**.
3. Open the dropdown menu and choose **Install from Disk…**, then select the ZIP.
4. In the 3D Viewport, press **N** and open **Tree Wind**.

You’ll also find a **Tree Wind** panel in the UV Editor sidebar. Cycles is needed only for the AO bake.

## Quick start

1. Select your tree mesh.
2. Check the material roles. Start with **Auto**, or set **Bark** and **Leaves** yourself.
3. Choose the **R G B A** channels to paint. Click a channel to work with it alone, **Shift + click** to add or remove one, **All** to turn on all four. Turn off **A** if you don’t need AO.
4. Press **Auto Paint**.
5. Open **Wind Preview** and press **Play Wind** to try **New UNIGINE Animation**, the default for new previews.

Use **Show Branches** to see how the tree was split into branches. If something looks wrong, check the material roles first. **Bare Branches** keeps dead or leafless wood rigid; **Skip** leaves faces unpainted. The **Tree Structure** settings let you adjust where the trunk splits into limbs.

Grass and leaf cards can be painted without a trunk. Use the **Leaves** role for their material, or **Auto** for grass materials. On meshes with leaf faces and no bark or bare branch faces, **Phase Link Distance** appears under **Phase Seed**. It sets how close two vertices must be for their cards to share a phase (G). The default is 0.005 local Blender units. Zero links exact matches. Links can form chains. **Show Branches** displays the groups. On trees, leaves inherit their branch's phase. Flutter (R) and bend (B) rise from each freestanding card's bottom edge to its tip along local Z. Flat cards use their longest horizontal axis. All **Leaf AO** modes work on grass. Only **Baked AO** requires Cycles on a foliage-only mesh.

Press **Show Wind Colors** to return to the painted result. In **Object Mode**, selecting one channel shows it in greyscale; turning on R, G and B shows the combined colours.

**Reset Settings**, below **Wind Preview**, restores the scene’s Auto Paint and Tree Structure defaults and returns the selected mesh’s crown pivot to its automatic centre. Press **Auto Paint** to repaint with those settings.

## Gradients with bounds

**Draw the gradient and choose the area it paints.** A linear gradient has a start, an end and a radius; a radial gradient can use a 3D sphere or a circle in the current view. This is useful when you want a smooth change along one branch or across a group of leaves.

<img src="docs/images/gradient-bounds.svg" alt="Gradient bounds: finite cylinder for linear painting, a sphere for a 3D radial gradient, and a screen-space circle" width="100%">

<sub>Tool diagrams showing the painting bounds.</sub>

| Mode | What gets painted | How you control it |
| :--- | :--- | :--- |
| **Linear · Cylinder** | Vertices inside the cylinder between the two endpoints. Values change along its length; vertices outside its radius or past either end stay unchanged. | Drag from start to end. Turn the mouse wheel while dragging to change the radius. |
| **Radial · Sphere** | Vertices inside a sphere in 3D. Values change with distance from its centre. | Choose **Sphere**, then drag from the centre to set the radius. |
| **Radial · Circle** | Vertices inside the circle as seen from the current view, across depth. | Choose **Circle**, then drag out its radius on screen. |

To use them, choose **R**, **G**, **B** or **A** in **Manual Paint by Channel**, set the two brush values, and press **Linear** or **Radial**. Drag in the viewport. The guides show the bounds while you work.

Use **Replace**, **Add** or **Multiply** to mix the gradient with existing paint. Face and vertex selection masks narrow the affected area further; hidden elements are left alone. **X** swaps the values, **Ctrl + X** fills, and **Esc / right-click** cancels the gradient.

**Apply** writes the greyscale edits back into the original channel. **Cancel** discards them. You can use normal Vertex Paint brushes, **Levels** (with **Invert** to flip a gradient) and **Randomize Parts** on the same channel too.

## Painting through UVs

**Paint one card and update its copies together.** When leaf cards share UV coordinates, a gradient drawn over their UV island can reach all the matching copies at once.

<img src="docs/images/uv-painting.svg" alt="Draw a gradient over one UV island to paint matching leaf cards; cards using another material remain unchanged" width="100%">

<sub>The same principle also lets you copy a hand-painted correction through shared UVs.</sub>

### Draw a UV gradient

1. Open **UV Editor → Sidebar → Tree Wind**.
2. Choose the channel, the two values and a **Linear** or **Radial** gradient.
3. Choose **Card Under Cursor** to work on the UV island where the drag starts and its overlapping copies, or **All Faces** to work across the faces shown by the tool.
4. Drag across the card. A linear gradient runs along the line; a radial gradient paints inside the circle you draw.

**Card Under Cursor** keeps the operation within the picked material. In Vertex Paint, selection masks also limit the result. **X** swaps the two values and **Ctrl + X** fills.

The UV tools paint **R**, **G**, **B** or **A**. Painting **A** through UVs gives every copy of a card the same AO, so use it for hand-made leaf shading rather than over a baked result.

### Paint with the UV brush

Press **Brush** and drag over a card in the UV Editor. Every corner under the circle takes the brush value, on every copy of that card. **Brush Radius** and **Hardness** set its size and falloff; **[** and **]** resize it while you paint. The channel, the values and the blend mode can be changed while the brush is on. Press **Brush** again, **Esc** or right-click to finish. Each stroke is one undo step.


https://github.com/user-attachments/assets/e6158812-1806-483b-bcd1-dc8bb8180cf0

### See what you paint

Blender draws all copies of a card on top of each other and never shows their colours. Turn on **Color Preview** to see the faces the UV tools work on drawn once, filled with the channel you are painting as greyscale. Lower its opacity to see the texture through it. It also works in Object Mode and Vertex Paint, where the UV Editor is otherwise empty.

### Copy a painted leaf to its copies

Paint one leaf, then select its faces in **Edit Mode**, or in **Vertex Paint** with face selection masking on. Choose the channels under **Paint by UV** and press **Copy to Same UV**.

Colours are copied to matching UV corners **within the same material**. While a channel is isolated, both UV tools edit that same greyscale copy, so **Apply** and **Cancel** still work on the whole edit.

## Wind preview

**Compare both wind models on the same tree.** Watch how the treetop sways, how the branches bend and how the needles move between gusts. Both sides use the same pine sapling and the same WindColor data.

<p align="center">
  <a href="docs/videos/wind-comparison.mp4">
    <img src="docs/images/wind-comparison.webp" alt="Wind on the same pine sapling with Old UNIGINE Animation on the left and New UNIGINE Animation on the right" width="100%">
  </a>
  <br>
  <a href="docs/videos/wind-comparison.mp4">Full HD comparison · MP4 · 7 seconds · 8.5 MB</a>
</p>

1. Paint the tree, then open **Wind Preview** in the **Tree Wind** sidebar panel.
2. Press **Play Wind** for the active tree. Select another tree and press **Play Wind** to preview both together.
3. Use the dropdown to switch between **New UNIGINE Animation** and **Old UNIGINE Animation** during playback. Each tree keeps separate settings for the two models.
4. **Stop** returns only the active tree to rest. Stopping the last tree also stops the timeline if **Play Wind** started it. A timeline you started manually keeps playing.

### Keeping a wind modifier

By default **Play Wind** creates a temporary Geometry Nodes modifier. It stays out of renders. Stopping the tree or pausing the timeline removes the temporary modifier and keeps the settings on that object.

Use the **pin** beside **Play Wind** to keep the modifier for keyframes and rendering. You can pin a tree before or during playback. When pinned, the modifier stays on the tree after **Stop**, and Blender’s timeline plays the enabled pinned trees together. Existing modifiers saved by older versions are treated as pinned.

Unpin a stopped tree to remove its modifier immediately. During playback, unpinning keeps the preview running until you stop it. Slider values are retained, but animation tracks need their modifier, so keep it pinned for animated shots.

### Saving during playback

Save, Save As and Save Copy store the trees at rest in the viewport. Playback continues in the current session, including after a failed save. Pinned modifiers keep their render settings.

Blender's automatic recovery files can retain the live preview. Recover with Tree Wind Paint enabled or disable the wind modifier in the viewport before saving a clean copy.

### New UNIGINE Animation

This mode follows the UNIGINE **Tree Animation** subgraph as wired in `mesh_tree_animation_base`. **Object Height** controls how stem rotation increases with height. **Play Wind** measures each tree at rest along its local Z axis, including object scale. A manual height stays in effect across restarts. Press **Auto** to measure again and resume automatic updates on play.

**Stem Time Offset** is the material’s scale exponent. **B** controls branch motion and **G** shifts the branch noise sample. **R** controls leaf flutter in a moving 3D noise field. Set **Leaves Tiling** for its spatial frequency and **Wind X/Y** for the direction.

The new model generates its own repeatable noise and packs it into the blend file. Trees sharing the same preview group reuse the generated images.

### Old UNIGINE Animation

| Settings | What they control |
| :--- | :--- |
| **Stem Offset, Radius, Speed, Noise** | Sway of the whole tree, based on height. |
| **Branch Offset, Speed** | Branch movement, weighted by **B**. |
| **Leaves Offset, Speed, Noise** | Leaf flutter, weighted by **R**. **G** offsets the animation phase between branches. |
| **Wind** | The wind vector. |

**Adapt to Height** is on by default. With the default **Reference Height** of **15 m**, a 3 m tree uses 20% of the branch and leaf amplitudes. Trees at or above 15 m use the full amplitudes. Height is measured along the plant’s local Z axis, including object scale. In this mode, branch and leaf motion use world axes, and leaf noise is sampled relative to the tree’s origin. Applying object scale preserves their motion. Turn the option off to use the original mesh-local wind formula at any height.

**Reset Wind Parameters** restores the active model's defaults for the selected tree.

The preview follows UNIGINE's `mesh_base` formula with leaves set to *geometry vertex color based*. The parameter names and slider scaling follow that material, so you can enter its animation settings directly. The stem calculation uses mesh-local coordinates. Object transforms and height adaptation can affect the match with the engine. Other wind shaders may interpret the colours differently.

The tree stays at rest in the viewport when playback stops, in Edit Mode and paint modes, and during the AO bake.

The panel shows after how long the motion repeats at the current speeds. **Loop Frame Range** sets the scene’s frame range to one full repeat, for a looping playback or render.

## Wind channels

<img src="docs/images/channels.svg" alt="Wind channels: red for leaf flutter, green for phase, blue for bending and alpha for AO" width="100%">

| Channel | Meaning | Values |
| :---: | :--- | :--- |
| **R** | Leaf flutter | 0 at the leaf’s stem, increasing towards its tip. Matching UV corners within the same material get matching values. |
| **G** | Phase / time offset | Each major branch at a trunk fork gets its own phase, shared by its smaller branches and leaves. |
| **B** | Branch bend | 0 on the trunk, increasing towards the tips. Child branches continue from their parent’s value at the joint. |
| **A** | Ambient occlusion | The bark uses a Cycles bake and **Ground Gradient**. **Leaf AO** sets the shading on foliage. |

Under **Settings → Leaf AO**, the default **Crown Depth** mode shades leaves by their distance beneath the outer surface of nearby foliage. **Crown Center** gives a smoother gradient from the dark centre to the bright edges of the foliage bounds. You can also use **Baked AO**, **From Red** or **None**. **Leaf AO Black Point** sets the darkest possible leaf alpha (default 0.10). At 0.3 a black leaf becomes 0.3 and a white leaf stays at 1. Select **A** alone and press **Auto Paint** to update shading while keeping your painted wind channels.

**AO Range** defaults to 0.26 of the tree height. **Ground Gradient** defaults to 0.10, fading the extra ground shading over the lowest tenth of the tree.

In **Crown Center** mode, **Crown Pivot Offset** moves the centre along the selected mesh’s local X, Y and Z axes. The orange marker follows the offset immediately. A line connects it to the automatic centre. Set all three values to zero to return there, or press **Auto Paint** to apply the current position.

The trunk stays at **B = 0** in this add-on because trunk sway is handled separately by the shader, usually by height. Engine conventions differ: the CRYENGINE and Lumberyard articles below describe an inverted blue bend channel. Check your shader’s expected values before exporting.

### How engines use vertex colours for wind

These guides explain the shader side of the workflow:

- [CRYENGINE 3 — Detail Bending](https://www.cryengine.com/docs/static/engines/cryengine-3/categories/1114113/pages/1310878)
- [UNIGINE — Vertex Color Vegetation](https://developer.unigine.com/en/docs/latest/videotutorials/how_to/how_to_rendering/vertex_color_vegetation)
- [SpeedTree Modeler — Lumberyard wind](https://docs.unity3d.com/speedtree-modeler/manual/wind-lumberyard.html)

The SpeedTree article covers its Lumberyard workflow; it does not describe every SpeedTree or Unity wind setup.

## Before exporting

1. Apply the channel edits you want to keep.
2. Stop wind on every tree you plan to export. With **Apply Modifiers** enabled, FBX and glTF can freeze the current bend into the mesh even when animation export is on. Turning off **Apply Modifiers** skips other modifiers too.
   For exporters with an evaluation mode, choose **Viewport** after stopping wind. **Render** can still include a pinned wind modifier after **Stop**. To export moving trees to Alembic or USD, pin the modifier, enable it for rendering and export a frame range using **Render** evaluation.
3. Switch to **Object Mode** and press **Show Wind Colors** to restore the wind colour display.
4. Remove any remaining `TWP_*` helper attributes and check that your exporter includes the wind colours.

## Questions or bugs?

[Open an issue](https://github.com/zloy-pingvin/tree_wind_paint/issues) with your Blender version and the steps that led to the problem. A small `.blend` file helps. Suggestions are welcome too.

Made by [zloy_pingvin](https://github.com/zloy-pingvin) · [Telegram](https://t.me/zloytux)

[GNU GPL v3 or later](LICENSE) · Copyright © 2026 zloy_pingvin
