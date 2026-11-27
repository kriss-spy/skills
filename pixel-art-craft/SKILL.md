---
name: pixel-art-craft
description: >-
  Craftsmanship rules, double-free drawing primitives, automated pixel-art linter,
  and zoomed-crop verification workflow for creating and refining pixel art sprites
  and animations without beginner mistakes (doubles, jaggies, pillow shading,
  banding, and orphan-pixel noise).
---

# Pixel Art Craftsmanship Skill

Use this skill whenever creating, editing, refactoring, or reviewing pixel art sprites, tiles, or animations (especially Python/Pillow procedural renderers).

## Tools and dependencies

The bundled scripts require Python 3 and Pillow. Resolve script paths from this skill's installed directory, which can differ between agents.
Use the project's Python environment when it provides Pillow. Otherwise, run a helper with `uv run --with pillow <script-path>`.

- [scripts/pixel_primitives.py](scripts/pixel_primitives.py) provides drawing helpers. Import it from the installed skill directory or copy it into the renderer project.
- [scripts/pixel_lint.py](scripts/pixel_lint.py) reports candidate defects and generates inspection images.

Lint findings are heuristics. Diagonal strokes can contain pixels without cardinal neighbors, and intentional details can trigger warnings.
Use visual inspection to classify findings. A low warning count does not verify composition, mechanical connections, or animation direction.

## Core Principles (Brandon James Greer & Pixel-Cluster Fundamentals)

1. **Eliminate Accidental Doubles (重叠点 / L-Corners)**
   - A 1px diagonal or curved outline MUST transition **8-connected** (corner-to-corner), NEVER 4-connected with an extra L-corner pixel.
   - Never add "connector" pixels at slope steps to make a diagonal outline 4-connected — that creates chunky staircase doubles.
   - Intentional 90° box corners (e.g. rectangular plates, wooden signs, vertical hatch corners) are valid; diagonal/curved stairsteps with L-corners are defects.

2. **Avoid Jaggies (锯齿) & Use Monotonic Curves**
   - Straight angled lines must use clean repeating step ratios (`1:1`, `2:1`, `3:1`, `4:1`, `5:1`) rather than irregular mixes like `4-1-3-2`.
   - Curves (fenders, wheel arches, circles, ovals, cables) MUST use **monotonic run-length progressions** per quadrant (e.g., `5-2-1-1`, `3-2-1-1`, `4-2-2-1`) so curvature changes smoothly without wobbles or spikes.

3. **Ban Naive Geometric Rasterizers for Pixel Outlines**
   - **DO NOT** use `ImageDraw.line(..., width > 1)`, `ImageDraw.polygon(..., outline=...)`, `ImageDraw.ellipse()`, `ImageDraw.arc()`, or stacked continuous circles `(x-cx)^2 + (y-cy)^2 <= r^2` to draw 1px pixel-art outlines or curves.
   - **DO** use the bundled helpers in `scripts/pixel_primitives.py`:
     - `draw_pixel_perfect_polyline` / `strip_doubles`
     - `fill_and_outline_polygon` (fills interior, traces double-free 1px contour)
     - `draw_pixel_circle` / `draw_pixel_ellipse` (symmetric, double-free, monotonic curves)
     - `draw_monotonic_curve` (explicit artist-chosen run lengths)
     - `stamp_ascii` (multi-color hand-authored pixel stamps for intricate small shapes)

4. **Cluster-First Shading — Zero Pillow Shading or Outline-Hugging Banding**
   - Pick **one clear directional light source** (consistent across the entire sprite and matching any reference character sprite).
   - Shade with **large, coherent value clusters** describing 3D planes and volumes, NOT 1px highlight/shadow ribbons that wrap symmetrically around every edge.
   - **Avoid banding (条带效应):** Do not mirror a stepped diagonal outline 1:1 with parallel 1px highlight/shadow strips (`top_y + 1`, `top_y + 2`), and do not paint cylinders/barrels as 1px striped rainbows of every color in the ramp. Let the main midtone/lit plane dominate, using crisp specular accents and grounded shadow planes.
   - **Hue shift your ramps:** Shift highlights slightly warmer/lighter and shadows slightly cooler/deeper (or follow the reference sprite's hue direction) instead of flat greyscale brightness stepping.

5. **Eliminate Orphan Pixels & Trigonometric Noise (孤立像素)**
   - Never scatter isolated 1px dots via `round(cx + r * cos(ang))` or dense polyline point-sampling across curves.
   - For rotating mechanical parts (wheels, sprockets, idlers, tracks), prefer **clean discrete hand-authored or pixel-aligned symmetric frames** (e.g. 2–4 clean pixel stamps per symmetry period) so every animation frame has crisp, intentional clusters with zero pixel boiling or stray static.
   - For small emblems, insignia, or icons (`<= 16×16` px), **simplify** into 2–3 bold readable clusters rather than shrinking high-res vector detail into 1px clutter.

6. **Selective Outlining (Sel-Out) & Value Hierarchy**
   - Reserve the darkest outline (`OUT_BLK` / `OUT_PLUM`) for the **exterior silhouette** and major form-separating overlaps.
   - Use softer, colored mid-dark tones (`OUT_SLATE` / `LINE_SOFT` / `ARM_DEEP`) for internal panel seams, hatches, and surface markings so interior lines do not fight the outer silhouette.
   - When compositing alongside an existing hand-pixeled sprite (like a character sprite), match its outline contrast, hue temperature, and cluster density.

7. **Intentional Rule-Breaking (灵活运用)**
   - Every rule exists to serve visual readability and silhouette appeal. Intentional chunky accents (like bold muzzle vents, crisp track tread teeth, or deliberate stylized corners) are fine when done purposefully and verified up close.

---

## Mandatory Verification Workflow

Before finishing any pixel art task:

1. **Run the automated linter** on every modified layer and the final composite:
   ```bash
   uv run --with pillow <skill-dir>/scripts/pixel_lint.py \
     <1x_sprite.png> \
     --overlay <diagnostic_4x.png> \
     --crops <zoomed_8x_crops.png> \
     --zones "zone1:x,y,w,h" "zone2:x,y,w,h"
   ```
2. **Inspect the numbers AND the images:**
   - Read `<diagnostic_4x.png>` (red = diagonal L-doubles, yellow = 4-isolated orphan pixels, magenta = outline-hugging banding).
   - Read `<zoomed_8x_crops.png>` (8× nearest-neighbor crops with a 1px pixel grid of every curved/sloped/detailed area).
   - Read the full 4× light and dark previews (and key animation frames if animated).
3. **Iterate until clean:**
   - Target **0 accidental diagonal doubles** on main outlines, slopes, curves, and wheels.
   - Minimize 4-isolated orphan noise (only intentional glints, rivets, or tiny kanji strokes should remain).
   - Confirm smooth silhouette readability at 1×/2× AND crisp pixel craft at 8×.
