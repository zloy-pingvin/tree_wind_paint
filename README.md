<p align="center">
  <img src="docs/images/hero.svg" alt="Tree Wind Paint — wind vertex colours for Blender" width="100%">
</p>

<p align="center">
  <a href="https://github.com/zloy-pingvin/tree_wind_paint/releases"><strong>Download</strong></a>
  &nbsp; · &nbsp;
  <a href="https://youtu.be/7BApt4axcUg">Video overview</a>
  &nbsp; · &nbsp;
  <a href="#quick-start">Quick start</a>
  &nbsp; · &nbsp;
  <a href="#gradients-with-bounds">3D gradients</a>
  &nbsp; · &nbsp;
  <a href="#painting-through-uvs">UV painting</a>
  &nbsp; · &nbsp;
  <a href="#wind-preview">Wind preview</a>
  &nbsp; · &nbsp;
  <a href="https://github.com/zloy-pingvin/tree_wind_paint/issues">Report a bug</a>
</p>

<p align="center">Blender 4.5+ · English & Russian UI</p>

Tree Wind Paint detects the trunk, branches and leaf cards in a mesh. It writes leaf flutter, branch phase, bend and ambient occlusion to the four channels of a vertex colour attribute.

## Installation

1. Download the extension ZIP from [Releases](https://github.com/zloy-pingvin/tree_wind_paint/releases).
2. In Blender, open **Edit → Preferences → Get Extensions**.
3. Choose **Install from Disk…** from the dropdown menu and select the ZIP.
4. Press **N** in the 3D Viewport or UV Editor and open **Tree Wind**.

## Quick start

1. Select the mesh and check **Attribute**. **Auto Paint** writes to the active colour attribute. If the mesh has none, it creates `WindColor`.
2. Check the material roles. If **Auto** misclassifies a material, choose **Bark** for wood, **Leaves** for foliage or **Bare Branches** for rigid wood. **Skip** leaves those faces untouched.
3. Select the [channels](#wind-channels) to paint. Click to select one, **Shift + click** to toggle individual channels or **All** to select RGBA. Leave **A** off to skip AO.
4. Press **Auto Paint**, then **Show Branches** to check the branch groups. Adjust **Tree Structure** and repaint if needed.
5. Press **Show Wind Colors** to return to the painted mesh. Open [Wind Preview](#wind-preview) and press **Play Wind**.

In **Object Mode**, a single channel appears in greyscale.

**Reset Settings** restores the scene’s Auto Paint settings, switches back to **Tree** and resets the active object’s crown pivot.

### Reeds

Choose **Tree Structure → Reeds** once per scene. Run **Auto Paint** on each mesh.

Keep stems, leaves and seed heads on separate mesh islands. Use **Auto** for a shared material or **Bark** for stems.

- **R** increases from base to tip on each leaf and plume card. Stems, solid seed heads and leaves that dip below the object origin stay at zero.
- **G** sets one wind phase per stem, including its leaves and seed head. Check the groups with **Show Stems**.
- **B** increases from the object origin through the stem and solid seed head. Leaves and plume cards inherit **B** where they attach.

**Ground Gradient** reduces flutter and darkens AO near the ground. Set it to **0** to disable the fade.

### Linked leaf cards

On trees, a child card inherits RGB at the joint. **Flutter Curve** controls how R rises from that value to 1 at the tip.

If the base of one card falls short of another card’s edge, increase **Card Link Distance** and rerun **Auto Paint**.

### Grass and standalone leaf cards

Assign **Leaves** to the cards. With no **Bark** or **Bare Branches** faces, **R** and **B** increase from base to tip along local Z. Flat cards use their longest horizontal axis.

On foliage-only meshes, **Phase Link Distance** groups cards with nearby vertices so they share a wind phase (G). Set it to **0** for exact matches. Use **Show Branches** to check the groups.

## Gradients with bounds

In **Manual Paint by Channel**, select a channel and set the two brush values. Choose **Linear** or **Radial**, then drag in the viewport.

<img src="docs/images/gradient-bounds.svg" alt="Linear cylinder, radial sphere and screen-space circle" width="100%">

| Mode | Affected vertices | Controls |
| :--- | :--- | :--- |
| **Linear** | Inside the cylinder between the endpoints | Drag along the gradient. Scroll while dragging to adjust the radius. |
| **Radial · Sphere** | Inside a 3D sphere centred on the surface | Drag from the centre to set the radius. |
| **Radial · Circle** | Inside the screen-space circle at any depth | Drag from the centre in the current view. |

Choose **Replace**, **Add** or **Multiply** to blend with existing values. Face and vertex masks restrict painting to the selection. Hidden elements stay unchanged.

- **Alt + left-click** to set the brush value from the active channel.
- **X** swaps the two values. **Ctrl + X** fills. **Esc** or right-click cancels the current gradient.
- **Levels** adjusts or inverts values. **Randomize Parts** assigns each loose part a random value between the two brush values.
- **Apply** writes the greyscale copy back to the channel. **Cancel** discards all edits to that copy, including changes made with Vertex Paint brushes or UV tools.

## Painting through UVs

In **UV Editor → Sidebar → Tree Wind**, select a channel and choose **Linear**, **Radial** or **Brush**. If you’re already editing a channel in **Manual Paint by Channel**, the UV tools use its greyscale copy.

<img src="docs/images/uv-painting.svg" alt="A gradient on one UV island reaches matching leaf cards of the same material" width="100%">

- **Card Under Cursor** limits the stroke or gradient to the starting UV island and its copies within the same material. **All Faces** includes all faces shown in the UV Editor.
- **Color Preview** shows the channel in greyscale. Lower the opacity to see the texture underneath.
- **Alt + left-click** to sample a value. For identical UVs, the brush picks up the average shown in the preview.
- **Brush** paints matching UV corners in one stroke. Use **[** and **]** to resize it and **Hardness** to adjust falloff. Each stroke is one undo step. Press **Esc** or right-click to finish.

Painting **A** on overlapping cards gives them the same shading and can overwrite differences from a baked AO pass.

<p align="center">
  <a href="docs/videos/uv-brush.mp4">
    <img src="docs/images/uv-brush.webp" alt="Painting shared leaf cards in the UV Editor on the left updates the tree in the 3D Viewport on the right" width="100%">
  </a>
  <br>
  <a href="docs/videos/uv-brush.mp4">UV Brush · 12 s · Full HD</a>
</p>

### Copy to Same UV

Select the painted faces in **Edit Mode** or use face selection masking in **Vertex Paint**. In the 3D Viewport, choose the channels under **Paint by UV** and press **Copy to Same UV**. Only matching UV corners in the same material receive the values.

## Wind preview

<p align="center">
  <a href="docs/videos/wind-comparison.mp4">
    <img src="docs/images/wind-comparison.webp" alt="Old UNIGINE Animation on the left and New UNIGINE Animation on the right, using the same pine and vertex colours" width="100%">
  </a>
  <br>
  <a href="docs/videos/wind-comparison.mp4">Old and New UNIGINE Animation · 7 s · Full HD</a>
</p>

Switch models during playback without repainting. Each tree keeps separate settings for the two models.

| Model | Height settings |
| :--- | :--- |
| **New UNIGINE Animation** | **Play Wind** measures **Object Height**. A manual value stays in effect until you press **Auto**. |
| **Old UNIGINE Animation** | **Adapt to Height** reduces branch and leaf motion below the **Reference Height**. |

- **Play Wind** and **Stop** affect the active tree. Stopping the last tree stops the timeline only if the add-on started it.
- **Pin** keeps the Geometry Nodes modifier for keyframes and rendering. Otherwise, stopping playback removes the modifier and preserves your settings.
- **Loop Frame Range** sets the scene’s frame range to one full cycle when the panel shows a repeat time.

Saving during playback stores the trees at rest in the viewport. Recovery files can retain the active preview.

## Wind channels

<img src="docs/images/channels.svg" alt="Red for leaf flutter, green for phase, blue for bending and alpha for ambient occlusion" width="100%">

| Channel | Auto Paint |
| :--- | :--- |
| **R · Leaf flutter** | Increases from zero at the stem to the leaf tip. Matching UV corners within a material share values. |
| **G · Branch phase** | Major branches at a fork can have separate phases. Smaller branches and leaves inherit their parent’s phase. |
| **B · Branch bend** | Starts at zero on the trunk and increases towards the tips. Child branches inherit the bend value at the joint. |
| **A · Ambient occlusion** | Uses a Cycles bake for wood and the selected **Leaf AO** mode for foliage. |

### Leaf AO

To update shading without changing RGB, select **A** alone, choose **Settings → Leaf AO** and press **Auto Paint**.

| Mode | Leaf shading |
| :--- | :--- |
| **Crown Depth** | Darkens leaves deeper inside the crown. |
| **Crown Center** | Darkens leaves towards the centre of the foliage bounds. Use **Crown Pivot Offset** to move the centre along the object’s local axes. The orange marker shows its position. Set all three offsets to zero to restore the automatic centre. |
| **Baked AO** | Uses Cycles. This is the only mode that requires Cycles on foliage-only meshes. |
| **From Red** | Uses the painted **R** channel, usually darkest at the leaf stem. |
| **None** | Sets leaf alpha to 1. |

**Leaf AO Black Point** lightens the darkest leaves while keeping white unchanged. **AO Range** sets the bake distance as a fraction of tree height. **Ground Gradient** controls how far the shading extends above the ground.

### Shader references

Tree Wind Paint uses **B = 0** on the trunk. The CRYENGINE and Lumberyard examples use the opposite convention.

- [CRYENGINE 3 — Detail Bending](https://www.cryengine.com/docs/static/engines/cryengine-3/categories/1114113/pages/1310878)
- [UNIGINE — Vertex Color Vegetation](https://developer.unigine.com/en/docs/latest/videotutorials/how_to/how_to_rendering/vertex_color_vegetation)
- [SpeedTree Modeler — Lumberyard wind](https://docs.unity3d.com/speedtree-modeler/manual/wind-lumberyard.html)

## Before exporting

1. **Apply** any manual channel edits. In **Object Mode**, press **Show Wind Colors** to remove the branch and channel preview attributes.
2. For a static mesh, **Stop** wind on each tree. FBX and glTF can bake the current bend into the mesh with **Apply Modifiers** enabled.
3. If the exporter uses **Render** settings, disable pinned wind modifiers for rendering or choose **Viewport**. Check that the exporter includes the wind colour attribute.

For animated Alembic or USD, **Pin** the modifier, enable it for rendering and export a frame range with **Render** evaluation.

## Questions or bugs?

[Open an issue](https://github.com/zloy-pingvin/tree_wind_paint/issues) with your Blender version, steps to reproduce the problem and a small `.blend` file if possible.

Made by [zloy_pingvin](https://github.com/zloy-pingvin) · [Telegram](https://t.me/zloytux)

[GNU GPL v3 or later](LICENSE) · Copyright © 2026 zloy_pingvin
