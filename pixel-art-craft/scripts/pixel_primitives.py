#!/usr/bin/env python3
"""
Pixel-art-safe drawing primitives (pure Python + Pillow).
Designed to eliminate beginner rasterization artifacts:
  - No accidental L-corner doubles on 1px diagonal/curved outlines
  - Symmetric, monotonic pixel-art circles and ellipses
  - Explicit run-length monotonic curves
  - Multi-color ASCII pixel-stamp rendering
"""

from PIL import Image, ImageDraw


def px_set(im, x, y, col):
    if 0 <= x < im.width and 0 <= y < im.height:
        im.putpixel((int(x), int(y)), col)


def hline(im, x0, x1, y, col):
    x0, x1, y = int(x0), int(x1), int(y)
    if x0 > x1:
        x0, x1 = x1, x0
    for x in range(x0, x1 + 1):
        px_set(im, x, y, col)


def vline(im, x, y0, y1, col):
    x, y0, y1 = int(x), int(y0), int(y1)
    if y0 > y1:
        y0, y1 = y1, y0
    for y in range(y0, y1 + 1):
        px_set(im, x, y, col)


def bresenham_line(x0, y0, x1, y1):
    """Strictly 8-connected 1px integer line (never produces L-corner doubles)."""
    x0, y0, x1, y1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
    pts = []
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        pts.append((x, y))
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy
    return pts


def strip_doubles(points, closed=False, preserve_corners=True):
    """
    Aseprite-style 'Pixel-Perfect' double filter.
    Removes any intermediate pixel P[i] that creates a 4-connected L-corner between
    diagonally adjacent neighbors P[i-1] and P[i+1] (|dx|==1 and |dy|==1),
    while optionally preserving true 90-degree corners where orthogonal runs have length >= 2.
    """
    # Deduplicate consecutive identical points
    dedup = []
    for p in points:
        if not dedup or dedup[-1] != p:
            dedup.append(p)
    if closed and len(dedup) > 1 and dedup[0] == dedup[-1]:
        dedup.pop()
    if len(dedup) < 3:
        return dedup

    pts = list(dedup)
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        n = len(pts)
        keep = [True] * n
        i = 0
        while i < n:
            if not closed and (i == 0 or i == n - 1):
                i += 1
                continue
            prev_p = pts[(i - 1) % n]
            cur_p = pts[i]
            next_p = pts[(i + 1) % n]
            # Check if prev_p -> cur_p -> next_p is an orthogonal L-step whose endpoints are diagonal
            d1x, d1y = cur_p[0] - prev_p[0], cur_p[1] - prev_p[1]
            d2x, d2y = next_p[0] - cur_p[0], next_p[1] - cur_p[1]
            is_l = (
                abs(d1x) + abs(d1y) == 1
                and abs(d2x) + abs(d2y) == 1
                and abs(next_p[0] - prev_p[0]) == 1
                and abs(next_p[1] - prev_p[1]) == 1
            )
            if is_l:
                # Preserve true 90-degree box corners: prev2->prev->cur is same axis AND cur->next->next2 is same axis
                is_box_corner = False
                if preserve_corners and n >= 5:
                    if closed or (i >= 2 and i <= n - 3):
                        p2 = pts[(i - 2) % n]
                        n2 = pts[(i + 2) % n]
                        if (prev_p[0] - p2[0], prev_p[1] - p2[1]) == (d1x, d1y) and (
                            n2[0] - next_p[0],
                            n2[1] - next_p[1],
                        ) == (d2x, d2y):
                            is_box_corner = True
                if not is_box_corner:
                    keep[i] = False
                    changed = True
                    # Skip next pixel in this pass so we don't break connectivity
                    i += 2
                    continue
            i += 1
        pts = [p for p, k in zip(pts, keep) if k]
    return pts


def draw_pixel_perfect_polyline(im, vertices, col, closed=False, preserve_corners=True):
    """Draw a 1px double-free polyline through integer vertices."""
    if len(vertices) < 2:
        for x, y in vertices:
            px_set(im, x, y, col)
        return []
    raw = []
    count = len(vertices) if closed else len(vertices) - 1
    for i in range(count):
        x0, y0 = vertices[i]
        x1, y1 = vertices[(i + 1) % len(vertices)]
        seg = bresenham_line(x0, y0, x1, y1)
        if raw and seg and raw[-1] == seg[0]:
            raw.extend(seg[1:])
        else:
            raw.extend(seg)
    clean = strip_doubles(raw, closed=closed, preserve_corners=preserve_corners)
    for x, y in clean:
        px_set(im, x, y, col)
    return clean


def fill_and_outline_polygon(im, vertices, fill=None, outline=None, preserve_corners=True):
    """
    Fill a polygon cleanly, then stroke a strictly 1px pixel-perfect outline (no doubles)
    instead of Pillow's ImageDraw.polygon(outline=...).
    """
    if fill is not None:
        d = ImageDraw.Draw(im)
        d.polygon([(int(round(x)), int(round(y))) for x, y in vertices], fill=fill)
    if outline is not None:
        draw_pixel_perfect_polyline(im, vertices, outline, closed=True, preserve_corners=preserve_corners)


def draw_monotonic_curve(im, x0, y0, runs, dx_sign=1, dy_sign=1, axis="x", col=(0, 0, 0, 255)):
    """
    Draw a pixel-art curve from explicit run lengths (e.g. runs=[4, 2, 1, 1]).
    Each run steps along `axis` ('x' or 'y'), then steps diagonally (8-connected, zero doubles!)
    into the next run. Returns the list of plotted (x, y) pixels.
    """
    pts = []
    x, y = int(x0), int(y0)
    for idx, length in enumerate(runs):
        for s in range(length):
            px_set(im, x, y, col)
            pts.append((x, y))
            if s < length - 1:
                if axis == "x":
                    x += dx_sign
                else:
                    y += dy_sign
        if idx < len(runs) - 1:
            # Diagonal step into next run -> strictly 8-connected, 0 L-doubles
            x += dx_sign
            y += dy_sign
    return pts


def pixel_circle_outline(cx, cy, radius, even_center=False):
    """
    Generate a clean, symmetric, double-free 1px pixel-art circle outline using the
    integer midpoint algorithm (with automatic double cleanup at 45-degree junctions).
    If even_center=True, center lies between (cx, cy) and (cx+1, cy+1) for even diameters.
    """
    r = int(round(radius))
    if r <= 0:
        return [(int(cx), int(cy))]

    # Compute first octant (x from 0..y) via midpoint circle algorithm
    octant = []
    x = 0
    y = r
    d = 1 - r
    while x <= y:
        octant.append((x, y))
        x += 1
        if d < 0:
            d += 2 * x + 1
        else:
            y -= 1
            d += 2 * (x - y) + 1

    # Remove single-pixel 45-degree L-double if the last step turned orthogonally into diagonal mirror
    if len(octant) >= 2 and octant[-1][0] == octant[-1][1] and octant[-2][1] == octant[-1][1]:
        # octant[-1] = (k, k), octant[-2] = (k-1, k), mirrored octant has (k, k-1) -> L-corner at (k, k)!
        octant.pop()

    ox = 1 if even_center else 0
    oy = 1 if even_center else 0
    pts = set()
    for dx, dy in octant:
        for sx, sy in (
            (cx + dx + ox, cy + dy + oy),
            (cx - dx, cy + dy + oy),
            (cx + dx + ox, cy - dy),
            (cx - dx, cy - dy),
            (cx + dy + ox, cy + dx + oy),
            (cx - dy, cy + dx + oy),
            (cx + dy + ox, cy - dx),
            (cx - dy, cy - dx),
        ):
            pts.add((int(sx), int(sy)))
    return sorted(pts)


def draw_pixel_circle(im, cx, cy, radius, fill=None, outline=None, even_center=False):
    """Draw a clean symmetric pixel-art circle with optional fill and 1px double-free outline."""
    border = set(pixel_circle_outline(cx, cy, radius, even_center=even_center))
    if fill is not None:
        # Fill strictly between left/right border extents per scanline
        rows = {}
        for x, y in border:
            if y not in rows:
                rows[y] = [x, x]
            else:
                rows[y][0] = min(rows[y][0], x)
                rows[y][1] = max(rows[y][1], x)
        for y, (xmin, xmax) in rows.items():
            hline(im, xmin, xmax, y, fill)
    if outline is not None:
        for x, y in border:
            px_set(im, x, y, outline)
    return border


def pixel_ellipse_outline(cx, cy, rx, ry):
    """
    Generate a clean, symmetric, double-free 1px integer midpoint ellipse outline.
    rx, ry are integer semi-axes (e.g. rx=4, ry=8 -> 9x17 ellipse).
    """
    rx, ry = int(round(rx)), int(round(ry))
    if rx <= 0 or ry <= 0:
        return [(int(cx), int(cy))]

    # Midpoint ellipse algorithm for Quadrant I (x >= 0, y >= 0)
    q1 = []
    rx2 = rx * rx
    ry2 = ry * ry
    two_rx2 = 2 * rx2
    two_ry2 = 2 * ry2

    x = 0
    y = ry
    px_v = 0
    py_v = two_rx2 * y

    # Region 1
    p = round(ry2 - (rx2 * ry) + (0.25 * rx2))
    while px_v < py_v:
        q1.append((x, y))
        x += 1
        px_v += two_ry2
        if p < 0:
            p += ry2 + px_v
        else:
            y -= 1
            py_v -= two_rx2
            p += ry2 + px_v - py_v

    # Region 2
    p = round(ry2 * (x + 0.5) * (x + 0.5) + rx2 * (y - 1) * (y - 1) - rx2 * ry2)
    while y >= 0:
        q1.append((x, y))
        y -= 1
        py_v -= two_rx2
        if p > 0:
            p += rx2 - py_v
        else:
            x += 1
            px_v += two_ry2
            p += rx2 - py_v + px_v

    # Strip any L-corner doubles inside Quadrant I
    q1 = strip_doubles(q1, closed=False, preserve_corners=False)

    pts = set()
    for dx, dy in q1:
        pts.add((int(cx + dx), int(cy + dy)))
        pts.add((int(cx - dx), int(cy + dy)))
        pts.add((int(cx + dx), int(cy - dy)))
        pts.add((int(cx - dx), int(cy - dy)))
    return sorted(pts)


def draw_pixel_ellipse(im, cx, cy, rx, ry, fill=None, outline=None):
    """Draw a clean symmetric pixel-art ellipse with optional fill and 1px double-free outline."""
    border = set(pixel_ellipse_outline(cx, cy, rx, ry))
    if fill is not None:
        rows = {}
        for x, y in border:
            if y not in rows:
                rows[y] = [x, x]
            else:
                rows[y][0] = min(rows[y][0], x)
                rows[y][1] = max(rows[y][1], x)
        for y, (xmin, xmax) in rows.items():
            hline(im, xmin, xmax, y, fill)
    if outline is not None:
        for x, y in border:
            px_set(im, x, y, outline)
    return border


def stamp_ascii(im, x0, y0, rows, palette_map, skip_chars=(".", " ")):
    """
    Stamp a multi-color ASCII pixel sprite onto `im` at top-left `(x0, y0)`.
    Any character in `skip_chars` is left transparent/unchanged.
    """
    x0, y0 = int(x0), int(y0)
    for dy, row in enumerate(rows):
        for dx, ch in enumerate(row):
            if ch in skip_chars:
                continue
            col = palette_map[ch]
            if col is not None:
                px_set(im, x0 + dx, y0 + dy, col)


def extract_clean_outline_from_mask(mask_pixels, thickness_check=True):
    """
    Given a set of opaque (x, y) coordinates, return the outer 1px border pixels
    (pixels in mask that have at least one 4-neighbor outside mask) with L-doubles
    identified, or return the 4-connected exterior shell for clean outlining.
    """
    mask = set(mask_pixels)
    border = set()
    for x, y in mask:
        if any((x + dx, y + dy) not in mask for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))):
            border.add((x, y))
    if not thickness_check:
        return border
    # Remove interior-side L-corners: pixels in `border` that only touch the exterior diagonally
    # (already excluded by 4-neighbor test) OR that have two orthogonal border neighbors whose
    # opposite diagonal is inside the mask while their outer diagonal is outside.
    cleaned = set(border)
    for x, y in list(border):
        # If removing (x, y) from the border still keeps every exterior 4-neighbor separated
        # from the interior by an 8-connected border pixel, and (x,y) is an L-corner on a diagonal:
        u = (x, y - 1) in cleaned
        d = (x, y + 1) in cleaned
        l = (x - 1, y) in cleaned
        r = (x + 1, y) in cleaned
        if u and r and not d and not l and (x + 1, y - 1) not in mask and (x - 1, y + 1) in mask:
            # Diagonal step with inner L-pixel at (x, y) — check it's not a straight box corner
            if (x, y - 2) not in cleaned or (x + 2, y) not in cleaned:
                cleaned.discard((x, y))
        elif u and l and not d and not r and (x - 1, y - 1) not in mask and (x + 1, y + 1) in mask:
            if (x, y - 2) not in cleaned or (x - 2, y) not in cleaned:
                cleaned.discard((x, y))
        elif d and r and not u and not l and (x + 1, y + 1) not in mask and (x - 1, y - 1) in mask:
            if (x, y + 2) not in cleaned or (x + 2, y) not in cleaned:
                cleaned.discard((x, y))
        elif d and l and not u and not r and (x - 1, y + 1) not in mask and (x + 1, y - 1) in mask:
            if (x, y + 2) not in cleaned or (x - 2, y) not in cleaned:
                cleaned.discard((x, y))
    return cleaned


if __name__ == "__main__":
    # Self-test pixel_circle_outline & pixel_ellipse_outline for zero diagonal L-doubles
    for rad in range(3, 13):
        pts = set(pixel_circle_outline(20, 20, rad))
        doubles = 0
        for x, y in pts:
            u, d, l, r = (x, y - 1) in pts, (x, y + 1) in pts, (x - 1, y) in pts, (x + 1, y) in pts
            if (u and r and not d and not l) or (u and l and not d and not r) or (d and r and not u and not l) or (d and l and not u and not r):
                doubles += 1
        assert doubles == 0, f"Circle r={rad} had {doubles} doubles!"
    for rx, ry in [(4, 8), (5, 8), (6, 10), (3, 6)]:
        pts = set(pixel_ellipse_outline(20, 20, rx, ry))
        doubles = 0
        for x, y in pts:
            u, d, l, r = (x, y - 1) in pts, (x, y + 1) in pts, (x - 1, y) in pts, (x + 1, y) in pts
            if (u and r and not d and not l) or (u and l and not d and not r) or (d and r and not u and not l) or (d and l and not u and not r):
                doubles += 1
        assert doubles == 0, f"Ellipse ({rx},{ry}) had {doubles} doubles!"
    print("OK: pixel_primitives self-test passed (0 doubles across all tested circles and ellipses).")
