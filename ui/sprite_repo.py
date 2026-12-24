from __future__ import annotations

import os
from typing import Dict, List, Tuple

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QImage, QPixmap, QTransform

from core.animation import (
    AnimationManifest,
    compute_hidpi_pixel_size,
    discover_frame_files,
)


class SpriteRepository:
    """Loads & caches High-DPI physical-pixel QPixmaps per (state, target_px, dpr)."""

    FALLBACK_MAP = {
        "sleep": ("pet_purr", "idle"),
        "eat": ("walk", "pet_purr", "idle"),
        "drag": ("idle",),
        "leap": ("walk", "idle"),
        "crouch": ("idle",),
        "paw_swat": ("idle",),
        "pet_purr": ("idle",),
        "walk": ("idle",),
    }

    def __init__(self, assets_dir: str, manifest: AnimationManifest, display_size: int = 180) -> None:
        self.assets_dir = assets_dir
        self.frames_root = os.path.join(assets_dir, "frames")
        self.props_root = os.path.join(assets_dir, "props")
        self.manifest = manifest
        self.display_size = display_size
        self._dpr: float = 1.0
        self._file_map: Dict[str, List[str]] = {}
        self._cache_right: Dict[Tuple[str, int], List[QPixmap]] = {}
        self._cache_left: Dict[Tuple[str, int], List[QPixmap]] = {}
        self._prop_cache: Dict[Tuple[str, int], QPixmap] = {}
        self._scan_files()

    def _scan_files(self) -> None:
        self._file_map.clear()
        for state in self.manifest.clips.keys():
            files = discover_frame_files(self.frames_root, state)
            if not files:
                for ext in (".webp", ".png"):
                    legacy = os.path.join(self.assets_dir, f"{state}{ext}")
                    if os.path.exists(legacy):
                        files = [legacy]
                        break
            if files:
                self._file_map[state] = files

    def set_metrics(self, display_size: int, dpr: float = 1.0) -> None:
        new_size = max(96, min(320, int(display_size)))
        new_dpr = round(max(1.0, min(3.0, float(dpr or 1.0))), 2)
        if new_size != self.display_size or abs(new_dpr - self._dpr) > 0.02:
            self.display_size = new_size
            self._dpr = new_dpr
            self._cache_right.clear()
            self._cache_left.clear()
            self._prop_cache.clear()

    def set_display_size(self, display_size: int) -> None:
        self.set_metrics(display_size, self._dpr)

    def resolve_state_key(self, state: str) -> str:
        if state in self._file_map and self._file_map[state]:
            return state
        for fb in self.FALLBACK_MAP.get(state, ("idle",)):
            if fb in self._file_map and self._file_map[fb]:
                return fb
        if self._file_map:
            return next(iter(self._file_map.keys()))
        return "idle"

    def frame_count(self, state: str) -> int:
        key = self.resolve_state_key(state)
        return max(1, len(self._file_map.get(key, [])))

    def logical_size_for(self, state: str) -> int:
        spec = self.manifest.get_clip(state)
        return max(64, int(round(self.display_size * spec.render_scale)))

    def _physical_size_for(self, state: str) -> int:
        spec = self.manifest.get_clip(state)
        return compute_hidpi_pixel_size(
            display_size=self.display_size,
            render_scale=spec.render_scale,
            dpr=self._dpr,
            max_source_px=max(self.manifest.base_size, 448),
        )

    def _effective_pixmap_dpr(self, state: str, phys_px: int) -> float:
        return phys_px / float(max(1, self.logical_size_for(state)))

    def _load_state_pixmaps(self, key: str, phys_px: int, eff_dpr: float) -> List[QPixmap]:
        cache_key = (key, phys_px)
        if cache_key in self._cache_right:
            return self._cache_right[cache_key]

        pixmaps: List[QPixmap] = []
        target = QSize(phys_px, phys_px)
        for p in self._file_map.get(key, []):
            img = QImage(p)
            if img.isNull():
                continue
            if img.width() != phys_px or img.height() != phys_px:
                img = img.scaled(target, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(eff_dpr)
            pixmaps.append(pm)

        if not pixmaps:
            empty = QPixmap(phys_px, phys_px)
            empty.fill(Qt.GlobalColor.transparent)
            empty.setDevicePixelRatio(eff_dpr)
            pixmaps = [empty]

        self._cache_right[cache_key] = pixmaps
        return pixmaps

    def get_frame(self, state: str, index: int, facing_right: bool = True) -> QPixmap:
        key = self.resolve_state_key(state)
        phys_px = self._physical_size_for(state)
        eff_dpr = self._effective_pixmap_dpr(state, phys_px)
        frames = self._load_state_pixmaps(key, phys_px, eff_dpr)
        idx = max(0, min(index, len(frames) - 1))
        if facing_right:
            return frames[idx]

        cache_key = (key, phys_px)
        if cache_key not in self._cache_left:
            flip_tf = QTransform().scale(-1.0, 1.0)
            flipped: List[QPixmap] = []
            for pm in frames:
                fpm = pm.transformed(flip_tf, Qt.TransformationMode.SmoothTransformation)
                fpm.setDevicePixelRatio(eff_dpr)
                flipped.append(fpm)
            self._cache_left[cache_key] = flipped
        return self._cache_left[cache_key][idx]

    def get_prop_pixmap(self, name: str, logical_px: int = 44) -> QPixmap:
        phys_px = max(24, int(round(logical_px * self._dpr)))
        cache_key = (name, phys_px)
        if cache_key in self._prop_cache:
            return self._prop_cache[cache_key]

        pm = QPixmap()
        for ext in (".webp", ".png"):
            p = os.path.join(self.props_root, f"{name}{ext}")
            if os.path.exists(p):
                img = QImage(p)
                if not img.isNull():
                    img = img.scaled(
                        QSize(phys_px, phys_px),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    pm = QPixmap.fromImage(img)
                    pm.setDevicePixelRatio(phys_px / float(max(1, logical_px)))
                    break
        self._prop_cache[cache_key] = pm
        return pm

    def build_tray_icon(self) -> QIcon:
        # Prefer multi-res royal king_cat.ico (head + crown), falling back to head portrait or sleep frame
        ico_path = os.path.join(self.assets_dir, "king_cat.ico")
        if os.path.exists(ico_path):
            icon = QIcon(ico_path)
            if not icon.isNull():
                return icon
        for ext in (".webp", ".png"):
            head_path = os.path.join(self.assets_dir, "parts", f"head_alert{ext}")
            if os.path.exists(head_path):
                img = QImage(head_path)
                if not img.isNull():
                    return QIcon(QPixmap.fromImage(img.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)))
        pm = self.get_frame("sleep", 0, facing_right=True)
        if not pm.isNull():
            return QIcon(pm.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        return QIcon()
