"""Extract clean transparent 2D skeletal puppet parts from green-screen gouache sheets.

Standing/walking limbs and tail stay 100% opaque (zero smoky alpha-fade ghosting) and tuck
behind the natural uncut fluffy torso so every joint is concealed cleanly by painted fur.

Usage:
    python tools/build_rig_parts.py --body-sheet raw_parts/body.png --head-sheet raw_parts/heads.png --leg-sheet raw_parts/legs.png --output assets/parts
"""
from __future__ import annotations

import argparse
import os
from typing import Dict, Sequence

import cv2
import numpy as np

from tools.chroma_key import chroma_key_frame


def _tight_crop_bgra(bgra: np.ndarray, pad: int = 4, max_part_px: int = 256) -> np.ndarray:
    """Crop tightly around alpha > 16 with tiny anti-alias padding and crisp area downscale."""
    ys, xs = np.where(bgra[:, :, 3] > 16)
    if xs.size == 0:
        return np.zeros((32, 32, 4), dtype=np.uint8)

    h, w = bgra.shape[:2]
    x1 = max(0, int(xs.min()) - pad)
    x2 = min(w - 1, int(xs.max()) + pad)
    y1 = max(0, int(ys.min()) - pad)
    y2 = min(h - 1, int(ys.max()) + pad)
    crop = bgra[y1 : y2 + 1, x1 : x2 + 1]

    ch, cw = crop.shape[:2]
    longest = max(ch, cw)
    if max_part_px > 0 and longest > max_part_px:
        scale = max_part_px / float(longest)
        nw = max(1, int(round(cw * scale)))
        nh = max(1, int(round(ch * scale)))
        f = crop.astype(np.float32)
        a = f[:, :, 3:4] / 255.0
        premul = np.concatenate([f[:, :, :3] * a, f[:, :, 3:4]], axis=-1)
        down = cv2.resize(premul, (nw, nh), interpolation=cv2.INTER_AREA)
        da = np.clip(down[:, :, 3:4], 0.0, 255.0)
        safe_a = np.where(da > 1.0, da / 255.0, 1.0)
        rgb = np.where(da > 1.0, down[:, :, :3] / safe_a, 0.0)
        crop = np.round(np.concatenate([np.clip(rgb, 0.0, 255.0), da], axis=-1)).astype(np.uint8)
    return crop


def extract_grid_parts(
    sheet_bgr: np.ndarray,
    names: Sequence[str],
    rows: int = 2,
    cols: int = 2,
    max_part_px: int = 256,
) -> Dict[str, np.ndarray]:
    """Chroma-key a clean rows x cols green-screen part sheet and return tight-cropped BGRA parts."""
    h, w = sheet_bgr.shape[:2]
    if max(h, w) > 1024:
        scale = 1024.0 / float(max(h, w))
        sheet_bgr = cv2.resize(
            sheet_bgr,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
        h, w = sheet_bgr.shape[:2]

    keyed = chroma_key_frame(sheet_bgr)
    cell_h = h // rows
    cell_w = w // cols

    results: Dict[str, np.ndarray] = {}
    idx = 0
    for r in range(rows):
        for c in range(cols):
            if idx >= len(names):
                break
            cell = keyed[r * cell_h : (r + 1) * cell_h, c * cell_w : (c + 1) * cell_w]
            results[names[idx]] = _tight_crop_bgra(cell, pad=4, max_part_px=max_part_px)
            idx += 1
    return results


def make_shaded_far_part(bgra: np.ndarray, brightness: float = 0.84) -> np.ndarray:
    """Create a subtly deeper-toned far-side limb for convincing 2.5D depth separation."""
    out = bgra.copy().astype(np.float32)
    out[:, :, 0] = np.clip(out[:, :, 0] * (brightness * 0.96), 0.0, 255.0)
    out[:, :, 1] = np.clip(out[:, :, 1] * (brightness * 0.98), 0.0, 255.0)
    out[:, :, 2] = np.clip(out[:, :, 2] * brightness, 0.0, 255.0)
    return np.round(out).astype(np.uint8)


def _smoothstep(t: np.ndarray) -> np.ndarray:
    u = np.clip(t, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def trim_cape_underside(cape_bgra: np.ndarray) -> np.ndarray:
    """Trim the hollow dark hanging inner curtain below the diagonal gold-trimmed hem of cape.webp."""
    h, w = cape_bgra.shape[:2]
    ctrl_x = np.array([0, 35, 62, 82, 106, 132, 158, 184, 206, 224, 240], dtype=np.float32) * (w / 240.0)
    ctrl_y = np.array([185, 182, 174, 154, 134, 114, 96, 80, 72, 66, 60], dtype=np.float32) * (h / 190.0)
    cut_y = np.interp(np.arange(w, dtype=np.float32), ctrl_x, ctrl_y)
    yg = np.mgrid[0:h, 0:w][0].astype(np.float32)
    keep = np.clip(1.0 - (yg - cut_y[None, :]) / 4.0, 0.0, 1.0)
    out = cape_bgra.copy()
    out[:, :, 3] = np.round(out[:, :, 3].astype(np.float32) * keep).astype(np.uint8)
    return _tight_crop_bgra(out, pad=3, max_part_px=max(w, h))


def feather_paw_swat_base(bgra: np.ndarray) -> np.ndarray:
    """Softly blend only the inner shoulder root of paw_swat (inside the torso overlap) so the raised arm melts into the chest."""
    h, w = bgra.shape[:2]
    yg, xg = np.mgrid[0:h, 0:w].astype(np.float32)
    xn = xg / float(max(1, w - 1))
    yn = yg / float(max(1, h - 1))
    arm_proj = xn * 0.88 + (1.0 - yn) * 0.30
    ramp = _smoothstep((arm_proj - 0.12) / 0.20)
    out = bgra.copy()
    out[:, :, 3] = np.round(out[:, :, 3].astype(np.float32) * ramp).astype(np.uint8)
    return out


def smooth_oval_torso_nub(torso_bgra: np.ndarray) -> np.ndarray:
    """Gently round away the tiny 5px flat orange stub under x=46%..68% of the oval torso."""
    h, w = torso_bgra.shape[:2]
    # Only touch the tiny extra dip below y=128 (0.941*h) across x=0.45..0.70, preserving natural curved belly!
    ctrl_x = np.array([0.0, 0.44, 0.56, 0.70, 1.0], dtype=np.float32) * w
    ctrl_y = np.array([1.0, 0.955, 0.935, 0.945, 1.0], dtype=np.float32) * h
    limit_y = np.interp(np.arange(w, dtype=np.float32), ctrl_x, ctrl_y)
    yg = np.mgrid[0:h, 0:w][0].astype(np.float32)
    keep = np.clip(1.0 - (yg - limit_y[None, :]) / 4.0, 0.0, 1.0)
    out = torso_bgra.copy()
    out[:, :, 3] = np.round(out[:, :, 3].astype(np.float32) * _smoothstep(keep)).astype(np.uint8)
    return out


def extract_single_part(img_bgr: np.ndarray, max_part_px: int = 240, gain_rgb: float = 1.0) -> np.ndarray:
    """Chroma-key a single isolated green-screen part image and optionally match warm brightness."""
    h, w = img_bgr.shape[:2]
    if max(h, w) > 1024:
        scale = 1024.0 / float(max(h, w))
        img_bgr = cv2.resize(
            img_bgr,
            (int(round(w * scale)), int(round(h * scale))),
            interpolation=cv2.INTER_AREA,
        )
    keyed = chroma_key_frame(img_bgr)
    cropped = _tight_crop_bgra(keyed, pad=4, max_part_px=max_part_px)
    if abs(gain_rgb - 1.0) > 0.001:
        f = cropped.astype(np.float32)
        f[:, :, :3] = np.clip(f[:, :, :3] * float(gain_rgb), 0.0, 255.0)
        cropped = np.round(f).astype(np.uint8)
    return cropped


def build_rig_parts_from_sheets(
    body_sheet_path: str,
    head_sheet_path: str,
    leg_sheet_path: str,
    output_dir: str,
    max_part_px: int = 240,
    torso_image_path: str | None = None,
) -> Dict[str, tuple[int, int]]:
    os.makedirs(output_dir, exist_ok=True)
    parts: Dict[str, np.ndarray] = {}

    body_bgr = cv2.imread(body_sheet_path, cv2.IMREAD_COLOR)
    head_bgr = cv2.imread(head_sheet_path, cv2.IMREAD_COLOR)
    leg_bgr = cv2.imread(leg_sheet_path, cv2.IMREAD_COLOR)
    if body_bgr is None or head_bgr is None or leg_bgr is None:
        raise FileNotFoundError("Missing one or more input green-screen part sheets")

    parts.update(extract_grid_parts(body_bgr, ("torso", "cape", "tail", "crown"), 2, 2, max_part_px=max_part_px))
    parts.update(extract_grid_parts(head_bgr, ("head_alert", "head_purr", "head_curious", "head_eat"), 2, 2, max_part_px=max_part_px))
    parts.update(extract_grid_parts(leg_bgr, ("front_leg", "hind_leg", "paw_swat", "far_hind_leg"), 2, 2, max_part_px=max_part_px))

    # Keep torso naturally uncut & standing limbs/tail 100% opaque so limbs tuck cleanly behind fluffy torso fur
    if torso_image_path and os.path.exists(torso_image_path):
        t_bgr = cv2.imread(torso_image_path, cv2.IMREAD_COLOR)
        if t_bgr is not None:
            parts["torso"] = smooth_oval_torso_nub(extract_single_part(t_bgr, max_part_px=max_part_px, gain_rgb=1.045))
    parts["cape"] = trim_cape_underside(parts["cape"])
    parts["far_front_leg"] = make_shaded_far_part(parts["front_leg"], brightness=0.82)
    parts["paw_swat"] = feather_paw_swat_base(parts["paw_swat"])

    enc = [int(cv2.IMWRITE_WEBP_QUALITY), 92]
    dims: Dict[str, tuple[int, int]] = {}
    for name, bgra in parts.items():
        out_path = os.path.join(output_dir, f"{name}.webp")
        cv2.imwrite(out_path, bgra, enc)
        dims[name] = (int(bgra.shape[1]), int(bgra.shape[0]))
    return dims


def main() -> None:
    parser = argparse.ArgumentParser(description="切割国王小猫 2D 骨骼分件透明贴图")
    parser.add_argument("--body-sheet", required=True)
    parser.add_argument("--head-sheet", required=True)
    parser.add_argument("--leg-sheet", required=True)
    parser.add_argument("--output", default="assets/parts")
    parser.add_argument("--torso-image", default=None)
    parser.add_argument("--max-px", type=int, default=240)
    args = parser.parse_args()

    dims = build_rig_parts_from_sheets(args.body_sheet, args.head_sheet, args.leg_sheet, args.output, args.max_px, args.torso_image)
    for name, (w, h) in sorted(dims.items()):
        print(f"[OK] {name:16s}: {w:3d}x{h:3d} -> {os.path.join(args.output, name + '.webp')}")


if __name__ == "__main__":
    main()
