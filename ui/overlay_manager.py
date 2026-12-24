"""Unified desktop prop & ambient particle overlay coordinator for King Cat."""
from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QRect
from PyQt6.QtGui import QPixmap

from core.behavior import CatBehavior
from core.settings import choose_fish_drop_x
from core.toys import YarnBall
from core.window_tracker import WindowSurface, compute_perch_walk_bounds
from ui.props_overlay import FishTreatOverlay, YarnBallOverlay


class PetOverlayManager:
    """Owns the two lightweight click-through overlays (fish/particles + yarn ball)."""

    def __init__(self) -> None:
        self.fish = FishTreatOverlay()
        self.yarn_widget = YarnBallOverlay()
        self.yarn = YarnBall()

        self.fish_rel_to_perch: Optional[float] = None
        self._pet_heart_timer: float = 0.0
        self._munch_sfx_timer: float = 0.0

    @property
    def yarn_active(self) -> bool:
        return self.yarn.active

    def hide_all(self) -> None:
        self.fish.hide()
        self.yarn_widget.hide()

    def close_all(self) -> None:
        self.fish.close()
        self.yarn_widget.close()

    def dismiss_yarn(self, behavior: CatBehavior) -> None:
        self.yarn.dismiss()
        self.yarn_widget.hide()
        behavior.clear_yarn_engagement()

    def spawn_fish(
        self,
        behavior: CatBehavior,
        *,
        cat_cx: float,
        win_w: int,
        avail: QRect,
        on_ground: bool,
        perched_surface: Optional[WindowSurface],
        fish_pixmap: Optional[QPixmap],
    ) -> None:
        self.dismiss_yarn(behavior)
        half_w = win_w * 0.5
        if perched_surface is not None and on_ground:
            min_wx, max_wx = compute_perch_walk_bounds(perched_surface, win_w)
            min_cx, max_cx, foot_y = min_wx + half_w, max_wx + half_w, perched_surface.top
        else:
            min_cx, max_cx, foot_y = float(avail.left()) + half_w + 16.0, float(avail.right()) - half_w - 16.0, float(avail.bottom())

        fish_x = choose_fish_drop_x(cat_cx, min_cx, max_cx, 210.0)
        self.fish_rel_to_perch = (fish_x - perched_surface.left) if (perched_surface and on_ground) else None
        behavior.drop_fish(fish_x=fish_x, cat_x=cat_cx)
        self.fish.spawn_fish(fish_x, foot_y, fish_pixmap)

    def spawn_yarn(
        self,
        behavior: CatBehavior,
        *,
        cat_cx: float,
        avail: QRect,
        on_ground: bool,
        perched_surface: Optional[WindowSurface],
    ) -> None:
        launch_dir = -1 if cat_cx > (avail.left() + avail.width() * 0.5) else 1
        start_x = min(max(cat_cx + launch_dir * 120.0, float(avail.left() + 40)), float(avail.right() - 40))
        foot_y = perched_surface.top if (perched_surface and on_ground) else float(avail.bottom())
        self.yarn.spawn(x=start_x, y=foot_y - 110.0, vx=launch_dir * 165.0, vy=-180.0)
        behavior.wake_up()

    def step_toys_and_props(
        self,
        dt: float,
        behavior: CatBehavior,
        *,
        cat_cx: float,
        cat_foot_y: float,
        avail: QRect,
        on_ground: bool,
        perched_surface: Optional[WindowSurface],
        on_yarn_bat: Callable[[], None],
        on_yarn_expired: Callable[[], None],
    ) -> None:
        # 1. Yarn ball physics & chase
        if self.yarn.active:
            floor_y = perched_surface.top if (perched_surface and on_ground) else float(avail.bottom())
            min_x = perched_surface.left if (perched_surface and on_ground) else float(avail.left() + 8)
            max_x = perched_surface.right if (perched_surface and on_ground) else float(avail.right() - 8)
            alive = self.yarn.step(dt, floor_y=floor_y, min_x=min_x, max_x=max_x)
            self.yarn_widget.sync(alive, self.yarn.x, self.yarn.y, self.yarn.spin_deg, floor_y, self.yarn.radius)
            if alive and on_ground:
                if behavior.update_yarn_chase(cat_cx, self.yarn.x, self.yarn.y, cat_foot_y, dt):
                    self.yarn.bat(behavior.direction)
                    on_yarn_bat()
            elif not alive:
                behavior.clear_yarn_engagement()
                on_yarn_expired()

        # 2. Dried fish chase
        if behavior.has_fish and on_ground:
            if perched_surface is not None and self.fish_rel_to_perch is not None:
                behavior.fish_target_x = perched_surface.left + self.fish_rel_to_perch
                fish_y = perched_surface.top
            else:
                fish_y = float(avail.bottom())
            if behavior.fish_target_x is not None:
                self.fish.update_position(behavior.fish_target_x, fish_y)
            behavior.update_fish_chase(cat_cx, dt)

    def step_ambient_particles_and_sfx(
        self,
        dt: float,
        behavior: CatBehavior,
        *,
        was_eating: bool,
        visible: bool,
        head_cx: float,
        head_y: float,
        sleep_head_y: float,
        on_play_sfx: Callable[[str], None],
    ) -> None:
        if was_eating and behavior.state == "pet_purr" and not behavior.has_fish:
            self.fish.trigger_finish_heart(head_cx, head_y)
            on_play_sfx("chirp")
        else:
            self.fish.tick(dt, has_fish=behavior.has_fish, eat_progress=behavior.eat_progress)

        if behavior.state == "eat":
            self._munch_sfx_timer += dt
            if self._munch_sfx_timer >= 0.72:
                self._munch_sfx_timer = 0.0
                on_play_sfx("munch")
        elif behavior.state == "pet_purr" and not behavior.has_fish:
            self._pet_heart_timer += dt
            if self._pet_heart_timer >= 1.55:
                self._pet_heart_timer = 0.0
                self.fish.trigger_pet_heart(head_cx, head_y)
        else:
            self._pet_heart_timer = 0.9

        self.fish.tick_sleep_zzz(
            dt, sleeping=(behavior.state == "sleep" and visible and not behavior.has_fish),
            cat_cx=head_cx, cat_head_y=sleep_head_y,
        )
