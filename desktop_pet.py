"""King Cat Desktop Pet — Minimal & Refined Gouache Skeletal Companion (v8)."""
from __future__ import annotations

import faulthandler
import math
import os
import sys
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPoint, QPointF, QRect, Qt, QTimer
from PyQt6.QtGui import QCursor, QGuiApplication, QImage, QPainter
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from core.animation import ClipPlayer, compute_walk_speed, load_manifest
from core.audio import PurrAudioController, SfxAudioController
from core.behavior import BehaviorConfig, CatBehavior, RectBox, classify_cursor_zone
from core.physics import PetPhysicsState, step_airborne_motion, step_ground_walk
from core.rig import CatRig, RigPose, compute_rig_repaint_interval, compute_skeletal_walk_speed
from core.settings import (
    PetSettings,
    SingleInstanceGuard,
    clamp_restored_position,
    get_autostart_enabled,
    load_settings,
    save_settings,
    set_autostart_enabled,
)
from core.window_tracker import (
    Win32WindowTracker,
    WindowSurface,
    compute_perch_walk_bounds,
    select_perch_surface,
)
from ui.overlay_manager import PetOverlayManager
from ui.renderer import draw_contact_shadow, paint_sprite_frame, render_state_layer
from ui.rig_renderer import SkeletalPartRepository, paint_skeletal_frame, render_rig_snapshot
from ui.sprite_repo import SpriteRepository
from ui.tray_menu import build_pet_menu


def resource_path(relative_path: str) -> str:
    """Resolve asset paths seamlessly for both dev execution and PyInstaller --onefile."""
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_dir, relative_path)


class KingCatPet(QWidget):
    """Frameless, focus-free, real-time 2D skeletal gouache desktop cat companion."""

    SHADOW_PAD_BOTTOM = 16
    SHADOW_PAD_SIDE = 14
    TICK_MS = 20          # 50 Hz active loop (throttles to 25 Hz during calm idle)
    TRANSITION_SEC = 0.19 # Smooth cross-dissolve into/out of curled sleep

    def __init__(self) -> None:
        super().__init__()
        self.settings: PetSettings = load_settings()
        self.assets_dir = resource_path("assets")
        self.manifest = load_manifest(os.path.join(self.assets_dir, "manifest.json"))

        self.display_size = self.settings.display_size
        self.sprites = SpriteRepository(self.assets_dir, self.manifest, display_size=self.display_size)
        self.rig_parts = SkeletalPartRepository(os.path.join(self.assets_dir, "parts"))
        self.rig = CatRig()
        self._rig_pose: Optional[RigPose] = None

        self.behavior = CatBehavior(BehaviorConfig(circadian_enabled=True))
        audio_dir = os.path.join(self.assets_dir, "audio")
        self.audio = PurrAudioController.from_wav(os.path.join(audio_dir, "purr_loop.wav"))
        self.sfx = SfxAudioController.from_audio_dir(audio_dir)
        self.audio.set_muted(self.settings.muted)
        self.sfx.set_muted(self.settings.muted)
        self.tracker = Win32WindowTracker()

        self.window_perch_enabled = self.settings.window_perch_enabled
        self.click_through = self.settings.click_through
        self.auto_hide_fullscreen = self.settings.auto_hide_fullscreen
        self.autostart_enabled = get_autostart_enabled()

        self._user_hidden = self._fullscreen_hidden = False
        self._last_fullscreen_check = 0.0
        self._rig_repaint_accum = 0.0

        self.overlays = PetOverlayManager()
        self.phys = PetPhysicsState()

        self._active_state = self.behavior.state
        self.player = ClipPlayer(self.manifest.get_clip(self._active_state), self.sprites.frame_count(self._active_state))
        self._prev_snapshot: Optional[QImage] = None
        self._transition_elapsed: float = self.TRANSITION_SEC

        self._cached_surfaces: List[WindowSurface] = []
        self._last_surface_scan = 0.0

        self._press_active = self._dragging = False
        self._press_global_pos = self._drag_offset = self._last_drag_pos = QPointF(0.0, 0.0)
        self._last_drag_time = 0.0
        self._last_cursor_pos: Optional[QPoint] = None
        self._smooth_cursor_speed = self._cursor_rel_x = self._cursor_rel_y = 0.0
        self._cursor_active = False

        self._last_settings_autosave = time.perf_counter()
        self._last_tooltip_text = ""
        self._last_render_sig: Optional[Tuple] = None
        self._last_tick = time.perf_counter()

        self._configure_window()
        self.sprites.set_metrics(self.display_size, self._dpr())
        self.rig_parts.set_metrics(self.display_size, self._dpr())
        self._place_initial_position()
        self._setup_tray()
        self._rig_pose = self.rig.update(0.0, state=self._active_state, direction=self.behavior.direction)

        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start(self.TICK_MS)

    def _use_skeletal_rig(self, state: Optional[str] = None) -> bool:
        return self.rig_parts.is_available and (state or self._active_state) != "sleep"

    def _configure_window(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus
        if self.click_through and sys.platform != "win32":
            flags |= Qt.WindowType.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.click_through)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self._apply_widget_size()

    def _apply_widget_size(self) -> None:
        self.setFixedSize(
            int(round(self.display_size * 1.16)) + self.SHADOW_PAD_SIDE * 2,
            int(round(self.display_size * 1.06)) + self.SHADOW_PAD_BOTTOM,
        )

    def _current_screen(self):
        pt = QPoint(int(round(self.phys.pos_x + self.width() * 0.5)), int(round(self.phys.pos_y + self.height() * 0.5)))
        return QGuiApplication.screenAt(pt) or self.screen() or QApplication.primaryScreen()

    def _screen_avail(self) -> QRect:
        scr = self._current_screen()
        return scr.availableGeometry() if scr else QRect(0, 0, 1920, 1040)

    def _screen_full_box(self) -> RectBox:
        scr = self._current_screen()
        g = scr.geometry() if scr else QRect(0, 0, 1920, 1080)
        return RectBox(float(g.left()), float(g.top()), float(g.width()), float(g.height()))

    def _screen_box(self) -> RectBox:
        a = self._screen_avail()
        return RectBox(float(a.left()), float(a.top()), float(a.width()), float(a.height()))

    def _foot_anchor_y(self) -> float:
        return float(self.height() - self.SHADOW_PAD_BOTTOM)

    def _floor_widget_y(self) -> float:
        return float(self._screen_avail().bottom()) - self._foot_anchor_y()

    def _place_initial_position(self, use_saved: bool = True) -> None:
        avail, floor_y = self._screen_avail(), self._floor_widget_y()
        if use_saved and self.settings.last_x is not None and self.settings.last_y is not None:
            rx, _ry = clamp_restored_position(
                self.settings.last_x, self.settings.last_y, self.width(), self.height(),
                avail.left(), avail.top(), avail.right(), avail.bottom(),
            )
            self.phys.pos_x, self.phys.pos_y = rx, floor_y
        else:
            self.phys.pos_x, self.phys.pos_y = float(avail.right() - self.width() - 36), floor_y
        self.phys.on_ground = True
        self.phys.perched_hwnd = self.phys.perched_surface = None
        self.move(int(round(self.phys.pos_x)), int(round(self.phys.pos_y)))

    def _own_hwnd(self) -> int:
        try:
            return int(self.winId())
        except Exception:
            return 0

    def _dpr(self) -> float:
        try:
            scr = self._current_screen()
            return float(scr.devicePixelRatio()) if scr else (float(self.devicePixelRatioF()) or 1.0)
        except Exception:
            return 1.0

    def _persist_settings(self) -> None:
        s = self.settings
        s.display_size = self.display_size
        s.muted = self.audio.muted
        s.window_perch_enabled = self.window_perch_enabled
        s.click_through = self.click_through
        s.auto_hide_fullscreen = self.auto_hide_fullscreen
        s.last_x = int(round(self.phys.pos_x))
        s.last_y = int(round(self.phys.pos_y))
        save_settings(s)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        icon = self.sprites.build_tray_icon()
        if not icon.isNull():
            self.tray.setIcon(icon)
        self._refresh_tray_tooltip()
        self.tray.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self.tray.show()

    def _refresh_tray_tooltip(self) -> None:
        tip = f"国王小猫 · {self.behavior.mood_summary}"
        if tip != self._last_tooltip_text and hasattr(self, "tray"):
            self._last_tooltip_text = tip
            self.tray.setToolTip(tip)

    def _build_menu(self) -> QMenu:
        return build_pet_menu(
            mood_summary=self.behavior.mood_summary,
            is_sleeping=(self.behavior.state == "sleep"),
            yarn_active=self.overlays.yarn_active,
            click_through=self.click_through,
            auto_hide_fullscreen=self.auto_hide_fullscreen,
            autostart_enabled=self.autostart_enabled,
            muted=self.audio.muted,
            window_perch_enabled=self.window_perch_enabled,
            display_size=self.display_size,
            is_visible=(not self._user_hidden),
            on_feed=self._feed_dried_fish,
            on_toggle_yarn=self._toggle_yarn_ball,
            on_toggle_sleep=self._toggle_sleep,
            on_toggle_click_through=self._toggle_click_through,
            on_toggle_mute=self._toggle_mute,
            on_toggle_perch=self._toggle_perch,
            on_toggle_fullscreen_hide=self._toggle_fullscreen_hide,
            on_toggle_autostart=self._toggle_autostart,
            on_set_size=self._set_display_size,
            on_return_corner=self._return_to_corner,
            on_toggle_visibility=self._toggle_visibility,
            on_quit=self._quit_app,
        )

    def _rebuild_tray_menu(self) -> None:
        self._tray_menu = self._build_menu()
        self.tray.setContextMenu(self._tray_menu)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._toggle_visibility()

    def _ensure_visible_for_action(self) -> None:
        if not self.isVisible() and not self._fullscreen_hidden:
            self._user_hidden = False
            self.show()

    def _feed_dried_fish(self) -> None:
        self._ensure_visible_for_action()
        self.overlays.spawn_fish(
            self.behavior, cat_cx=self.phys.pos_x + self.width() * 0.5, win_w=self.width(),
            avail=self._screen_avail(), on_ground=self.phys.on_ground,
            perched_surface=self.phys.perched_surface, fish_pixmap=self.sprites.get_prop_pixmap("dried_fish", 44),
        )
        self._sync_clip_player()
        self._rebuild_tray_menu()

    def _toggle_yarn_ball(self) -> None:
        if self.overlays.yarn_active:
            self.overlays.dismiss_yarn(self.behavior)
        else:
            self._ensure_visible_for_action()
            self.overlays.spawn_yarn(
                self.behavior, cat_cx=self.phys.pos_x + self.width() * 0.5,
                avail=self._screen_avail(), on_ground=self.phys.on_ground, perched_surface=self.phys.perched_surface,
            )
            self.sfx.play("chirp")
        self._rebuild_tray_menu()

    def _toggle_sleep(self) -> None:
        if self.behavior.state == "sleep":
            self.behavior.wake_up()
        else:
            self.overlays.dismiss_yarn(self.behavior)
            self.overlays.hide_all()
            self.behavior.fish_target_x = None
            self.behavior.idle_sec = self.behavior.cfg.sleep_after_sec + 1.0
            self.behavior.state = "sleep"
        self._sync_clip_player()
        self._last_render_sig = None
        self.update()
        self._rebuild_tray_menu()

    def _apply_click_through(self) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.click_through)
        if sys.platform == "win32":
            self.tracker.set_click_through(self._own_hwnd(), self.click_through)
        else:
            was_vis = self.isVisible()
            flags = self.windowFlags()
            flags = (flags | Qt.WindowType.WindowTransparentForInput) if self.click_through else (flags & ~Qt.WindowType.WindowTransparentForInput)
            self.setWindowFlags(flags)
            if was_vis:
                self.show()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if sys.platform == "win32":
            self._apply_click_through()

    def _toggle_click_through(self) -> None:
        self.click_through = not self.click_through
        self._apply_click_through()
        self._persist_settings()
        self._rebuild_tray_menu()

    def _toggle_fullscreen_hide(self) -> None:
        self.auto_hide_fullscreen = not self.auto_hide_fullscreen
        if not self.auto_hide_fullscreen and self._fullscreen_hidden:
            self._fullscreen_hidden = False
            if not self._user_hidden:
                self.show()
        self._persist_settings()
        self._rebuild_tray_menu()

    def _toggle_autostart(self) -> None:
        target = not self.autostart_enabled
        if set_autostart_enabled(target):
            self.autostart_enabled = target
        self._rebuild_tray_menu()

    def _toggle_mute(self) -> None:
        self.audio.toggle_mute()
        self.sfx.set_muted(self.audio.muted)
        self._persist_settings()
        self._rebuild_tray_menu()

    def _toggle_perch(self) -> None:
        self.window_perch_enabled = not self.window_perch_enabled
        if not self.window_perch_enabled and self.phys.perched_hwnd is not None:
            self.phys.perched_hwnd = self.phys.perched_surface = None
            self.phys.on_ground = False
            self.behavior.release_drag(thrown=True)
        self._persist_settings()
        self._rebuild_tray_menu()

    def _set_display_size(self, new_size: int) -> None:
        old_foot, old_cx = self.phys.pos_y + self._foot_anchor_y(), self.phys.pos_x + self.width() * 0.5
        self.display_size = new_size
        self.sprites.set_metrics(new_size, self._dpr())
        self.rig_parts.set_metrics(new_size, self._dpr())
        self._prev_snapshot, self._transition_elapsed = None, self.TRANSITION_SEC
        self._apply_widget_size()
        self.phys.pos_x, self.phys.pos_y = old_cx - self.width() * 0.5, old_foot - self._foot_anchor_y()
        self._clamp_to_screen()
        self.move(int(round(self.phys.pos_x)), int(round(self.phys.pos_y)))
        self._last_render_sig = None
        self.update()
        self._persist_settings()
        self._rebuild_tray_menu()

    def _return_to_corner(self) -> None:
        self.behavior.wake_up()
        self.behavior.fish_target_x = None
        self.overlays.dismiss_yarn(self.behavior)
        self.overlays.fish.hide()
        self.behavior.state = "idle"
        self.phys.vel_x = self.phys.vel_y = 0.0
        self._place_initial_position(use_saved=False)
        self._user_hidden = False
        if not self._fullscreen_hidden:
            self.show()
        self._last_render_sig = None
        self.update()
        self._rebuild_tray_menu()

    def _toggle_visibility(self) -> None:
        if not self._user_hidden:
            self._user_hidden = True
            self.audio.set_active(False)
            self.audio.update(1.0)
            self.overlays.hide_all()
            self.hide()
        else:
            self._user_hidden = False
            if not self._fullscreen_hidden:
                self.show()
                self._last_render_sig = None
                self.update()
        self._rebuild_tray_menu()

    def _quit_app(self) -> None:
        self._timer.stop()
        self.audio.set_muted(True)
        self.sfx.set_muted(True)
        self._persist_settings()
        self.overlays.close_all()
        self.tray.hide()
        QApplication.quit()

    def _facing_right_for_state(self, state: str) -> bool:
        return True if not self.manifest.get_clip(state).allow_flip else (self.behavior.direction >= 0)

    def _rig_origin(self) -> Tuple[float, float]:
        return (self.width() - self.display_size) * 0.5, self._foot_anchor_y() - self.display_size * 0.96

    def _sync_clip_player(self) -> None:
        if self.behavior.state == self._active_state:
            return
        old_sk, new_sk = self._use_skeletal_rig(self._active_state), self._use_skeletal_rig(self.behavior.state)
        if not (old_sk and new_sk):
            if old_sk and self._rig_pose is not None:
                ox, oy = self._rig_origin()
                self._prev_snapshot = render_rig_snapshot(
                    self._rig_pose, self.rig_parts, origin_x=ox, origin_y=oy,
                    display_size=self.display_size, widget_w=self.width(), widget_h=self.height(), dpr=self._dpr(),
                )
            else:
                self._prev_snapshot = render_state_layer(
                    self._active_state, self.player.current_blend(), self._facing_right_for_state(self._active_state),
                    sprites=self.sprites, manifest=self.manifest, widget_w=self.width(), widget_h=self.height(),
                    shadow_pad_bottom=self.SHADOW_PAD_BOTTOM, foot_anchor_y=self._foot_anchor_y(), dpr=self._dpr(),
                )
            self._transition_elapsed = 0.0
        else:
            self._prev_snapshot, self._transition_elapsed = None, self.TRANSITION_SEC
        prev_state, self._active_state = self._active_state, self.behavior.state
        self.rig.reset_for_state(self._active_state)
        self.player.reset(self.manifest.get_clip(self._active_state), self.sprites.frame_count(self._active_state))
        if self._active_state == "eat":
            self.overlays._munch_sfx_timer = 0.05
            self.sfx.play("munch")
        elif self._active_state == "stretch" and prev_state == "sleep":
            self.sfx.play("chirp")

    def _check_fullscreen_state(self, now: float) -> bool:
        if not self.auto_hide_fullscreen:
            return False
        if now - self._last_fullscreen_check >= 1.0:
            self._last_fullscreen_check = now
            fs = self.tracker.is_fullscreen_app_active(self._own_hwnd(), self._dpr(), self._screen_full_box())
            if fs and not self._fullscreen_hidden:
                self._fullscreen_hidden = True
                self.audio.set_active(False)
                self.audio.update(1.0)
                self.overlays.hide_all()
                self.hide()
            elif not fs and self._fullscreen_hidden:
                self._fullscreen_hidden = False
                if not self._user_hidden:
                    self.show()
                    self._last_render_sig = None
                    self.update()
        return self._fullscreen_hidden

    def _scan_windows_if_needed(self, now: float, force: bool = False) -> None:
        if not self.window_perch_enabled:
            self._cached_surfaces = []
            return
        if force or (self._dragging or not self.phys.on_ground) and (now - self._last_surface_scan >= 0.25):
            self._last_surface_scan = now
            self._cached_surfaces = self.tracker.list_visible_surfaces(self._own_hwnd(), self._dpr(), self._screen_box())

    def _update_perched_window(self) -> None:
        if self.phys.perched_hwnd is None:
            return
        surf = self.tracker.get_surface_by_hwnd(self.phys.perched_hwnd, self._own_hwnd(), self._dpr()) if self.window_perch_enabled else None
        sb = self._screen_box()
        if surf is None or surf.top < sb.top + 24.0 or surf.top > sb.bottom - 20.0:
            self.phys.perched_hwnd = self.phys.perched_surface = self.overlays.fish_rel_to_perch = None
            self.phys.on_ground = False
            self.behavior.release_drag(thrown=True)
            return
        if self.phys.perched_surface is not None:
            self.phys.pos_x += surf.left - self.phys.perched_surface.left
        self.phys.perched_surface = surf
        self.phys.pos_y = surf.top - self._foot_anchor_y()
        min_x, max_x = compute_perch_walk_bounds(surf, self.width())
        self.phys.pos_x = min(max(self.phys.pos_x, min_x), max_x)

    def _update_physics_and_walk(self, dt: float) -> None:
        if self._dragging:
            self.phys.walk_ramp = 0.0
            self.phys.vel_x *= max(0.0, 1.0 - dt * 6.0)
            self.phys.vel_y *= max(0.0, 1.0 - dt * 6.0)
            return
        sb, floor_y = self._screen_box(), self._floor_widget_y()
        if not self.phys.on_ground:
            step_airborne_motion(
                self.phys, self.behavior, dt, win_w=self.width(), foot_anchor_y=self._foot_anchor_y(),
                floor_y=floor_y, screen_box=sb, window_perch_enabled=self.window_perch_enabled, surfaces=self._cached_surfaces,
            )
            return
        if self.phys.perched_hwnd is not None:
            self._update_perched_window()
        else:
            self.phys.pos_y = floor_y

        if self._use_skeletal_rig("walk"):
            base_spd = compute_skeletal_walk_speed(self.display_size)
        else:
            ws = self.manifest.get_clip("walk")
            eff = self.player.effective_frame_count if self._active_state == "walk" else max(1, self.sprites.frame_count("walk") - ws.loop_blend_frames)
            base_spd = compute_walk_speed(ws, eff, self.display_size, self.manifest.base_size) or (118.0 * self.display_size / 180.0)

        step_ground_walk(
            self.phys, self.behavior, dt, base_speed=base_spd, win_w=self.width(), display_size=self.display_size,
            foot_anchor_y=self._foot_anchor_y(), screen_box=sb,
            chasing=(self.behavior.has_fish or self.behavior.yarn_engaged),
        )

    def _clamp_to_screen(self) -> None:
        a = self._screen_avail()
        self.phys.pos_x = min(max(self.phys.pos_x, float(a.left())), float(a.right() - self.width()))
        self.phys.pos_y = min(max(self.phys.pos_y, float(a.top())), self._floor_widget_y())

    def _altitude_above_surface(self) -> float:
        return 0.0 if self.phys.on_ground else max(0.0, self._floor_widget_y() - self.phys.pos_y)

    def _on_tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.08, max(0.001, now - self._last_tick))
        self._last_tick = now

        if self._check_fullscreen_state(now) or self._user_hidden:
            return

        self.sprites.set_metrics(self.display_size, self._dpr())
        self.rig_parts.set_metrics(self.display_size, self._dpr())
        self._scan_windows_if_needed(now)

        if self.isVisible() and not self._dragging:
            gpos = QCursor.pos()
            if self._last_cursor_pos is not None:
                raw = math.hypot(float(gpos.x() - self._last_cursor_pos.x()), float(gpos.y() - self._last_cursor_pos.y())) / max(dt, 0.01)
                self._smooth_cursor_speed = self._smooth_cursor_speed * 0.65 + raw * 0.35
            self._last_cursor_pos = gpos
            cat_cx, cat_foot_y = self.phys.pos_x + self.width() * 0.5, self.phys.pos_y + self._foot_anchor_y()
            self._cursor_rel_x = float(gpos.x()) - cat_cx
            self._cursor_rel_y = float(gpos.y()) - (cat_foot_y - self.display_size * 0.54)
            self._cursor_active = math.hypot(self._cursor_rel_x, self._cursor_rel_y) <= 340.0
            self.overlays.step_toys_and_props(
                dt, self.behavior, cat_cx=cat_cx, cat_foot_y=cat_foot_y, avail=self._screen_avail(),
                on_ground=self.phys.on_ground, perched_surface=self.phys.perched_surface,
                on_yarn_bat=lambda: self.sfx.play("chirp"), on_yarn_expired=self._rebuild_tray_menu,
            )
            on_body, norm_dist = classify_cursor_zone(self._cursor_rel_x, float(gpos.y()) - cat_foot_y, self.display_size)
            if on_body or norm_dist <= self.behavior.cfg.swat_near_radius:
                self.behavior.on_pointer_hover(dt, self._smooth_cursor_speed, on_body, norm_dist, self._cursor_rel_x)
        else:
            self._cursor_active = False

        was_eating = self.behavior.state == "eat"
        self.behavior.step(dt, allow_random=self.phys.on_ground and not self._dragging)

        head_cx = self.phys.pos_x + self.width() * 0.5
        self.overlays.step_ambient_particles_and_sfx(
            dt, self.behavior, was_eating=was_eating, visible=self.isVisible(),
            head_cx=head_cx, head_y=self.phys.pos_y + self._foot_anchor_y() - self.display_size * 0.78,
            sleep_head_y=self.phys.pos_y + self._foot_anchor_y() - self.display_size * 0.50,
            on_play_sfx=self.sfx.play,
        )

        self._sync_clip_player()
        if self._prev_snapshot is not None:
            self._transition_elapsed += dt
            if self._transition_elapsed >= self.TRANSITION_SEC:
                self._prev_snapshot = None

        if not self._use_skeletal_rig():
            if self.player.advance(dt) and not self.player.spec.loop:
                self.behavior.on_clip_finished(self._active_state, next_state=self.player.spec.next_state)
                self._sync_clip_player()

        self._update_physics_and_walk(dt)
        self._rig_pose = self.rig.update(
            dt, state=self._active_state, direction=self.behavior.direction,
            cursor_rel_x=self._cursor_rel_x, cursor_rel_y=self._cursor_rel_y,
            cursor_active=self._cursor_active, walk_speed_mult=self.behavior.walk_speed_multiplier,
            drag_vx=self.phys.vel_x, drag_vy=self.phys.vel_y,
        )

        self.audio.set_active(self.behavior.wants_purr_audio and self.isVisible())
        self.audio.update(dt)
        self._refresh_tray_tooltip()

        if now - self._last_settings_autosave >= 45.0:
            self._last_settings_autosave = now
            self._persist_settings()

        ix, iy = int(round(self.phys.pos_x)), int(round(self.phys.pos_y))
        if ix != self.x() or iy != self.y():
            self.move(ix, iy)

        if self._use_skeletal_rig():
            if self.isVisible():
                self._rig_repaint_accum += dt
                interval = compute_rig_repaint_interval(
                    self._active_state,
                    cursor_active=self._cursor_active or self.overlays.yarn_active,
                    transitioning=self.rig.is_transitioning or (self._prev_snapshot is not None),
                )
                if self._rig_repaint_accum >= interval - 0.002:
                    self._rig_repaint_accum = 0.0
                    self.update()
        else:
            blend = self.player.current_blend()
            tb = int(round((self._transition_elapsed / self.TRANSITION_SEC) * 16)) if self._prev_snapshot is not None else -1
            sig = (self._active_state, blend.primary_index, blend.secondary_index, int(round(blend.secondary_weight * 100)), self._facing_right_for_state(self._active_state), tb, int(round(self._altitude_above_surface() / 4.0)))
            if sig != self._last_render_sig:
                self._last_render_sig = sig
                self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        draw_contact_shadow(
            painter, state=self._active_state, altitude=self._altitude_above_surface(),
            display_size=self.display_size, widget_w=self.width(), foot_anchor_y=self._foot_anchor_y(),
        )

        if self._use_skeletal_rig() and self._rig_pose is not None:
            ox, oy = self._rig_origin()
            paint_skeletal_frame(
                painter, self._rig_pose, self.rig_parts, origin_x=ox, origin_y=oy,
                display_size=self.display_size, widget_w=self.width(), widget_h=self.height(), dpr=self._dpr(),
                prev_snapshot=self._prev_snapshot, transition_progress=self._transition_elapsed / self.TRANSITION_SEC,
            )
            painter.end()
            return

        paint_sprite_frame(
            painter, state=self._active_state, blend=self.player.current_blend(),
            facing_right=self._facing_right_for_state(self._active_state),
            sprites=self.sprites, manifest=self.manifest, widget_w=self.width(), widget_h=self.height(),
            shadow_pad_bottom=self.SHADOW_PAD_BOTTOM, foot_anchor_y=self._foot_anchor_y(), dpr=self._dpr(),
            prev_snapshot=self._prev_snapshot, transition_progress=self._transition_elapsed / self.TRANSITION_SEC,
        )
        painter.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            gpos = event.globalPosition()
            self._press_active, self._dragging = True, False
            self._press_global_pos = self._last_drag_pos = gpos
            self._last_drag_time = time.perf_counter()
            self._drag_offset = QPointF(gpos.x() - self.phys.pos_x, gpos.y() - self.phys.pos_y)
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._build_menu().exec(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if not self._press_active:
            return
        gpos = event.globalPosition()
        if not self._dragging:
            if math.hypot(gpos.x() - self._press_global_pos.x(), gpos.y() - self._press_global_pos.y()) < 6.0:
                event.accept()
                return
            self._dragging, self.phys.on_ground = True, False
            self.phys.perched_hwnd = self.phys.perched_surface = self.overlays.fish_rel_to_perch = None
            self.phys.vel_x = self.phys.vel_y = 0.0
            self.behavior.start_drag()
            self._sync_clip_player()

        now = time.perf_counter()
        dt = max(0.008, now - self._last_drag_time)
        self.phys.vel_x = max(-650.0, min(650.0, ((gpos.x() - self._last_drag_pos.x()) / dt) * 0.45))
        self.phys.vel_y = max(-450.0, min(450.0, ((gpos.y() - self._last_drag_pos.y()) / dt) * 0.35))
        if abs(gpos.x() - self._last_drag_pos.x()) > 1.5:
            self.behavior.direction = 1 if gpos.x() > self._last_drag_pos.x() else -1
        self._last_drag_pos, self._last_drag_time = gpos, now
        self.phys.pos_x, self.phys.pos_y = gpos.x() - self._drag_offset.x(), gpos.y() - self._drag_offset.y()
        self.move(int(round(self.phys.pos_x)), int(round(self.phys.pos_y)))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._press_active:
            return
        self._press_active = False
        if not self._dragging:
            self.behavior.on_tap(cursor_dx=float(event.globalPosition().x()) - (float(self.x()) + self.width() * 0.5))
            self._sync_clip_player()
            self.sfx.play("chirp")
            self._last_render_sig = None
            self.update()
            event.accept()
            return

        self._dragging = False
        self._scan_windows_if_needed(time.perf_counter(), force=True)
        if self.window_perch_enabled:
            surf = select_perch_surface(self.phys.pos_x + self.width() * 0.5, self.phys.pos_y + self._foot_anchor_y(), self.width(), self._cached_surfaces, 32.0, self._screen_box(), False)
            if surf is not None:
                self.phys.pos_y, self.phys.vel_x, self.phys.vel_y = surf.top - self._foot_anchor_y(), 0.0, 0.0
                self.phys.on_ground, self.phys.perched_hwnd, self.phys.perched_surface = True, surf.hwnd, surf
                self.behavior.on_landed(hard_impact=False)
                self._sync_clip_player()
                self.move(int(round(self.phys.pos_x)), int(round(self.phys.pos_y)))
                event.accept()
                return

        floor_y = self._floor_widget_y()
        if self.phys.pos_y >= floor_y - 10.0:
            self.phys.pos_y, self.phys.vel_x, self.phys.vel_y, self.phys.on_ground = floor_y, 0.0, 0.0, True
            self.behavior.on_landed(hard_impact=False)
        else:
            self.phys.on_ground = False
            self.behavior.release_drag(thrown=True)
        self._sync_clip_player()
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.behavior.wake_up()
            self.behavior.swat_cooldown = 0.0
            self.behavior.on_tap(cursor_dx=float(event.globalPosition().x()) - (float(self.x()) + self.width() * 0.5))
            self._sync_clip_player()
            self._last_render_sig = None
            self.update()
            event.accept()


def main() -> int:
    try:
        faulthandler.enable()
    except Exception:
        pass
    guard = SingleInstanceGuard()
    if not guard.acquire():
        return 0
    try:
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        pet = KingCatPet()
        pet.show()
        return app.exec()
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
