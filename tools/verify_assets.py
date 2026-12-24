"""Validate animation frame assets, alpha transparency, residual background leaks, and total size budget.

Usage:
    python tools/verify_assets.py --assets assets --states idle --max-mb 12
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Tuple

import numpy as np


def _load_rgba_array(path: str) -> Tuple[np.ndarray, bool]:
    """Load image as RGBA uint8 numpy array and report whether source had an alpha channel."""
    try:
        import cv2
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            raise RuntimeError(f"无法读取图像: {path}")
        has_alpha = (img.ndim == 3 and img.shape[2] == 4)
        if has_alpha:
            rgba = cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)
        else:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            rgba = np.dstack([rgb, np.full(rgb.shape[:2], 255, dtype=np.uint8)])
        return rgba, has_alpha
    except ImportError:
        pass

    try:
        from PIL import Image
        with Image.open(path) as im:
            has_alpha = im.mode in ("RGBA", "LA", "PA") or ("transparency" in im.info)
            rgba = np.array(im.convert("RGBA"), dtype=np.uint8)
            return rgba, has_alpha
    except ImportError as exc:
        raise RuntimeError("verify_assets.py 需要安装 opencv-python 或 Pillow 之一") from exc


def directory_size_bytes(root: str) -> int:
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for fn in filenames:
            total += os.path.getsize(os.path.join(dirpath, fn))
    return total


def _check_frame_cleanliness(sp: str, expected_size: int) -> List[str]:
    errs: List[str] = []
    rgba, has_alpha = _load_rgba_array(sp)
    h, w = rgba.shape[:2]
    if (w, h) != (expected_size, expected_size):
        errs.append(f"{sp} 尺寸不匹配: {w}x{h} != {expected_size}x{expected_size}")
        return errs
    if not has_alpha:
        errs.append(f"{sp} 缺少 Alpha 透明通道")
        return errs

    alpha = rgba[:, :, 3]
    corners = [int(alpha[0, 0]), int(alpha[0, w - 1]), int(alpha[h - 1, 0]), int(alpha[h - 1, w - 1])]
    if max(corners) > 16:
        errs.append(f"{sp} 四角存在非透明像素 (alpha={corners})，疑似绿幕未去干净")

    ys, xs = np.where(alpha > 20)
    if xs.size == 0:
        errs.append(f"{sp} 整帧全透明，未检测到主体")
        return errs

    x1, x2 = int(xs.min()), int(xs.max())
    y1, y2 = int(ys.min()), int(ys.max())
    bw = x2 - x1 + 1
    bh = y2 - y1 + 1

    # Check 1: Unkeyed flat floor bar (bottom 3 rows of bbox almost solidly opaque across wide frame)
    bottom_band = alpha[max(y1, y2 - 2) : y2 + 1, x1 : x2 + 1]
    bottom_fill = float(np.mean(bottom_band > 128))
    if bottom_fill > 0.80 and bw >= int(expected_size * 0.78):
        errs.append(
            f"{sp} 检测到疑似未去干净的底部背景/地面条带 (底边不透明占比={bottom_fill:.0%}, 宽={bw}px)"
        )

    # Check 2: Residual green/gray-green background pixels on content bbox perimeter (6px rim)
    box_rgba = rgba[y1 : y2 + 1, x1 : x2 + 1]
    rim_mask = np.zeros((bh, bw), dtype=bool)
    rim_w = min(6, bh // 4, bw // 4)
    if rim_w > 0:
        rim_mask[:rim_w, :] = True
        rim_mask[-rim_w:, :] = True
        rim_mask[:, :rim_w] = True
        rim_mask[:, -rim_w:] = True
        rim_vis = rim_mask & (box_rgba[:, :, 3] > 128)
        if np.any(rim_vis):
            r = box_rgba[:, :, 0][rim_vis].astype(np.int16)
            g = box_rgba[:, :, 1][rim_vis].astype(np.int16)
            b = box_rgba[:, :, 2][rim_vis].astype(np.int16)
            greenish = (g - r > 6) & (g - b > 4)
            ratio = float(np.mean(greenish))
            if ratio > 0.08:
                errs.append(
                    f"{sp} 内容外沿检测到残留灰绿/绿幕背景像素 (占比={ratio:.0%})"
                )

    return errs


def verify(assets_dir: str, states: List[str], max_mb: float, min_frames: int = 16) -> List[str]:
    errors: List[str] = []
    manifest_path = os.path.join(assets_dir, "manifest.json")
    if not os.path.exists(manifest_path):
        errors.append(f"缺少 manifest.json: {manifest_path}")
        return errors

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)
    except Exception as exc:
        errors.append(f"manifest.json 解析失败: {exc}")
        return errors

    expected_size = int(manifest.get("base_size", 320))
    clips = manifest.get("clips", {})

    frames_root = os.path.join(assets_dir, "frames")
    for state in states:
        if state not in clips:
            errors.append(f"manifest.json 缺少状态配置: {state}")
        state_dir = os.path.join(frames_root, state)
        if not os.path.isdir(state_dir):
            errors.append(f"缺少状态帧目录: {state_dir}")
            continue
        files = sorted(
            os.path.join(state_dir, fn)
            for fn in os.listdir(state_dir)
            if os.path.splitext(fn)[1].lower() in (".webp", ".png")
        )
        if len(files) < min_frames:
            errors.append(f"{state} 帧数不足: 实际 {len(files)} 帧，要求 >= {min_frames} 帧")
            continue

        sample_paths = [files[0], files[len(files) // 2], files[-1]]
        for sp in sample_paths:
            errors.extend(_check_frame_cleanliness(sp, expected_size))

    size_mb = directory_size_bytes(assets_dir) / (1024.0 * 1024.0)
    if size_mb > max_mb:
        errors.append(f"资产包体积超标: {size_mb:.2f} MB > {max_mb:.2f} MB")
    else:
        print(f"[INFO] 资产总大小: {size_mb:.2f} MB (预算上限 {max_mb:.2f} MB)")

    return errors


def _ensure_utf8_stdio() -> None:
    """Ensure stdout/stderr never fail with UnicodeEncodeError on English Windows (cp1252) runners."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> None:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="校验动画帧资产完整性与体积预算")
    parser.add_argument("--assets", default="assets", help="assets 目录路径")
    parser.add_argument("--states", nargs="+", default=["idle", "walk", "pet_purr", "paw_swat"], help="要校验的状态名")
    parser.add_argument("--max-mb", type=float, default=40.0, help="允许的最大资产包体积 (MB)")
    parser.add_argument("--min-frames", type=int, default=16, help="每个连续动画最少帧数")
    args = parser.parse_args()

    errors = verify(args.assets, args.states, args.max_mb, args.min_frames)
    if errors:
        print("[FAILED] 资产校验未通过:")
        for err in errors:
            print("  -", err)
        raise SystemExit(1)
    print(f"[PASSED] 全部 {len(args.states)} 个状态校验通过: {', '.join(args.states)}")


if __name__ == "__main__":
    main()
