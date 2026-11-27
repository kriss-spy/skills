#!/usr/bin/env python3
"""
Automated pixel-art craftsmanship linter & visual diagnostic generator.
Checks a 1x RGBA pixel-art PNG for classic beginner mistakes:
  1. L-corner doubles (重叠点) on dark/outline strokes (excluding intentional 90° box corners)
  2. Transparent-floating orphan pixels (0 cardinal opaque neighbors)
  3. 4-isolated single-color pixels (high-frequency noise / stray dots)
  4. Outline-hugging staircase banding (1px highlight/shadow strips mirroring diagonal steps)
  5. Binary alpha & palette hygiene

Also generates:
  - 4x diagnostic overlay PNG (red = L-double, yellow = isolated pixel, magenta = banding)
  - 8x zoomed inspection sheet with a crisp 1px pixel grid for key zones
"""

import argparse
import os
from PIL import Image, ImageDraw


def luma(rgb):
    r, g, b = rgb[:3]
    return 0.299 * r + 0.587 * g + 0.114 * b


def lint_image(img, dark_luma_thresh=58.0, ignore_box=None):
    """
    Analyze a 1x RGBA Pillow Image.
    ignore_box: optional (x0, y0, x1, y1) inclusive rectangle to exclude (e.g., untouched character sprite).
    Returns a dict of findings and coordinates.
    """
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()

    def in_ignored(x, y):
        if ignore_box is None:
            return False
        x0, y0, x1, y1 = ignore_box
        return x0 <= x <= x1 and y0 <= y <= y1

    opaque = [[False] * w for _ in range(h)]
    dark = [[False] * w for _ in range(h)]
    alphas = set()
    colors = set()
    opaque_count = 0

    for y in range(h):
        for x in range(w):
            c = px[x, y]
            alphas.add(c[3])
            if c[3] > 0:
                opaque[y][x] = True
                opaque_count += 1
                colors.add(c)
                if luma(c) < dark_luma_thresh:
                    dark[y][x] = True

    # 1. Detect diagonal L-corner doubles on dark outlines
    # Exclude: pixels inside a 2x2 solid dark block, AND clean 90-degree orthogonal box corners
    # (where both orthogonal arms extend >= 2 pixels straight and there is no diagonal continuation).
    doubles = []
    for y in range(2, h - 2):
        for x in range(2, w - 2):
            if in_ignored(x, y) or not dark[y][x]:
                continue
            in_2x2 = (
                (dark[y][x] and dark[y][x + 1] and dark[y + 1][x] and dark[y + 1][x + 1])
                or (dark[y][x] and dark[y][x - 1] and dark[y + 1][x] and dark[y + 1][x - 1])
                or (dark[y][x] and dark[y][x + 1] and dark[y - 1][x] and dark[y - 1][x + 1])
                or (dark[y][x] and dark[y][x - 1] and dark[y - 1][x] and dark[y - 1][x - 1])
            )
            if in_2x2:
                continue

            u, d, l, r = dark[y - 1][x], dark[y + 1][x], dark[y][x - 1], dark[y][x + 1]
            # Check each of the 4 L orientations
            is_double = False
            if u and r and not d and not l:
                # Diagonal continuation OR short leg (not a >=3px straight vertical + >=3px straight horizontal box corner)
                straight_box = (
                    dark[y - 2][x]
                    and dark[y][x + 2]
                    and not dark[y - 1][x - 1]
                    and not dark[y + 1][x + 1]
                    and not dark[y - 2][x - 1]
                    and not dark[y + 1][x + 2]
                )
                if not straight_box and (dark[y - 1][x - 1] or dark[y + 1][x + 1] or not dark[y - 2][x] or not dark[y][x + 2]):
                    is_double = True
            elif u and l and not d and not r:
                straight_box = (
                    dark[y - 2][x]
                    and dark[y][x - 2]
                    and not dark[y - 1][x + 1]
                    and not dark[y + 1][x - 1]
                    and not dark[y - 2][x + 1]
                    and not dark[y + 1][x - 2]
                )
                if not straight_box and (dark[y - 1][x + 1] or dark[y + 1][x - 1] or not dark[y - 2][x] or not dark[y][x - 2]):
                    is_double = True
            elif d and r and not u and not l:
                straight_box = (
                    dark[y + 2][x]
                    and dark[y][x + 2]
                    and not dark[y + 1][x - 1]
                    and not dark[y - 1][x + 1]
                    and not dark[y + 2][x - 1]
                    and not dark[y - 1][x + 2]
                )
                if not straight_box and (dark[y + 1][x - 1] or dark[y - 1][x + 1] or not dark[y + 2][x] or not dark[y][x + 2]):
                    is_double = True
            elif d and l and not u and not r:
                straight_box = (
                    dark[y + 2][x]
                    and dark[y][x - 2]
                    and not dark[y + 1][x + 1]
                    and not dark[y - 1][x - 1]
                    and not dark[y + 2][x + 1]
                    and not dark[y - 1][x - 2]
                )
                if not straight_box and (dark[y + 1][x + 1] or dark[y - 1][x - 1] or not dark[y + 2][x] or not dark[y][x - 2]):
                    is_double = True

            if is_double:
                doubles.append((x, y))

    # 2. Floating opaque orphans (0 cardinal opaque neighbors) & 4-isolated single-color pixels
    floating_orphans = []
    isolated_color = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if in_ignored(x, y) or not opaque[y][x]:
                continue
            if not (opaque[y - 1][x] or opaque[y + 1][x] or opaque[y][x - 1] or opaque[y][x + 1]):
                floating_orphans.append((x, y))
            c = px[x, y]
            if c not in (px[x - 1, y], px[x + 1, y], px[x, y - 1], px[x, y + 1]):
                isolated_color.append((x, y))

    # 3. Staircase banding detector:
    # Flags non-dark pixels immediately below/above a diagonal outline step where the
    # interior tone ALSO steps at the exact same x column (1:1 outline-hugging banding).
    banding = []
    for y in range(2, h - 2):
        for x in range(2, w - 2):
            if in_ignored(x, y) or not dark[y][x]:
                continue
            # Look for horizontal outline run stepping up or down by 1px at (x, y) -> (x+1, y+-1)
            for dy in (-1, 1):
                if dark[y][x - 1] and not dark[y][x + 1] and dark[y + dy][x + 1]:
                    # Check interior directly below (+1) or above (-1)
                    for side in (1, -1):
                        iy1 = y + side
                        iy2 = y + dy + side
                        if 0 <= iy1 < h and 0 <= iy2 < h:
                            c_left = px[x, iy1]
                            c_right = px[x + 1, iy2]
                            c_below_left = px[x, iy1 + side] if 0 <= iy1 + side < h else None
                            if (
                                c_left[3] == 255
                                and not dark[iy1][x]
                                and c_left == c_right
                                and c_below_left is not None
                                and c_below_left != c_left
                                and not dark[iy1 + side][x]
                            ):
                                # 1px-thick band stepping in lockstep with the outline!
                                banding.append((x, iy1))

    return {
        "size": (w, h),
        "opaque_pixels": opaque_count,
        "unique_colors": len(colors),
        "binary_alpha": alphas.issubset({0, 255}),
        "doubles": sorted(set(doubles)),
        "floating_orphans": sorted(set(floating_orphans)),
        "isolated_color": sorted(set(isolated_color)),
        "banding": sorted(set(banding)),
    }


def save_overlay(img, report, out_path, scale=4):
    """Save a scaled diagnostic image marking doubles (red), banding (magenta), isolated pixels (yellow)."""
    w, h = img.size
    bg = Image.new("RGBA", (w * scale + 24, h * scale + 48), (28, 32, 40, 255))
    up = img.resize((w * scale, h * scale), Image.NEAREST)
    bg.alpha_composite(up, (12, 32))
    d = ImageDraw.Draw(bg)

    for x, y in report["isolated_color"]:
        px0, py0 = 12 + x * scale, 32 + y * scale
        d.rectangle([px0, py0, px0 + scale - 1, py0 + scale - 1], outline=(245, 208, 66, 200))

    for x, y in report["banding"]:
        px0, py0 = 12 + x * scale, 32 + y * scale
        d.rectangle([px0, py0, px0 + scale - 1, py0 + scale - 1], outline=(232, 84, 240, 255))

    for x, y in report["doubles"]:
        px0, py0 = 12 + x * scale, 32 + y * scale
        d.rectangle([px0 - 1, py0 - 1, px0 + scale, py0 + scale], outline=(255, 56, 56, 255))

    summary = (
        f"Lint: doubles(RED)={len(report['doubles'])} | "
        f"banding(MAG)={len(report['banding'])} | "
        f"4-isolated(YEL)={len(report['isolated_color'])} | "
        f"floating={len(report['floating_orphans'])} | colors={report['unique_colors']}"
    )
    d.text((12, 10), summary, fill=(235, 240, 248, 255))
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    bg.save(out_path)


def save_zoomed_crops(img, zones, out_path, scale=8, report=None):
    """
    Save an 8x zoomed inspection sheet with a crisp 1px pixel grid for each named zone.
    zones: list of (label, x, y, w, h).
    """
    pad = 16
    header_h = 22
    cols = min(3, max(1, len(zones)))
    rows = (len(zones) + cols - 1) // cols

    cell_w = max(zw for _, _, _, zw, _ in zones) * scale + pad
    cell_h = max(zh for _, _, _, _, zh in zones) * scale + header_h + pad

    sheet = Image.new("RGBA", (cols * cell_w + pad, rows * cell_h + pad), (32, 36, 44, 255))
    sd = ImageDraw.Draw(sheet)

    double_set = set(report["doubles"]) if report else set()

    for idx, (label, zx, zy, zw, zh) in enumerate(zones):
        r, c = divmod(idx, cols)
        ox = pad + c * cell_w
        oy = pad + r * cell_h

        sd.text((ox, oy), f"{label} ({zx},{zy} {zw}x{zh}) @ {scale}x", fill=(225, 232, 242, 255))
        crop = img.crop((zx, zy, zx + zw, zy + zh))
        # Composite crop over light studio backdrop so dark outlines are easy to inspect
        box_bg = Image.new("RGBA", (zw * scale, zh * scale), (222, 232, 242, 255))
        box_bg.alpha_composite(crop.resize((zw * scale, zh * scale), Image.NEAREST))
        sheet.alpha_composite(box_bg, (ox, oy + header_h))

        # Subtle 1px grid
        gx0, gy0 = ox, oy + header_h
        for gx in range(zw + 1):
            xline = gx0 + gx * scale
            sd.line([(xline, gy0), (xline, gy0 + zh * scale)], fill=(150, 165, 185, 85))
        for gy in range(zh + 1):
            yline = gy0 + gy * scale
            sd.line([(gx0, yline), (gx0 + zw * scale, yline)], fill=(150, 165, 185, 85))

        # Highlight doubles inside this crop with a crisp red corner box
        for dx in range(zw):
            for dy in range(zh):
                if (zx + dx, zy + dy) in double_set:
                    rx0, ry0 = gx0 + dx * scale, gy0 + dy * scale
                    sd.rectangle([rx0, ry0, rx0 + scale, ry0 + scale], outline=(255, 48, 48, 255), width=2)

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    sheet.save(out_path)


def parse_zone(spec):
    name, coords = spec.split(":")
    x, y, w, h = [int(v) for v in coords.split(",")]
    return (name, x, y, w, h)


def main():
    parser = argparse.ArgumentParser(description="Lint a 1x pixel-art PNG for beginner pixel-art mistakes.")
    parser.add_argument("image", help="Path to 1x RGBA PNG sprite.")
    parser.add_argument("--dark-luma", type=float, default=58.0, help="Luma threshold for dark outline detection.")
    parser.add_argument("--ignore-box", help="Optional x0,y0,x1,y1 inclusive rectangle to exclude from checks.")
    parser.add_argument("--overlay", help="Output path for 4x diagnostic overlay PNG.")
    parser.add_argument("--crops", help="Output path for 8x zoomed crop inspection sheet PNG.")
    parser.add_argument("--zones", nargs="*", default=[], help="Crop zones as name:x,y,w,h")
    parser.add_argument("--max-doubles", type=int, default=None, help="Fail with exit code 1 if doubles exceed this count.")
    args = parser.parse_args()

    ignore_box = tuple(int(v) for v in args.ignore_box.split(",")) if args.ignore_box else None
    im = Image.open(args.image).convert("RGBA")
    report = lint_image(im, dark_luma_thresh=args.dark_luma, ignore_box=ignore_box)

    print(f"=== Pixel Art Lint: {args.image} ===")
    print(f"  Size:              {report['size'][0]}x{report['size'][1]}")
    print(f"  Opaque pixels:     {report['opaque_pixels']}")
    print(f"  Unique colors:     {report['unique_colors']}")
    print(f"  Binary alpha:      {report['binary_alpha']}")
    print(f"  L-corner doubles:  {len(report['doubles'])}")
    if report["doubles"]:
        print(f"    sample coords:   {report['doubles'][:20]}")
    print(f"  Staircase banding: {len(report['banding'])}")
    if report["banding"]:
        print(f"    sample coords:   {report['banding'][:20]}")
    print(f"  Floating orphans:  {len(report['floating_orphans'])}")
    print(f"  4-isolated pixels: {len(report['isolated_color'])}")

    if args.overlay:
        save_overlay(im, report, args.overlay, scale=4)
        print(f"  Saved overlay:     {args.overlay}")

    if args.crops:
        zones = [parse_zone(z) for z in args.zones] if args.zones else [
            ("top_left", 0, 0, min(64, im.width), min(64, im.height)),
            ("center", max(0, im.width // 2 - 32), max(0, im.height // 2 - 32), min(64, im.width), min(64, im.height)),
        ]
        save_zoomed_crops(im, zones, args.crops, scale=8, report=report)
        print(f"  Saved 8x crops:    {args.crops}")

    if not report["binary_alpha"]:
        raise SystemExit("FAIL: Non-binary alpha detected.")
    if args.max_doubles is not None and len(report["doubles"]) > args.max_doubles:
        raise SystemExit(f"FAIL: L-corner doubles ({len(report['doubles'])}) exceeded limit ({args.max_doubles}).")


if __name__ == "__main__":
    main()
