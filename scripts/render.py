#!/usr/bin/env python3
"""Offline fixed-script renderer for `twelve-month-pet-clock` (year · 十二个月的宠物日记).

Generates a 720x960 (3:4) @ 30fps, 360 frames (12.0s) H.264 MP4 annual clock diary:
  - 12 crisp 1.0s monthly photo cuts with gentle Ken Burns push-in (accepts 1..N photos smoothly,
    auto-cycling with varied crop focus if fewer than 12 photos are provided).
  - Creamy off-white (#fffdf3) organically hand-sketched dotted/dashed oval dial (cx=357, cy=449,
    rx=256, ry=367), wobbly hand-drawn 1-12 month numerals, smooth month-stepping clock hand + rosy
    center pivot (#f383ed), adorable procedural vector doodle puppy trotting around the oval rim,
    and bottom handwritten signature (IndieFlower + ZCOOLKuaiLe).
  - Clean audio policy: uses explicit `bgm_path` or bundled `assets/reference.m4a` when present,
    otherwise outputs clean silent MP4 (`-an`), never synthesized audio.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

try:
    import cv2  # type: ignore
except Exception:
    cv2 = None

CANVAS_W = 720
CANVAS_H = 960
FPS = 30
MONTHS = 12
FRAMES_PER_MONTH = 30
TOTAL_FRAMES = MONTHS * FRAMES_PER_MONTH  # 360 frames = 12.0s

# Reference oval dial geometry scaled cleanly to 720x960
DIAL_CX = 357.0
DIAL_CY = 449.0
DIAL_RX = 256.0
DIAL_RY = 367.0

CREAM_RGB = (255, 253, 243)   # #fffdf3
INK_RGB = (45, 39, 39)        # #2d2727
ROSY_RGB = (243, 131, 237)    # #f383ed

SKILL_ROOT = Path(__file__).resolve().parent.parent
FONTS_DIR = SKILL_ROOT / "assets" / "fonts"
FONT_INDIE = FONTS_DIR / "IndieFlower-Regular.ttf"
FONT_KUAILE = FONTS_DIR / "ZCOOLKuaiLe-Regular.ttf"

VARIED_FOCUSES = [
    (0.50, 0.45),
    (0.43, 0.40),
    (0.57, 0.46),
    (0.48, 0.35),
    (0.54, 0.54),
    (0.42, 0.50),
    (0.58, 0.38),
    (0.50, 0.56),
    (0.46, 0.42),
    (0.55, 0.44),
    (0.44, 0.48),
    (0.52, 0.40),
]


class RenderError(Exception):
    def __init__(self, code: str, message: str, remedy: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.remedy = remedy
        self.details = details or {}


def emit_json(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def parse_hex_color(value: Any, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not isinstance(value, str):
        return fallback
    s = value.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def contains_cjk(text: str) -> bool:
    for ch in text:
        cp = ord(ch)
        if (
            0x4E00 <= cp <= 0x9FFF
            or 0x3400 <= cp <= 0x4DBF
            or 0x3000 <= cp <= 0x303F
            or 0xFF00 <= cp <= 0xFFEF
        ):
            return True
    return False


def resolve_input_path(raw: str, field: str) -> Path:
    if not raw or not isinstance(raw, str):
        raise RenderError("MISSING_INPUT", f"Missing path for '{field}'.", f"Provide a valid relative path for '{field}'.")
    if "://" in raw:
        raise RenderError("REMOTE_URL_FORBIDDEN", f"Remote URL forbidden for '{field}'.", "Upload local file to sandbox workspace.")
    p = Path(raw)
    if not p.is_file():
        raise RenderError("FILE_NOT_FOUND", f"File not found: {raw}", "Upload the file to workspace and verify relative path.", {"field": field, "path": raw})
    return p


def load_font(text: str, size: int) -> tuple[ImageFont.FreeTypeFont, bool]:
    candidates = [FONT_KUAILE, FONT_INDIE] if contains_cjk(text) else [FONT_INDIE, FONT_KUAILE]
    for p in candidates:
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), max(10, int(size))), True
            except OSError:
                continue
    return ImageFont.load_default(), False


def cover_crop_image(
    img: Image.Image, target_w: int, target_h: int, focus: tuple[float, float], zoom: float = 1.0
) -> Image.Image:
    src_w, src_h = img.size
    fx = float(np.clip(focus[0], 0.0, 1.0))
    fy = float(np.clip(focus[1], 0.0, 1.0))
    zm = max(1.0, float(zoom))
    scale = max(target_w / max(1, src_w), target_h / max(1, src_h)) * zm
    crop_w = max(1, min(src_w, int(round(target_w / scale))))
    crop_h = max(1, min(src_h, int(round(target_h / scale))))
    x0 = int(round(np.clip(fx * src_w - crop_w * 0.5, 0.0, max(0.0, src_w - crop_w))))
    y0 = int(round(np.clip(fy * src_h - crop_h * 0.5, 0.0, max(0.0, src_h - crop_h))))
    return img.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((target_w, target_h), Image.Resampling.LANCZOS)


def oval_point(theta: float, rx: float = DIAL_RX, ry: float = DIAL_RY, wobble: float = 1.0) -> tuple[float, float]:
    """Point along the organically hand-sketched oval perimeter with subtle sinusoidal hand wobble."""
    dr = wobble * (2.2 * math.sin(5.0 * theta + 0.45) + 1.35 * math.cos(9.0 * theta - 0.3))
    x = DIAL_CX + (rx + dr) * math.cos(theta)
    y = DIAL_CY + (ry + dr * 1.15) * math.sin(theta)
    return (x, y)


def build_static_dial_overlay(
    signature: str,
    cream_rgb: tuple[int, int, int],
    seed: int = 2026,
) -> tuple[np.ndarray, bool]:
    """Pre-render 3x supersampled hand-sketched dotted oval dial, 1-12 numerals, and bottom signature."""
    ss = 3
    w_hi, h_hi = CANVAS_W * ss, CANVAS_H * ss
    sh_layer = Image.new("RGBA", (w_hi, h_hi), (0, 0, 0, 0))
    fg_layer = Image.new("RGBA", (w_hi, h_hi), (0, 0, 0, 0))
    sh_draw = ImageDraw.Draw(sh_layer)
    fg_draw = ImageDraw.Draw(fg_layer)

    rng = np.random.default_rng(seed)

    # 1. Organically hand-sketched dotted/dashed oval ring (84 irregular dashes + little dots)
    num_dashes = 84
    d_theta = (2.0 * math.pi) / num_dashes
    for i in range(num_dashes):
        t0 = -math.pi / 2.0 + i * d_theta + float(rng.uniform(-0.005, 0.005))
        span = d_theta * float(rng.uniform(0.38, 0.56))
        steps = 5
        pts = []
        for s in range(steps + 1):
            th = t0 + span * (s / steps)
            px, py = oval_point(th, DIAL_RX, DIAL_RY, wobble=1.0)
            pts.append((px * ss, py * ss))
        w_stroke = max(2, int(round(float(rng.uniform(2.0, 3.0)) * ss)))
        sh_pts = [(x + 1.5 * ss, y + 2.0 * ss) for x, y in pts]
        sh_draw.line(sh_pts, fill=(24, 20, 20, 125), width=w_stroke + ss)
        fg_draw.line(pts, fill=(*cream_rgb, 240), width=w_stroke)
        # Round end dots for organic pen-stipple warmth
        r_cap = w_stroke * 0.45
        for ex, ey in (pts[0], pts[-1]):
            fg_draw.ellipse([ex - r_cap, ey - r_cap, ex + r_cap, ey + r_cap], fill=(*cream_rgb, 240))

    # 2. Hand-drawn month numerals 1..12 slightly inside the oval ring
    num_font, ok_num = load_font("12", int(35 * ss))
    num_rx = DIAL_RX - 36.0
    num_ry = DIAL_RY - 40.0
    for m in range(1, 13):
        ang = -math.pi / 2.0 + (m % 12) * (math.pi / 6.0)
        nx, ny = oval_point(ang, num_rx, num_ry, wobble=0.6)
        label = str(m)
        bb = fg_draw.textbbox((0, 0), label, font=num_font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pad = 16 * ss
        d_img = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
        d_sh = Image.new("RGBA", (tw + pad * 2, th + pad * 2), (0, 0, 0, 0))
        dd = ImageDraw.Draw(d_img)
        ds = ImageDraw.Draw(d_sh)
        tx = pad - bb[0]
        ty = pad - bb[1]
        ds.text((tx + 2 * ss, ty + 2.5 * ss), label, font=num_font, fill=(22, 18, 18, 150), stroke_width=ss, stroke_fill=(22, 18, 18, 120))
        dd.text((tx, ty), label, font=num_font, fill=(*cream_rgb, 246), stroke_width=max(1, int(0.6 * ss)), stroke_fill=(*cream_rgb, 246))
        tilt = float(rng.uniform(-7.0, 7.0))
        d_rot = d_img.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
        s_rot = d_sh.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
        px = int(round(nx * ss - d_rot.width * 0.5))
        py = int(round(ny * ss - d_rot.height * 0.5))
        sh_layer.alpha_composite(s_rot, dest=(px, py))
        fg_layer.alpha_composite(d_rot, dest=(px, py))

    # 3. Crisp bottom handwritten signature centered near bottom
    ok_sig = True
    sig = signature.strip()
    if sig:
        sig_fs = 30 if not contains_cjk(sig) else 28
        sig_font, ok_sig = load_font(sig, sig_fs * ss)
        bb = fg_draw.textbbox((0, 0), sig, font=sig_font)
        sw, sh = bb[2] - bb[0], bb[3] - bb[1]
        sx = int(round((w_hi - sw) * 0.5)) - bb[0]
        sy = int(round(905 * ss - sh * 0.5)) - bb[1]
        sh_draw.text((sx + 2 * ss, sy + 2.5 * ss), sig, font=sig_font, fill=(18, 16, 16, 175), stroke_width=2 * ss, stroke_fill=(18, 16, 16, 130))
        fg_draw.text((sx, sy), sig, font=sig_font, fill=(*cream_rgb, 248))

    sh_blur = sh_layer.filter(ImageFilter.GaussianBlur(radius=2.5 * ss))
    comp_hi = Image.alpha_composite(sh_blur, fg_layer)
    comp_lo = comp_hi.resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
    return np.asarray(comp_lo, dtype=np.float32) / 255.0, (ok_num and ok_sig)


def draw_doodle_puppy_sprite(
    t_sec: float,
    facing_left: bool,
    cream_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    rosy_rgb: tuple[int, int, int],
    size_px: int = 86,
) -> Image.Image:
    """Procedural vector doodle puppy trotting merrily (3x supersampled)."""
    ss = 3
    S = size_px * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Coordinate helper centered around (0.5, 0.55)
    cx, cy = S * 0.50, S * 0.54
    u = S / 100.0  # 100 logical units inside sprite

    # Lively trotting gait cycle
    gait = t_sec * 16.0
    leg_f1 = math.sin(gait) * 7.5
    leg_f2 = -math.sin(gait) * 7.5
    leg_b1 = math.sin(gait + math.pi * 0.85) * 7.5
    leg_b2 = -math.sin(gait + math.pi * 0.85) * 7.5
    tail_wag = math.sin(t_sec * 22.0) * 6.0
    ear_bob = math.sin(gait * 2.0) * 1.8

    outline = (*ink_rgb, 235)
    cream = (*cream_rgb, 255)
    rosy = (*rosy_rgb, 235)
    stroke_w = max(2, int(round(2.4 * u)))

    # 1. Wagging curved tail (rear-left)
    tail_pts = [
        (cx - 17 * u, cy - 3 * u),
        (cx - 25 * u, cy - (11 + tail_wag * 0.5) * u),
        (cx - 28 * u, cy - (17 + tail_wag * 0.7) * u),
    ]
    draw.line(tail_pts, fill=outline, width=int(round(6.2 * u)), joint="curve")
    draw.line(tail_pts, fill=cream, width=int(round(3.4 * u)), joint="curve")

    # 2. Four lively bouncing trot legs (back pair slightly darker cream tint for depth)
    back_tint = (max(0, cream_rgb[0] - 18), max(0, cream_rgb[1] - 18), max(0, cream_rgb[2] - 20), 255)
    legs = [
        # (hip_x, hip_y, foot_dx, foot_dy, fill)
        (-11.0, 9.0, -4.0 + leg_b2, 16.0 - max(0.0, leg_b2 * 0.35), back_tint),
        (10.0, 9.0, 4.0 + leg_f2, 16.0 - max(0.0, leg_f2 * 0.35), back_tint),
        (-14.0, 9.0, -5.0 + leg_b1, 17.0 - max(0.0, leg_b1 * 0.4), cream),
        (13.0, 9.0, 5.0 + leg_f1, 17.0 - max(0.0, leg_f1 * 0.4), cream),
    ]
    for hx, hy, fdx, fdy, lfill in legs:
        p0 = (cx + hx * u, cy + hy * u)
        p1 = (cx + (hx + fdx) * u, cy + (hy + fdy) * u)
        draw.line([p0, p1], fill=outline, width=int(round(6.6 * u)))
        draw.line([p0, p1], fill=lfill, width=int(round(3.8 * u)))
        r_paw = 2.6 * u
        draw.ellipse([p1[0] - r_paw, p1[1] - r_paw, p1[0] + r_paw, p1[1] + r_paw], fill=lfill, outline=outline, width=max(1, int(1.2 * u)))

    # 3. Plump fluffy rounded body (facing right by default)
    draw.ellipse(
        [cx - 20 * u, cy - 11 * u, cx + 19 * u, cy + 13 * u],
        fill=cream,
        outline=outline,
        width=stroke_w,
    )
    # Cute dark doodle spot on puppy's back (just like reference white-and-black doodle dog!)
    draw.ellipse(
        [cx - 10 * u, cy - 10 * u, cx + 2 * u, cy + 1 * u],
        fill=(*ink_rgb, 210),
    )

    # 4. Rounded fluffy head + cute snout (on right)
    hx, hy = cx + 19 * u, cy - 10 * u
    # Head circle
    draw.ellipse(
        [hx - 14 * u, hy - 13 * u, hx + 14 * u, hy + 12 * u],
        fill=cream,
        outline=outline,
        width=stroke_w,
    )
    # Snout bump
    draw.ellipse(
        [hx + 6 * u, hy - 4 * u, hx + 18 * u, hy + 8 * u],
        fill=cream,
        outline=outline,
        width=max(2, int(round(1.9 * u))),
    )
    # Blend cheek seam cleanly
    draw.ellipse([hx - 4 * u, hy - 5 * u, hx + 11 * u, hy + 8 * u], fill=cream)

    # 5. Cute floppy charcoal ear
    draw.ellipse(
        [hx - 12 * u, hy - (7 - ear_bob) * u, hx - 2 * u, hy + (8 + ear_bob) * u],
        fill=(*ink_rgb, 240),
    )

    # 6. Expressive dark eye, tiny nose, and rosy cheek (#f383ed)
    ex, ey = hx + 5.5 * u, hy - 3.5 * u
    draw.ellipse([ex - 2.4 * u, ey - 2.6 * u, ex + 2.4 * u, ey + 2.6 * u], fill=outline)
    # Tiny white sparkle in eye
    draw.ellipse([ex - 0.8 * u, ey - 1.5 * u, ex + 0.8 * u, ey + 0.1 * u], fill=(255, 255, 255, 245))
    # Tiny nose tip
    nx, ny = hx + 16.5 * u, hy + 0.2 * u
    draw.ellipse([nx - 2.6 * u, ny - 2.2 * u, nx + 2.6 * u, ny + 2.2 * u], fill=outline)
    # Rosy pink cheek dot (#f383ed)
    rkx, rky = hx + 4.8 * u, hy + 3.6 * u
    draw.ellipse([rkx - 3.6 * u, rky - 2.4 * u, rkx + 3.6 * u, rky + 2.4 * u], fill=rosy)

    if facing_left:
        img = ImageOps.mirror(img)
    return img.resize((size_px, size_px), Image.Resampling.LANCZOS)


def ease_out_back(u: float) -> float:
    u = float(np.clip(u, 0.0, 1.0))
    c1 = 1.35
    c3 = c1 + 1.0
    return 1.0 + c3 * ((u - 1.0) ** 3) + c1 * ((u - 1.0) ** 2)


def draw_dynamic_clock_and_puppy(
    t_sec: float,
    month_idx: int,
    local_t: float,
    cream_rgb: tuple[int, int, int],
    ink_rgb: tuple[int, int, int],
    rosy_rgb: tuple[int, int, int],
) -> np.ndarray:
    """Render per-frame clock hands, rosy pivot, active month glow, and running puppy."""
    ss = 2
    layer_sh = Image.new("RGBA", (CANVAS_W * ss, CANVAS_H * ss), (0, 0, 0, 0))
    layer_fg = Image.new("RGBA", (CANVAS_W * ss, CANVAS_H * ss), (0, 0, 0, 0))
    sd = ImageDraw.Draw(layer_sh)
    fd = ImageDraw.Draw(layer_fg)

    cx, cy = DIAL_CX * ss, DIAL_CY * ss

    # 1. Ultra-soft warm halo around active month numeral (blurred so it glows subtly, never a flat disc)
    cur_month_num = month_idx + 1
    ang_cur = -math.pi / 2.0 + (cur_month_num % 12) * (math.pi / 6.0)
    hx, hy = oval_point(ang_cur, DIAL_RX - 36.0, DIAL_RY - 40.0, wobble=0.6)
    r_glow = 20 * ss
    sd.ellipse(
        [hx * ss - r_glow, hy * ss - r_glow, hx * ss + r_glow, hy * ss + r_glow],
        fill=(*cream_rgb, 36),
    )

    # 2. Shorter secondary clock hand (gentle classic upper-left drift matching year.jpg)
    short_ang = math.radians(-144.0 + 10.0 * math.sin(t_sec * 0.45))
    short_len = 88.0 * ss
    sx2 = cx + math.cos(short_ang) * short_len
    sy2 = cy + math.sin(short_ang) * short_len
    sd.line([(cx + 2 * ss, cy + 2.5 * ss), (sx2 + 2 * ss, sy2 + 2.5 * ss)], fill=(20, 16, 16, 130), width=int(4.2 * ss))
    fd.line([(cx, cy), (sx2, sy2)], fill=(*cream_rgb, 232), width=int(3.2 * ss))
    r_tip = 2.0 * ss
    fd.ellipse([sx2 - r_tip, sy2 - r_tip, sx2 + r_tip, sy2 + r_tip], fill=(*cream_rgb, 232))

    # 3. Main month-stepping clock hand (smooth cubic overshoot in first 0.24s of each month)
    prev_ang = -math.pi / 2.0 + month_idx * (math.pi / 6.0)
    target_ang = -math.pi / 2.0 + (month_idx + 1) * (math.pi / 6.0)
    step_u = min(1.0, local_t / 0.24)
    hand_ang = prev_ang + (target_ang - prev_ang) * ease_out_back(step_u)
    # Elliptical hand length proportional to oval radius along hand_ang
    rad_at_ang = math.hypot((DIAL_RX - 76.0) * math.cos(hand_ang), (DIAL_RY - 86.0) * math.sin(hand_ang))
    long_len = min(rad_at_ang, 185.0) * ss
    lx2 = cx + math.cos(hand_ang) * long_len
    ly2 = cy + math.sin(hand_ang) * long_len

    sd.line([(cx + 2 * ss, cy + 2.5 * ss), (lx2 + 2 * ss, ly2 + 2.5 * ss)], fill=(20, 16, 16, 145), width=int(4.8 * ss))
    fd.line([(cx, cy), (lx2, ly2)], fill=(*cream_rgb, 250), width=int(3.6 * ss))

    # Delicate hand-drawn open arrowhead tip
    arrow_len = 13.0 * ss
    for delta in (2.55, -2.55):
        ax = lx2 + math.cos(hand_ang + delta) * arrow_len
        ay = ly2 + math.sin(hand_ang + delta) * arrow_len
        sd.line([(lx2 + 2 * ss, ly2 + 2.5 * ss), (ax + 2 * ss, ay + 2.5 * ss)], fill=(20, 16, 16, 130), width=int(3.8 * ss))
        fd.line([(lx2, ly2), (ax, ay)], fill=(*cream_rgb, 250), width=int(3.0 * ss))

    # 4. Rosy center pivot dot (#f383ed + creamy ring, faithful to year.jpg)
    rp_out = 10.5 * ss
    rp_in = 7.2 * ss
    sd.ellipse([cx - rp_out + 2 * ss, cy - rp_out + 2 * ss, cx + rp_out + 2 * ss, cy + rp_out + 2 * ss], fill=(20, 16, 16, 140))
    fd.ellipse([cx - rp_out, cy - rp_out, cx + rp_out, cy + rp_out], fill=(*cream_rgb, 252))
    fd.ellipse([cx - rp_in, cy - rp_in, cx + rp_in, cy + rp_in], fill=(*rosy_rgb, 252))

    dyn_lo = Image.alpha_composite(
        layer_sh.filter(ImageFilter.GaussianBlur(radius=2.0 * ss)),
        layer_fg,
    ).resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)

    # 5. Procedural vector doodle puppy trotting clockwise around the oval rim
    # Starts near 12:30 and completes a lively full lap across the 12.0s year
    pup_theta = -math.pi / 2.0 + 0.25 + (t_sec / 12.0) * (2.0 * math.pi)
    px, py = oval_point(pup_theta, DIAL_RX + 4.0, DIAL_RY + 4.0, wobble=1.0)
    # Tangent vector (dx, dy) along clockwise motion
    tx = -DIAL_RX * math.sin(pup_theta)
    ty = DIAL_RY * math.cos(pup_theta)
    facing_left = tx < 0.0

    # Gentle lively hop perpendicular to oval rim
    hop = abs(math.sin(t_sec * 16.0)) * 5.5
    nx_out = math.cos(pup_theta)
    ny_out = math.sin(pup_theta)
    px += nx_out * hop
    py += ny_out * hop

    puppy_img = draw_doodle_puppy_sprite(t_sec, facing_left, cream_rgb, ink_rgb, rosy_rgb, size_px=84)
    # Slight natural slope tilt (clamped so puppy always stays cute & upright, never upside down)
    slope_deg = math.degrees(math.atan2(ty, abs(tx) + 1e-4))
    tilt_deg = float(np.clip(-slope_deg * 0.42, -24.0, 24.0)) if not facing_left else float(np.clip(slope_deg * 0.42, -24.0, 24.0))
    puppy_rot = puppy_img.rotate(tilt_deg, resample=Image.Resampling.BICUBIC, expand=True)

    # Subtle drop shadow under puppy
    pup_alpha = puppy_rot.split()[3]
    pup_sh = Image.new("RGBA", puppy_rot.size, (22, 18, 18, 0))
    pup_sh.putalpha(pup_alpha.point(lambda v: int(v * 0.35)))
    pup_sh = pup_sh.filter(ImageFilter.GaussianBlur(radius=2.5))

    dx = int(round(px - puppy_rot.width * 0.5))
    dy = int(round(py - puppy_rot.height * 0.5))
    dyn_lo.alpha_composite(pup_sh, dest=(dx + 2, dy + 3))
    dyn_lo.alpha_composite(puppy_rot, dest=(dx, dy))

    return np.asarray(dyn_lo, dtype=np.float32) / 255.0


def build_vignette_mask(w: int, h: int, tint_alpha: float) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = (xx / (w - 1.0) - 0.5) * 2.0
    yn = (yy / (h - 1.0) - 0.5) * 2.0
    r2 = xn * xn + yn * yn
    vig = np.clip(tint_alpha + 0.14 * np.clip(r2 - 0.35, 0.0, 1.5), 0.0, 0.55)
    return vig[..., None]


def sample_monthly_photo(photo_os: Image.Image, local_prog: float) -> np.ndarray:
    ow, oh = photo_os.size
    scale = 1.0 + 0.044 * local_prog
    base_scale = ow / CANVAS_W
    cw = (CANVAS_W / scale) * base_scale
    ch = (CANVAS_H / scale) * base_scale
    x0 = (ow - cw) * 0.5
    y0 = (oh - ch) * 0.5
    cropped = photo_os.crop((x0, y0, x0 + cw, y0 + ch)).resize((CANVAS_W, CANVAS_H), Image.Resampling.BILINEAR)
    return np.asarray(cropped, dtype=np.float32) / 255.0


def make_qa_contact_sheet(frames: list[tuple[int, float, np.ndarray]], out_path: Path) -> None:
    cols, rows = 3, 2
    tile_w, tile_h = 360, 480
    hdr_h = 32
    gap = 10
    sheet_w = cols * tile_w + (cols + 1) * gap
    sheet_h = rows * (tile_h + hdr_h) + (rows + 1) * gap
    sheet = Image.new("RGB", (sheet_w, sheet_h), (16, 16, 20))
    draw = ImageDraw.Draw(sheet)
    label_font, _ = load_font("12", 18)

    for idx, (fidx, tsec, arr) in enumerate(frames[:6]):
        r, c = divmod(idx, cols)
        ox = gap + c * (tile_w + gap)
        oy = gap + r * (tile_h + hdr_h + gap)
        draw.rectangle([ox, oy, ox + tile_w, oy + hdr_h], fill=(28, 28, 36))
        month_no = min(12, fidx // FRAMES_PER_MONTH + 1)
        draw.text((ox + 10, oy + 5), f"M{month_no:02d}  |  f{fidx:03d}  |  t={tsec:.2f}s", font=label_font, fill=(242, 240, 234))
        thumb = Image.fromarray(arr).resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (ox, oy + hdr_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")


def run_render(cfg: dict[str, Any], out_dir: Path) -> dict[str, Any]:
    photos_raw = cfg.get("photos")
    if isinstance(photos_raw, str):
        photos_list = [photos_raw]
    elif isinstance(photos_raw, list) and photos_raw:
        photos_list = [str(p).strip() for p in photos_raw if str(p).strip()]
    else:
        single = cfg.get("photo") or cfg.get("source")
        photos_list = [str(single).strip()] if single else []

    if not photos_list:
        raise RenderError("MISSING_PHOTOS", "At least one photo path is required in `photos`.", "Pass `photos: [\"inputs/m1.jpg\", ...]`.")

    resolved_paths = [resolve_input_path(p, f"photos[{i}]") for i, p in enumerate(photos_list)]
    src_images: list[Image.Image] = []
    for i, p in enumerate(resolved_paths):
        try:
            src_images.append(ImageOps.exif_transpose(Image.open(p)).convert("RGB"))
        except Exception as exc:
            raise RenderError("INVALID_PHOTO", f"Cannot decode photos[{i}]: {exc}", "Provide valid JPG/PNG/WebP images.")

    # Parse signature text
    sig_raw = cfg.get("signature", cfg.get("text", "Twelve Months With You"))
    if isinstance(sig_raw, list):
        signature = str(sig_raw[0]).strip() if sig_raw else "Twelve Months With You"
    else:
        signature = str(sig_raw).strip()

    tint_alpha = float(np.clip(float(cfg.get("tint_alpha", 0.12)), 0.0, 0.40))
    seed = int(cfg.get("seed", 2026))
    cream_rgb = parse_hex_color(cfg.get("dial_color", "#fffdf3"), CREAM_RGB)
    rosy_rgb = parse_hex_color(cfg.get("accent_color", "#f383ed"), ROSY_RGB)
    ink_rgb = parse_hex_color(cfg.get("ink_color", "#2d2727"), INK_RGB)

    # Optional per-photo focuses
    focus_cfg = cfg.get("focus")
    user_focuses: list[tuple[float, float]] = []
    if isinstance(focus_cfg, list) and focus_cfg:
        if isinstance(focus_cfg[0], (int, float)) and len(focus_cfg) >= 2:
            user_focuses = [(float(focus_cfg[0]), float(focus_cfg[1]))]
        elif isinstance(focus_cfg[0], (list, tuple)):
            for f in focus_cfg:
                if isinstance(f, (list, tuple)) and len(f) >= 2:
                    user_focuses.append((float(f[0]), float(f[1])))

    # Prepare 12 oversampled monthly photos (graceful 1..N support:
    # - 12 photos: exact 1-to-1 monthly mapping
    # - <12 photos: cycles smoothly with varied focus & subtle zoom shift so repeats feel distinct
    # - >12 photos: samples evenly from first to last photo so the entire sequence spans 12 months)
    os_w = int(round(CANVAS_W * 1.07))
    os_h = int(round(CANVAS_H * 1.07))
    month_photos: list[Image.Image] = []
    n_src = len(src_images)
    for m in range(MONTHS):
        if n_src > MONTHS:
            src_idx = int(round(m * (n_src - 1) / float(MONTHS - 1)))
            cycle_num = 0
        else:
            src_idx = m % n_src
            cycle_num = m // n_src
        if m < len(user_focuses):
            foc = user_focuses[m]
        elif cycle_num == 0 and src_idx < len(user_focuses):
            foc = user_focuses[src_idx]
        else:
            foc = VARIED_FOCUSES[m % len(VARIED_FOCUSES)]
        zm = 1.0 + 0.14 * min(cycle_num, 2)
        img_crop = cover_crop_image(src_images[src_idx], os_w, os_h, foc, zoom=zm)
        img_crop = ImageEnhance.Contrast(img_crop).enhance(1.03)
        month_photos.append(img_crop)

    static_dial_f, glyph_ok = build_static_dial_overlay(signature, cream_rgb, seed=seed)
    static_a = static_dial_f[..., 3:4]
    static_rgb = static_dial_f[..., :3]
    vig_mask = build_vignette_mask(CANVAS_W, CANVAS_H, tint_alpha)

    # Audio resolution: explicit bgm_path or bundled assets/reference.m4a, else silent MP4 (-an)
    audio_mode = str(cfg.get("audio_mode", "reference")).strip().lower()
    bgm_raw = cfg.get("bgm_path") or cfg.get("audio")
    audio_input_path: Path | None = None
    audio_source = "silent"
    if audio_mode != "mute":
        if bgm_raw:
            audio_input_path = resolve_input_path(str(bgm_raw), "bgm_path")
            audio_source = "custom_bgm"
        else:
            for cand_name in ("reference.m4a", "reference.mp3", "reference.wav"):
                cand = SKILL_ROOT / "assets" / cand_name
                if cand.is_file():
                    audio_input_path = cand
                    audio_source = "reference_bgm"
                    break

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RenderError("FFMPEG_NOT_FOUND", "ffmpeg is not installed in PATH.", "Ensure ffmpeg is available in the sandbox.")

    outputs_dir = out_dir / "outputs"
    work_dir = out_dir / "work"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    mp4_path = outputs_dir / "final.mp4"
    qa_path = work_dir / "qa_keyframes.png"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{CANVAS_W}x{CANVAS_H}",
        "-r",
        str(FPS),
        "-i",
        "pipe:0",
    ]
    if audio_input_path is not None:
        cmd.extend(["-i", str(audio_input_path)])
    cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart"])
    if audio_input_path is not None:
        cmd.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    else:
        cmd.append("-an")
    cmd.append(str(mp4_path))

    # 6 keyframes matching year.jpg cadence (M1, M3, M5, M7, M10, M12)
    qa_indices = {7, 65, 130, 198, 274, 342}
    qa_frames: list[tuple[int, float, np.ndarray]] = []

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
    assert proc.stdin is not None
    try:
        for f_idx in range(TOTAL_FRAMES):
            t_sec = f_idx / FPS
            month_idx = f_idx // FRAMES_PER_MONTH
            local_f = f_idx % FRAMES_PER_MONTH
            local_t = local_f / FPS
            local_prog = local_f / max(1, FRAMES_PER_MONTH - 1)

            bg_f = sample_monthly_photo(month_photos[month_idx], local_prog)
            # Subtle protective dark tint + vignette so creamy dial & puppy read cleanly
            bg_f = bg_f * (1.0 - vig_mask) + 0.04 * vig_mask
            # Composite static dial + numerals + signature
            comp = static_rgb * static_a + bg_f * (1.0 - static_a)
            # Composite dynamic hands + rosy pivot + running puppy
            dyn_f = draw_dynamic_clock_and_puppy(t_sec, month_idx, local_t, cream_rgb, ink_rgb, rosy_rgb)
            da = dyn_f[..., 3:4]
            comp = dyn_f[..., :3] * da + comp * (1.0 - da)

            frame_u8 = np.clip(np.rint(comp * 255.0), 0, 255).astype(np.uint8)
            proc.stdin.write(frame_u8.tobytes())
            if f_idx in qa_indices:
                qa_frames.append((f_idx, t_sec, frame_u8.copy()))

        proc.stdin.close()
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        ret = proc.wait()
        if ret != 0:
            raise RenderError(
                "FFMPEG_ENCODE_FAILED",
                f"ffmpeg exited with status {ret}.",
                "Verify ffmpeg and input audio format.",
                {"stderr": stderr_bytes.decode("utf-8", errors="replace")[:500]},
            )
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise

    qa_frames.sort(key=lambda item: item[0])
    make_qa_contact_sheet(qa_frames, qa_path)

    cwd = Path.cwd().resolve()
    try:
        rel_mp4 = mp4_path.resolve().relative_to(cwd).as_posix()
        rel_qa = qa_path.resolve().relative_to(cwd).as_posix()
    except ValueError:
        rel_mp4 = mp4_path.as_posix()
        rel_qa = qa_path.as_posix()

    return {
        "status": "success",
        "artifact": {
            "type": "video/mp4",
            "relative_path": rel_mp4,
            "width": CANVAS_W,
            "height": CANVAS_H,
            "fps": FPS,
            "frames": TOTAL_FRAMES,
            "duration_sec": round(TOTAL_FRAMES / FPS, 3),
            "has_audio": audio_input_path is not None,
        },
        "qa": {
            "keyframes_relative_path": rel_qa,
        },
        "metadata": {
            "months": MONTHS,
            "photo_count": len(src_images),
            "signature": signature,
            "audio_source": audio_source,
        },
        "checks": {
            "glyph_coverage": "ok" if glyph_ok else "partial",
            "external_network_urls": 0,
        },
        "visual_review": "not_performed",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Twelve Month Pet Clock (year) offline renderer.")
    parser.add_argument("--out", required=True, help="Output directory inside workspace.")
    parser.add_argument("--config-json", dest="config_json", default=None, help="JSON config string.")
    parser.add_argument("--config", dest="config_path", default=None, help="Optional JSON config file or '-' for stdin.")
    args = parser.parse_args()

    try:
        if args.config_json is not None:
            cfg = json.loads(args.config_json)
        elif args.config_path == "-":
            cfg = json.loads(sys.stdin.read())
        elif args.config_path is not None:
            cfg = json.loads(Path(args.config_path).read_text(encoding="utf-8"))
        else:
            raise RenderError("MISSING_CONFIG", "No --config-json provided.", "Pass task parameters via --config-json '<json>'.")
        if not isinstance(cfg, dict):
            raise RenderError("INVALID_CONFIG", "Config root must be a JSON object.", "Pass a JSON object.")

        emit_json(run_render(cfg, Path(args.out)))
        return 0
    except RenderError as err:
        emit_json({"status": "failed", "error": {"code": err.code, "message": err.message, "remedy": err.remedy, "details": err.details}})
        return 1
    except json.JSONDecodeError as exc:
        emit_json({"status": "failed", "error": {"code": "INVALID_JSON", "message": f"Invalid JSON: {exc}", "remedy": "Ensure valid JSON in --config-json.", "details": {}}})
        return 1
    except Exception as exc:
        emit_json({"status": "failed", "error": {"code": "UNEXPECTED_ERROR", "message": str(exc), "remedy": "Check inputs and retry once.", "details": {}}})
        return 1


if __name__ == "__main__":
    sys.exit(main())
