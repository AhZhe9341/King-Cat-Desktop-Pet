from __future__ import annotations

from dataclasses import dataclass
import math
import random
import time
from typing import Callable, Optional, Tuple


@dataclass(frozen=True)
class RectBox:
    left: float
    top: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def bottom(self) -> float:
        return self.top + self.height


@dataclass(frozen=True)
class BehaviorConfig:
    sleep_after_sec: float = 25.0
    pet_trigger_sec: float = 0.35
    pet_release_sec: float = 0.55
    pet_max_speed_px_s: float = 1200.0
    swat_hover_min_sec: float = 0.85
    swat_hover_max_sec: float = 1.60
    swat_max_speed_px_s: float = 650.0
    swat_near_radius: float = 175.0
    swat_cooldown_sec: float = 4.0
    swat_probability: float = 0.65
    workspace_ratio: float = 0.60
    eat_duration_sec: float = 1.60
    stretch_duration_sec: float = 1.85
    shake_duration_sec: float = 0.62
    groom_duration_sec: float = 2.60
    swat_duration_sec: float = 0.85
    crouch_duration_sec: float = 0.35
    curious_turn_sec: float = 0.65
    circadian_enabled: bool = False


def circadian_profile(hour: int) -> Tuple[float, float]:
    """Return (sleep_after_multiplier, walk_probability_multiplier) for the local hour (0..23)."""
    h = int(hour) % 24
    if h >= 23 or h <= 5:
        return (0.65, 0.55)
    if 6 <= h <= 9:
        return (1.05, 1.10)
    if 21 <= h <= 22:
        return (0.85, 0.80)
    return (1.0, 1.0)


def classify_cursor_zone(
    rel_x: float,
    rel_y_from_foot: float,
    display_size: int,
) -> Tuple[bool, float]:
    """Classify cursor relative to cat center-X and foot-anchor-Y into (on_body, normalized_distance)."""
    scale = max(64.0, float(display_size))
    body_cy = -scale * 0.48
    rx = scale * 0.42
    ry = scale * 0.50
    dx = float(rel_x)
    dy = float(rel_y_from_foot) - body_cy
    on_body = ((dx / rx) ** 2 + (dy / ry) ** 2) <= 1.0
    norm_dist = math.hypot(dx, dy) * (180.0 / scale)
    return on_body, norm_dist


def is_in_central_workspace(x: float, y: float, screen: RectBox, ratio: float = 0.60) -> bool:
    """Return True if (x, y) falls inside the central `ratio` (default 60%) of the screen."""
    margin_x = screen.width * (1.0 - ratio) * 0.5
    margin_y = screen.height * (1.0 - ratio) * 0.5
    return (screen.left + margin_x < x < screen.right - margin_x) and (
        screen.top + margin_y < y < screen.bottom - margin_y
    )


def clamp_outside_workspace_x(
    target_x: float,
    y: float,
    screen: RectBox,
    min_x: float,
    max_x: float,
    ratio: float = 0.60,
) -> float:
    """Clamp target_x so autonomous targets never settle inside the central workspace band."""
    x = min(max(target_x, min_x), max_x)
    if not is_in_central_workspace(x, y, screen, ratio=ratio):
        return x
    margin_x = screen.width * (1.0 - ratio) * 0.5
    left_candidate = min(max(screen.left + margin_x - 1.0, min_x), max_x)
    right_candidate = min(max(screen.right - margin_x + 1.0, min_x), max_x)
    return left_candidate if abs(x - left_candidate) <= abs(x - right_candidate) else right_candidate


class CatBehavior:
    """Pure-Python state machine for a quiet, lifelike desktop cat companion (zero RPG chore stats)."""

    def __init__(
        self,
        config: Optional[BehaviorConfig] = None,
        rng: Optional[random.Random] = None,
        hour_provider: Optional[Callable[[], int]] = None,
    ):
        self.cfg = config or BehaviorConfig()
        self._rng = rng or random.Random()
        self._circadian_active = bool(self.cfg.circadian_enabled or (hour_provider is not None))
        self._hour_provider = hour_provider or (lambda: time.localtime().tm_hour)

        self.state: str = "idle"
        self.direction: int = 1  # 1 = right, -1 = left

        self.idle_sec: float = 0.0
        self.pet_accum_sec: float = 0.0
        self.pet_absent_sec: float = 0.0
        self.near_hover_sec: float = 0.0
        self.swat_cooldown: float = 0.0
        self._pending_swat_dir: Optional[int] = None
        self._opposite_hover_sec: float = 0.0
        self._hovered_this_step: bool = False
        self._petted_this_step: bool = False
        self._decision_accum: float = 0.0

        # Active props & timed micro-behaviors
        self.fish_target_x: Optional[float] = None
        self.eat_remaining_sec: float = 0.0
        self.stretch_remaining_sec: float = 0.0
        self.shake_remaining_sec: float = 0.0
        self.groom_remaining_sec: float = 0.0
        self.swat_remaining_sec: float = 0.0
        self.crouch_remaining_sec: float = 0.0
        self.yarn_engaged: bool = False

    @property
    def has_fish(self) -> bool:
        return self.fish_target_x is not None

    @property
    def eat_progress(self) -> float:
        if self.state != "eat" or self.cfg.eat_duration_sec <= 0.0:
            return 0.0
        return max(0.0, min(1.0, 1.0 - self.eat_remaining_sec / self.cfg.eat_duration_sec))

    @property
    def walk_speed_multiplier(self) -> float:
        if self.has_fish and self.state == "walk":
            return 1.35
        if self.yarn_engaged and self.state == "walk":
            return 1.45
        return 1.0

    @property
    def wants_purr_audio(self) -> bool:
        return self.state == "pet_purr"

    @property
    def mood_summary(self) -> str:
        """Warm, minimalist status label with zero RPG numbers."""
        labels = {
            "sleep": "香甜打盹中",
            "stretch": "舒展伸懒腰",
            "groom": "乖巧舔爪理毛",
            "shake": "甩毛抖精神",
            "eat": "开心啃鱼干",
            "pet_purr": "呼噜撒娇中",
        }
        if self.state in labels:
            return labels[self.state]
        if self.yarn_engaged:
            return "追玩毛线球"
        return "悠闲惬意"

    def _clear_timed_actions(self) -> None:
        self.stretch_remaining_sec = 0.0
        self.shake_remaining_sec = 0.0
        self.groom_remaining_sec = 0.0
        self.swat_remaining_sec = 0.0
        self.crouch_remaining_sec = 0.0

    def _enter_paw_swat(self, cooldown: Optional[float] = None) -> None:
        self._clear_timed_actions()
        self.state = "paw_swat"
        self.swat_remaining_sec = self.cfg.swat_duration_sec
        self.swat_cooldown = self.cfg.swat_cooldown_sec if cooldown is None else float(cooldown)
        self.near_hover_sec = 0.0
        self._pending_swat_dir = None
        self.idle_sec = 0.0

    def drop_fish(self, fish_x: float, cat_x: float) -> None:
        """Place a dried fish treat at fish_x; wakes the cat to trot over and eat it."""
        self.fish_target_x = float(fish_x)
        self.idle_sec = 0.0
        self.yarn_engaged = False
        self._clear_timed_actions()
        dx = self.fish_target_x - float(cat_x)
        if abs(dx) <= 26.0:
            self.state = "eat"
            self.eat_remaining_sec = self.cfg.eat_duration_sec
        else:
            self.direction = 1 if dx > 0.0 else -1
            self.state = "walk"

    def update_fish_chase(self, cat_x: float, dt: float) -> None:
        if self.fish_target_x is None or self.state in ("drag", "leap", "crouch", "eat"):
            return
        dx = self.fish_target_x - float(cat_x)
        if abs(dx) <= 26.0:
            self.state = "eat"
            self.eat_remaining_sec = self.cfg.eat_duration_sec
            self.idle_sec = 0.0
        else:
            self.direction = 1 if dx > 0.0 else -1
            if self.state != "walk":
                self.state = "walk"

    def update_yarn_chase(
        self,
        cat_x: float,
        ball_x: float,
        ball_y: float,
        cat_foot_y: float,
        dt: float,
    ) -> bool:
        """Chase a rolling yarn ball and bat it when within reach. Returns True on the exact bat tick."""
        if (
            dt <= 0.0
            or self.has_fish
            or self.state in ("drag", "leap", "crouch", "eat", "paw_swat", "pet_purr", "shake")
        ):
            return False

        dx = float(ball_x) - float(cat_x)
        dy = float(ball_y) - float(cat_foot_y)
        self.yarn_engaged = True
        self.idle_sec = 0.0
        if abs(dx) > 8.0:
            self.direction = 1 if dx > 0.0 else -1

        if abs(dx) <= 58.0 and abs(dy) <= 85.0:
            if self.swat_cooldown <= 0.0:
                self._enter_paw_swat(cooldown=0.95)
                return True
            self.state = "idle"
            return False

        self.state = "walk"
        return False

    def clear_yarn_engagement(self) -> None:
        if self.yarn_engaged:
            self.yarn_engaged = False
            if self.state == "walk" and not self.has_fish:
                self.state = "idle"

    def start_drag(self) -> None:
        self.state = "drag"
        self.idle_sec = 0.0
        self.pet_accum_sec = 0.0
        self.pet_absent_sec = 0.0
        self.near_hover_sec = 0.0
        self._clear_timed_actions()
        self._pending_swat_dir = None
        self.yarn_engaged = False

    def release_drag(self, thrown: bool = True) -> None:
        self.idle_sec = 0.0
        self._clear_timed_actions()
        self.state = "leap" if thrown else "idle"

    def on_landed(self, hard_impact: bool = False) -> None:
        self.idle_sec = 0.0
        self._clear_timed_actions()
        if hard_impact:
            self.state = "crouch"
            self.crouch_remaining_sec = self.cfg.crouch_duration_sec
        else:
            self.state = "shake"
            self.shake_remaining_sec = self.cfg.shake_duration_sec

    def trigger_stretch(self) -> None:
        self.idle_sec = 0.0
        self._clear_timed_actions()
        self.state = "stretch"
        self.stretch_remaining_sec = self.cfg.stretch_duration_sec

    def trigger_groom(self) -> None:
        self.idle_sec = 0.0
        self._clear_timed_actions()
        self.state = "groom"
        self.groom_remaining_sec = self.cfg.groom_duration_sec

    def wake_up(self) -> None:
        self.idle_sec = 0.0
        if self.state == "sleep":
            self.trigger_stretch()

    def on_tap(self, cursor_dx: float = 0.0) -> str:
        """Respond immediately to a short click/tap on the cat (not a drag)."""
        self.idle_sec = 0.0
        if self.state in ("drag", "leap", "crouch", "eat"):
            return self.state

        if self.state == "sleep":
            self._clear_timed_actions()
            self.state = "pet_purr"
            self.pet_accum_sec = self.cfg.pet_trigger_sec
            self.pet_absent_sec = -1.6
            return self.state

        if self.swat_cooldown <= 0.0 and self.state != "paw_swat":
            if abs(cursor_dx) > 8.0:
                self.direction = 1 if cursor_dx > 0.0 else -1
            self._enter_paw_swat()
            return self.state

        self._clear_timed_actions()
        self.state = "pet_purr"
        self.pet_accum_sec = self.cfg.pet_trigger_sec
        self.pet_absent_sec = -1.6
        return self.state

    def on_clip_finished(self, state_name: str, next_state: Optional[str] = None) -> None:
        if self.state == state_name:
            self._clear_timed_actions()
            self.state = next_state or "idle"

    def on_pointer_hover(
        self,
        dt: float,
        cursor_speed: float,
        on_body: bool,
        distance: float,
        cursor_dx: float = 0.0,
    ) -> None:
        if dt <= 0.0 or self.state in ("drag", "leap", "crouch", "paw_swat", "eat", "shake") or self.has_fish:
            return

        if on_body and cursor_speed <= self.cfg.pet_max_speed_px_s:
            self._petted_this_step = True
            self.pet_absent_sec = 0.0
            stroke_boost = 1.35 if cursor_speed >= 30.0 else 1.0
            self.pet_accum_sec += dt * stroke_boost
            self.near_hover_sec = 0.0
            self._opposite_hover_sec = 0.0
            self.idle_sec = 0.0
            if self.state in ("walk", "groom", "stretch"):
                self._clear_timed_actions()
                self.state = "idle"
            if self.pet_accum_sec >= self.cfg.pet_trigger_sec:
                self._clear_timed_actions()
                self.state = "pet_purr"
            return

        if (
            not on_body
            and not self.yarn_engaged
            and distance <= self.cfg.swat_near_radius
            and cursor_speed <= self.cfg.swat_max_speed_px_s
        ):
            self._hovered_this_step = True
            self.near_hover_sec += dt
            if abs(cursor_dx) > 20.0:
                desired_dir = 1 if cursor_dx > 0.0 else -1
                self._pending_swat_dir = desired_dir
                if self.state == "idle" and desired_dir != self.direction and abs(cursor_dx) > 45.0:
                    self._opposite_hover_sec += dt
                    if self._opposite_hover_sec >= self.cfg.curious_turn_sec:
                        self.direction = desired_dir
                        self._opposite_hover_sec = 0.0
                else:
                    self._opposite_hover_sec = max(0.0, self._opposite_hover_sec - dt * 2.0)
            if self.state == "walk" and self.near_hover_sec >= 0.25:
                self.state = "idle"

    def step(
        self,
        dt: float,
        allow_random: bool = True,
        swat_roll: Optional[float] = None,
    ) -> str:
        """Advance behavior timers and state transitions by dt seconds."""
        if dt <= 0.0:
            return self.state

        if self.swat_cooldown > 0.0:
            self.swat_cooldown = max(0.0, self.swat_cooldown - dt)

        if self.state == "eat":
            self.eat_remaining_sec -= dt
            if self.eat_remaining_sec <= 0.0:
                self.fish_target_x = None
                self.eat_remaining_sec = 0.0
                self.state = "pet_purr"
                self.pet_accum_sec = self.cfg.pet_trigger_sec
                self.pet_absent_sec = -1.8
            self._petted_this_step = self._hovered_this_step = False
            return self.state

        for st_name, attr in (
            ("paw_swat", "swat_remaining_sec"),
            ("crouch", "crouch_remaining_sec"),
            ("stretch", "stretch_remaining_sec"),
            ("shake", "shake_remaining_sec"),
            ("groom", "groom_remaining_sec"),
        ):
            if self.state == st_name:
                rem = getattr(self, attr) - dt
                setattr(self, attr, max(0.0, rem))
                if rem <= 0.0:
                    self.state = "idle"
                self._petted_this_step = self._hovered_this_step = False
                return self.state

        if not self._petted_this_step:
            if self.state == "pet_purr":
                self.pet_absent_sec += dt
                if self.pet_absent_sec >= self.cfg.pet_release_sec:
                    self.state = "idle"
                    self.pet_accum_sec = 0.0
                    self.pet_absent_sec = 0.0
            else:
                self.pet_accum_sec = max(0.0, self.pet_accum_sec - dt * 1.2)

        if self._hovered_this_step:
            if (
                self.state in ("idle", "walk")
                and self.swat_cooldown <= 0.0
                and self.near_hover_sec >= self.cfg.swat_hover_min_sec
            ):
                roll = self._rng.random() if swat_roll is None else swat_roll
                if roll <= self.cfg.swat_probability or self.near_hover_sec >= self.cfg.swat_hover_max_sec:
                    if self._pending_swat_dir is not None:
                        self.direction = self._pending_swat_dir
                    self._enter_paw_swat()
        else:
            self.near_hover_sec = max(0.0, self.near_hover_sec - dt * 1.5)
            self._opposite_hover_sec = max(0.0, self._opposite_hover_sec - dt * 2.0)
            if self.near_hover_sec <= 0.0:
                self._pending_swat_dir = None

        self._petted_this_step = False
        self._hovered_this_step = False

        if self.state in ("drag", "leap", "pet_purr", "paw_swat") or self.has_fish or self.yarn_engaged:
            return self.state

        sleep_mult, walk_mult = circadian_profile(self._hour_provider()) if self._circadian_active else (1.0, 1.0)
        self.idle_sec += dt
        if self.idle_sec >= self.cfg.sleep_after_sec * sleep_mult:
            self.state = "sleep"
            return self.state

        if self.state == "sleep" or not allow_random:
            return self.state

        self._decision_accum += dt
        if self._decision_accum >= 1.0:
            self._decision_accum -= 1.0
            dice = self._rng.random()
            if self.state == "idle":
                walk_p = 0.14 * walk_mult
                stretch_p = 0.022 if self.idle_sec > 7.0 else 0.0
                groom_p = 0.032 if self.idle_sec > 9.0 else 0.0
                if dice < walk_p:
                    self.state = "walk"
                    if self._rng.random() < 0.45:
                        self.direction = -self.direction
                elif dice < walk_p + stretch_p:
                    self.trigger_stretch()
                elif dice < walk_p + stretch_p + groom_p:
                    self.trigger_groom()
            elif self.state == "walk":
                if dice < 0.24:
                    self.state = "idle"

        return self.state
