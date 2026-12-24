"""Chroma-key matting & green-spill suppression for hand-painted gouache puppet parts."""
from __future__ import annotations

import cv2
import numpy as np


def chroma_key_frame(bgr: np.ndarray, spill_strength: float = 0.95) -> np.ndarray:
    """Convert BGR frame on studio green screen (even with vignette/floor shadows) to clean BGRA."""
    h, w = bgr.shape[:2]
    b = bgr[:, :, 0].astype(np.float32)
    g = bgr[:, :, 1].astype(np.float32)
    r = bgr[:, :, 2].astype(np.float32)

    rb_max = np.maximum(r, b)
    green_excess = g - rb_max
    g_over_r = g - r

    # Illumination-invariant green detection via CIELAB a* (negative = green, positive = warm/red)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_a = lab[:, :, 1] - 128.0
    lab_b = lab[:, :, 2] - 128.0

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    is_green_hue = (h_ch >= 34) & (h_ch <= 92) & (s_ch >= 22) & (v_ch >= 20)

    # Adaptive border chroma model: learn the actual studio green/floor chromaticity from frame edges
    border_mask = np.zeros((h, w), dtype=bool)
    bw = max(2, min(10, min(h, w) // 40))
    border_mask[:bw, :] = True
    border_mask[-bw:, :] = True
    border_mask[:, :bw] = True
    border_mask[:, -bw:] = True

    # Keep only green-leaning border pixels as samples (ignores corner sparkles/watermarks)
    sample_mask = border_mask & (lab_a < -2.5) & (g_over_r > 4.0)
    if np.any(sample_mask):
        med_a = float(np.median(lab_a[sample_mask]))
        med_b = float(np.median(lab_b[sample_mask]))
        chroma_dist = np.hypot(lab_a - med_a, lab_b - med_b)
        chroma_match = (chroma_dist < 22.0) & (lab_a < -2.5) & (g_over_r > 4.0)
    else:
        chroma_match = np.zeros((h, w), dtype=bool)

    # Exterior background candidates:
    # Cat fur/paws/crown/cape are warm-toned (R >= G, lab_a >= -4).
    # Studio green wall, vignetted corners, and shaded olive-green floor all have G > R and lab_a < -3.
    bg_candidate = (
        ((green_excess > 7.0) & (lab_a < -3.0))
        | ((g_over_r > 9.0) & (g > b + 3.0) & (lab_a < -3.5))
        | (is_green_hue & (green_excess > 4.5) & (lab_a < -3.5))
        | chroma_match
    )

    # Flood-fill exterior background starting from all 4 frame borders so interior pixels stay protected
    num_labels, labels = cv2.connectedComponents(bg_candidate.astype(np.uint8), connectivity=4)
    border_labels = set(
        np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]).tolist()
    )
    border_labels.discard(0)
    if border_labels:
        ext_bg = np.isin(labels, list(border_labels))
    else:
        ext_bg = bg_candidate

    # Keep only the main foreground connected component (cat), deleting corner watermarks & stray specks
    fg_raw = (~ext_bg).astype(np.uint8)
    fg_n, fg_labels, fg_stats, _ = cv2.connectedComponentsWithStats(fg_raw, connectivity=8)
    if fg_n > 1:
        areas = fg_stats[1:, cv2.CC_STAT_AREA]
        main_label = 1 + int(np.argmax(areas))
        main_area = int(areas[main_label - 1])
        keep_mask = fg_labels == main_label
        # Keep any secondary component >= 4% of main area that is NOT touching the outer image border
        for lbl in range(1, fg_n):
            if lbl == main_label:
                continue
            area = int(fg_stats[lbl, cv2.CC_STAT_AREA])
            x0 = int(fg_stats[lbl, cv2.CC_STAT_LEFT])
            y0 = int(fg_stats[lbl, cv2.CC_STAT_TOP])
            x1 = x0 + int(fg_stats[lbl, cv2.CC_STAT_WIDTH])
            y1 = y0 + int(fg_stats[lbl, cv2.CC_STAT_HEIGHT])
            touches_border = (x0 <= 2 or y0 <= 2 or x1 >= w - 2 or y1 >= h - 2)
            if not touches_border and area >= max(300, int(main_area * 0.04)):
                keep_mask |= (fg_labels == lbl)
    else:
        keep_mask = fg_raw.astype(bool)

    ext_bg = ~keep_mask

    # Compute soft alpha ONLY in the narrow 3px boundary fringe immediately around keep_mask
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    eroded = cv2.erode(keep_mask.astype(np.uint8), kernel, iterations=1).astype(bool)
    fringe = keep_mask & (~eroded)

    green_score = np.maximum(green_excess, np.maximum(0.0, -lab_a * 2.0))
    fringe_alpha = 1.0 - np.clip((green_score - 3.0) / 22.0, 0.0, 1.0)

    alpha = np.where(ext_bg, 0.0, np.where(fringe, fringe_alpha, 1.0))

    # Gentle 1px feather on silhouette edge for smooth fur blending on dark & light desktops
    alpha_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    alpha_blur = cv2.GaussianBlur(alpha_u8, (3, 3), 0)
    alpha_u8 = np.where(alpha_u8 == 0, 0, np.where(fringe, np.minimum(alpha_u8, alpha_blur), alpha_u8))

    # Color-preserving green despill (clamps green spill on fur edges without turning edges gray-green)
    neutral_g = 0.55 * r + 0.45 * b
    spill = np.maximum(0.0, g - np.maximum(rb_max, neutral_g))
    edge_band = (alpha_u8 > 0) & (alpha_u8 < 252)
    g_clean = np.where(edge_band, np.minimum(g, neutral_g + 2.0), g - spill * spill_strength)
    # Warm slight compensation on semi-transparent fur edge
    r_clean = np.where(edge_band, np.minimum(255.0, r + spill * 0.10), r)
    b_clean = np.where(edge_band, np.maximum(0.0, b - spill * 0.05), b)

    # Zero RGB on fully transparent pixels for clean WebP compression & zero edge bleed during scaling
    vis = alpha_u8 > 0
    bgra = np.stack(
        [
            np.where(vis, np.clip(b_clean, 0, 255), 0).astype(np.uint8),
            np.where(vis, np.clip(g_clean, 0, 255), 0).astype(np.uint8),
            np.where(vis, np.clip(r_clean, 0, 255), 0).astype(np.uint8),
            alpha_u8,
        ],
        axis=-1,
    )
    return bgra
