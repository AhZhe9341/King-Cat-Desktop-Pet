"""Framework-agnostic 2D desktop physics & walking bounds solver for King Cat."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from core.behavior import CatBehavior, RectBox, clamp_outside_workspace_x, is_in_central_workspace
from core.window_tracker import WindowSurface, compute_perch_walk_bounds, select_perch_surface


@dataclass
class PetPhysicsState:
    pos_x: float = 0.0
    pos_y: float = 0.0
    vel_x: float = 0.0
    vel_y: float = 0.0
    gravity: float = 1600.0
    on_ground: bool = True
    walk_ramp: float = 0.0
    perched_hwnd: Optional[int] = None
    perched_surface: Optional[WindowSurface] = None


def step_airborne_motion(
    phys: PetPhysicsState,
    behavior: CatBehavior,
    dt: float,
    *,
    win_w: int,
    foot_anchor_y: float,
    floor_y: float,
    screen_box: RectBox,
    window_perch_enabled: bool,
    surfaces: List[WindowSurface],
) -> None:
    """Advance gravity, wall bounce, window-edge snap landing, and taskbar landing."""
    phys.walk_ramp = 0.0
    phys.vel_y += phys.gravity * dt
    nx = phys.pos_x + phys.vel_x * dt
    ny = phys.pos_y + phys.vel_y * dt

    min_x = screen_box.left
    max_x = screen_box.right - win_w
    if nx < min_x or nx > max_x:
        nx = min(max(nx, min_x), max_x)
        phys.vel_x = -phys.vel_x * 0.4

    if window_perch_enabled and phys.vel_y >= 0.0:
        surf = select_perch_surface(
            nx + win_w * 0.5,
            ny + foot_anchor_y,
            win_w,
            surfaces,
            max(24.0, phys.vel_y * dt + 12.0),
            screen_box,
            False,
        )
        if surf is not None:
            phys.pos_x, phys.pos_y = nx, surf.top - foot_anchor_y
            hard = phys.vel_y > 680.0
            phys.vel_x = phys.vel_y = 0.0
            phys.on_ground = True
            phys.perched_hwnd = surf.hwnd
            phys.perched_surface = surf
            behavior.on_landed(hard_impact=hard)
            return

    if ny >= floor_y:
        phys.pos_x, phys.pos_y = nx, floor_y
        hard = phys.vel_y > 760.0
        phys.vel_x = phys.vel_y = 0.0
        phys.on_ground = True
        phys.perched_hwnd = None
        phys.perched_surface = None
        behavior.on_landed(hard_impact=hard)
        return

    phys.pos_x, phys.pos_y = nx, ny


def step_ground_walk(
    phys: PetPhysicsState,
    behavior: CatBehavior,
    dt: float,
    *,
    base_speed: float,
    win_w: int,
    display_size: int,
    foot_anchor_y: float,
    screen_box: RectBox,
    chasing: bool,
) -> None:
    """Advance horizontal walking with smooth ramp, perch bounds, and central-60% avoidance."""
    if behavior.state == "walk":
        phys.walk_ramp = min(1.0, phys.walk_ramp + dt / 0.16)
    else:
        phys.walk_ramp = max(0.0, phys.walk_ramp - dt / 0.12)

    if phys.walk_ramp <= 0.01:
        return

    cand_x = phys.pos_x + behavior.direction * base_speed * behavior.walk_speed_multiplier * phys.walk_ramp * dt
    if phys.perched_surface is not None:
        min_x, max_x = compute_perch_walk_bounds(phys.perched_surface, win_w)
    else:
        min_x, max_x = screen_box.left + 4.0, screen_box.right - win_w - 4.0

    if not chasing:
        cat_cy = phys.pos_y + foot_anchor_y - display_size * 0.45
        if is_in_central_workspace(cand_x + win_w * 0.5, cat_cy, screen_box):
            cand_x = clamp_outside_workspace_x(
                cand_x + win_w * 0.5, cat_cy, screen_box, min_x + win_w * 0.5, max_x + win_w * 0.5
            ) - win_w * 0.5
            behavior.direction = -behavior.direction

    if cand_x <= min_x:
        cand_x = min_x
        if not chasing:
            behavior.direction = 1
    elif cand_x >= max_x:
        cand_x = max_x
        if not chasing:
            behavior.direction = -1
    phys.pos_x = cand_x
