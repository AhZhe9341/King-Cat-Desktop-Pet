"""Pure-Python 2D skeletal puppet rig & spring-physics animation solver for King Cat.

All bone coordinates live in a canonical 320x320 logical space facing RIGHT (+X),
with horizontal center at x=160 and ground contact at y=306 (0.956 * 320).
Features:
- Smooth horizontal fluffy oval torso with zero chopped leg stubs
- Smooth standing <-> cozy sitting posture transition during calm idle, pet_purr & groom
- Natural feline stretch, paw-licking groom, post-landing head-shake & playful paw_swat
- Smooth 2.5D horizontal turnaround (facing_scale_x) & subtle eye-gaze tracking (gaze_x, gaze_y)
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
from typing import Dict, Optional, Tuple


RIG_CANVAS_SIZE = 320.0
RIG_CENTER_X = 160.0
RIG_FOOT_Y = 306.0
RIG_WALK_CYCLE_HZ = 1.65
RIG_WALK_PX_PER_CYCLE_BASE = 128.0  # Calibrated to 320px base canvas -> ~119 px/s at 180px display_size

TORSO_BASE_ANGLE_DEG = 0.0
CAPE_BASE_ANGLE_DEG = 26.0
CROWN_LEVEL_OFFSET_DEG = 6.4

DRAW_ORDER: Tuple[str, ...] = (
    "tail",
    "far_hind_leg",
    "far_front_leg",
    "hind_leg",
    "front_leg",
    "torso",
    "cape",
    "head",
    "crown",
)

SWAT_DRAW_ORDER: Tuple[str, ...] = (
    "tail",
    "far_hind_leg",
    "far_front_leg",
    "hind_leg",
    "torso",
    "cape",
    "head",
    "crown",
    "front_leg",
)


@dataclass(frozen=True)
class PartSlotSpec:
    slot: str
    default_sprite: str
    width: float
    height: float
    pivot_x: float
    pivot_y: float


DEFAULT_RIG_SPEC: Dict[str, PartSlotSpec] = {
    "tail": PartSlotSpec("tail", "tail", width=76.0, height=84.0, pivot_x=0.80, pivot_y=0.84),
    "far_hind_leg": PartSlotSpec("far_hind_leg", "far_hind_leg", width=41.0, height=70.0, pivot_x=0.46, pivot_y=0.16),
    "far_front_leg": PartSlotSpec("far_front_leg", "far_front_leg", width=36.0, height=70.0, pivot_x=0.48, pivot_y=0.16),
    "torso": PartSlotSpec("torso", "torso", width=164.0, height=96.0, pivot_x=0.50, pivot_y=0.52),
    "hind_leg": PartSlotSpec("hind_leg", "hind_leg", width=44.0, height=72.0, pivot_x=0.46, pivot_y=0.16),
    "front_leg": PartSlotSpec("front_leg", "front_leg", width=38.0, height=72.0, pivot_x=0.48, pivot_y=0.16),
    "paw_swat": PartSlotSpec("front_leg", "paw_swat", width=102.0, height=80.0, pivot_x=0.15, pivot_y=0.78),
    "cape": PartSlotSpec("cape", "cape", width=136.0, height=84.0, pivot_x=0.80, pivot_y=0.24),
    "head": PartSlotSpec("head", "head_alert", width=104.0, height=106.0, pivot_x=0.46, pivot_y=0.78),
    "crown": PartSlotSpec("crown", "crown", width=45.0, height=33.0, pivot_x=0.50, pivot_y=0.88),
}


@dataclass(frozen=True)
class BoneTransform:
    slot: str
    sprite_name: str
    x: float
    y: float
    angle_deg: float
    scale_x: float
    scale_y: float
    width: float
    height: float
    pivot_x: float
    pivot_y: float


@dataclass(frozen=True)
class RigPose:
    state: str
    facing_right: bool
    parts: Dict[str, BoneTransform]
    draw_order: Tuple[str, ...] = DRAW_ORDER
    facing_scale_x: float = 1.0
    gaze_x: float = 0.0  # -1..+1 local horizontal eye glint shift (+ = forward)
    gaze_y: float = 0.0  # -1..+1 vertical eye glint shift (+ = down)


def compute_skeletal_walk_speed(
    display_size: int,
    walk_px_per_cycle: float = RIG_WALK_PX_PER_CYCLE_BASE,
    cycles_per_sec: float = RIG_WALK_CYCLE_HZ,
) -> float:
    """Compute crisp stride-matched horizontal walk speed (px/s) completely independent of legacy frame counts."""
    if display_size <= 0 or walk_px_per_cycle <= 0.0 or cycles_per_sec <= 0.0:
        return 0.0
    return float(walk_px_per_cycle) * (float(display_size) / RIG_CANVAS_SIZE) * float(cycles_per_sec)


def compute_rig_repaint_interval(
    state: str,
    cursor_active: bool = False,
    transitioning: bool = False,
) -> float:
    """Return adaptive repaint interval (seconds): 50Hz (0.02s) during active motion, 25Hz (0.04s) in calm idle."""
    if transitioning or cursor_active or state in ("walk", "paw_swat", "drag", "leap", "eat", "crouch", "stretch", "shake", "groom"):
        return 0.02
    return 0.04


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * max(0.0, min(1.0, t))


def _rotate_offset(dx: float, dy: float, deg: float) -> Tuple[float, float]:
    rad = math.radians(deg)
    c, s = math.cos(rad), math.sin(rad)
    return dx * c - dy * s, dx * s + dy * c


class CatRig:
    """Real-time 50Hz skeletal animation + sit/stretch/shake/groom micro-behaviors + spring solver."""

    SIT_AFTER_IDLE_SEC = 2.2

    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self._rng = rng or random.Random(7)
        self._time: float = 0.0
        self._walk_phase: float = 0.0
        self._swat_time: float = 0.0
        self._eat_time: float = 0.0
        self._stretch_time: float = 0.0
        self._shake_time: float = 0.0
        self._groom_time: float = 0.0
        self._idle_calm_sec: float = 0.0
        self._prev_state: str = "idle"

        self._blink_timer: float = 3.0
        self._blink_remaining: float = 0.0

        self._look_angle: float = 0.0
        self._look_nod_y: float = 0.0
        self._gaze_x: float = 0.0
        self._gaze_y: float = 0.0

        self._facing_scale: float = 1.0

        self._drag_sway: float = 0.0
        self._drag_sway_vel: float = 0.0
        self._crown_bob: float = 0.0
        self._crown_bob_vel: float = 0.0
        self._crown_tilt: float = 0.0
        self._walk_blend: float = 0.0
        self._sit_blend: float = 0.0
        self._crouch_squash: float = 0.0

    @property
    def sit_blend(self) -> float:
        return self._sit_blend

    @property
    def is_transitioning(self) -> bool:
        return (
            (0.02 < self._sit_blend < 0.98)
            or (0.02 < self._walk_blend < 0.98)
            or (abs(abs(self._facing_scale) - 1.0) > 0.02)
            or (self._crouch_squash > 0.02)
            or (abs(self._crown_bob) > 0.25)
            or (abs(self._drag_sway) > 0.35)
        )

    def reset_for_state(self, state: str) -> None:
        if state == "paw_swat":
            self._swat_time = 0.0
        elif state == "eat":
            self._eat_time = 0.0
        elif state == "stretch":
            self._stretch_time = 0.0
        elif state == "groom":
            self._groom_time = 0.0
        elif state == "shake":
            self._shake_time = 0.0
            self._crown_bob_vel += 35.0
        elif state == "crouch":
            self._crouch_squash = 1.0
            self._crown_bob_vel += 48.0
        if state != "idle":
            self._idle_calm_sec = 0.0

    def _step_springs(self, dt: float, state: str, facing_right: bool, drag_vx: float, drag_vy: float) -> None:
        local_vx = drag_vx if facing_right else -drag_vx
        if state in ("drag", "leap"):
            target_sway = max(-30.0, min(30.0, -local_vx * 0.068))
            acc = (target_sway - self._drag_sway) * 58.0 - self._drag_sway_vel * 7.5
            self._drag_sway_vel += acc * dt
            self._drag_sway += self._drag_sway_vel * dt
            target_crown_y = max(-6.0, min(6.0, drag_vy * 0.012))
        else:
            acc = (0.0 - self._drag_sway) * 65.0 - self._drag_sway_vel * 9.0
            self._drag_sway_vel += acc * dt
            self._drag_sway += self._drag_sway_vel * dt
            target_crown_y = 0.0

        c_acc = (target_crown_y - self._crown_bob) * 115.0 - self._crown_bob_vel * 10.0
        self._crown_bob_vel += c_acc * dt
        self._crown_bob = max(-7.0, min(7.0, self._crown_bob + self._crown_bob_vel * dt))
        self._crown_tilt = _lerp(self._crown_tilt, -self._drag_sway * 0.25, min(1.0, dt * 10.0))

        if self._crouch_squash > 0.0:
            self._crouch_squash = max(0.0, self._crouch_squash - dt * 3.8)

    def _step_blink(self, dt: float, state: str) -> bool:
        if state in ("pet_purr", "eat", "sleep", "stretch", "groom"):
            self._blink_remaining = 0.0
            return False
        if self._blink_remaining > 0.0:
            self._blink_remaining = max(0.0, self._blink_remaining - dt)
            return True
        self._blink_timer -= dt
        if self._blink_timer <= 0.0:
            self._blink_remaining = 0.13
            self._blink_timer = self._rng.uniform(3.2, 5.6)
            return True
        return False

    def update(
        self,
        dt: float,
        state: str,
        direction: int = 1,
        *,
        cursor_rel_x: float = 0.0,
        cursor_rel_y: float = 0.0,
        cursor_active: bool = False,
        walk_speed_mult: float = 1.0,
        drag_vx: float = 0.0,
        drag_vy: float = 0.0,
    ) -> RigPose:
        """Advance rig clocks & springs by dt seconds and compute all 9 bone world transforms."""
        dt = max(0.0, min(0.08, float(dt)))
        facing_right = direction >= 0

        if state != self._prev_state:
            self.reset_for_state(state)
            if self._prev_state in ("drag", "leap") and state in ("idle", "crouch", "shake"):
                self._crown_bob_vel += 62.0
            self._prev_state = state

        target_face = 1.0 if facing_right else -1.0
        if dt <= 0.0:
            self._facing_scale = target_face
        else:
            step_turn = dt * 16.0
            if self._facing_scale < target_face:
                self._facing_scale = min(target_face, self._facing_scale + step_turn)
            elif self._facing_scale > target_face:
                self._facing_scale = max(target_face, self._facing_scale - step_turn)
        render_facing_scale = self._facing_scale
        if abs(render_facing_scale) < 0.16:
            render_facing_scale = 0.16 if render_facing_scale >= 0.0 else -0.16

        self._time += dt
        if state == "walk":
            self._walk_blend = min(1.0, self._walk_blend + dt * 7.5)
            self._walk_phase = (self._walk_phase + dt * math.tau * RIG_WALK_CYCLE_HZ * max(0.7, walk_speed_mult)) % math.tau
        else:
            self._walk_blend = max(0.0, self._walk_blend - dt * 8.0)

        if state == "idle":
            self._idle_calm_sec += dt
            wants_sit = self._idle_calm_sec >= self.SIT_AFTER_IDLE_SEC
        elif state in ("pet_purr", "groom"):
            wants_sit = True
        else:
            self._idle_calm_sec = 0.0
            wants_sit = False

        if wants_sit:
            self._sit_blend = min(1.0, self._sit_blend + dt / 0.42)
        else:
            self._sit_blend = max(0.0, self._sit_blend - dt / 0.20)
        sb = self._sit_blend * self._sit_blend * (3.0 - 2.0 * self._sit_blend)

        if state == "paw_swat":
            self._swat_time += dt
        elif state == "eat":
            self._eat_time += dt
        elif state == "stretch":
            self._stretch_time += dt
        elif state == "shake":
            self._shake_time += dt
        elif state == "groom":
            self._groom_time += dt

        self._step_springs(dt, state, facing_right, drag_vx, drag_vy)
        is_blinking = self._step_blink(dt, state)

        # Smooth head look + eye-gaze vector toward cursor
        local_cx = cursor_rel_x if facing_right else -cursor_rel_x
        target_look = 0.0
        target_nod = 0.0
        target_gx = 0.0
        target_gy = 0.0
        if state in ("idle", "walk", "paw_swat") and (cursor_active or abs(cursor_rel_x) > 1.0 or abs(cursor_rel_y) > 1.0):
            dist = math.hypot(local_cx, cursor_rel_y)
            if 10.0 < dist < 520.0:
                pitch = math.degrees(math.atan2(cursor_rel_y, max(120.0, abs(local_cx) + 90.0)))
                target_look = max(-5.5, min(8.5, pitch * 0.22))
                target_nod = max(-2.0, min(3.0, (cursor_rel_y / 260.0) * 2.5))
                target_gx = max(-1.0, min(1.0, local_cx / 180.0))
                target_gy = max(-1.0, min(1.0, cursor_rel_y / 140.0))
        self._look_angle = _lerp(self._look_angle, target_look, min(1.0, dt * 7.0))
        self._look_nod_y = _lerp(self._look_nod_y, target_nod, min(1.0, dt * 7.0))
        self._gaze_x = _lerp(self._gaze_x, target_gx, min(1.0, dt * 10.0))
        self._gaze_y = _lerp(self._gaze_y, target_gy, min(1.0, dt * 10.0))

        # Stretch envelope
        stretch_env = 0.0
        if state == "stretch":
            su = min(1.0, self._stretch_time / 1.85)
            if su < 0.25:
                t = su / 0.25
                stretch_env = t * t * (3.0 - 2.0 * t)
            elif su < 0.72:
                stretch_env = 1.0
            else:
                t = (1.0 - su) / 0.28
                stretch_env = max(0.0, t * t * (3.0 - 2.0 * t))

        # Shake damped wave
        shake_wave = 0.0
        if state == "shake":
            shu = min(1.0, self._shake_time / 0.62)
            shake_wave = math.exp(-3.2 * shu) * math.sin(shu * math.tau * 3.8)

        # Groom envelope & rhythmic paw-licking / cheek-rubbing cycle (2.6s)
        groom_env = 0.0
        groom_bob = 0.0
        groom_phase = 0.0
        if state == "groom":
            gu = min(1.0, self._groom_time / 2.60)
            groom_phase = gu
            groom_env = math.sin(math.pi * min(1.0, gu * 5.0)) if gu < 0.15 else (
                math.sin(math.pi * min(1.0, (1.0 - gu) * 5.0)) if gu > 0.85 else 1.0
            )
            groom_bob = 0.5 - 0.5 * math.cos(self._groom_time * math.tau * 2.1)

        # --- Base torso transform ---
        breath = math.sin(self._time * 2.4)
        torso_cx = 148.0 + 4.0 * sb - 6.0 * stretch_env
        torso_cy = 221.0 + 10.0 * sb + 6.0 * stretch_env
        torso_motion_angle = -16.0 * sb + 15.0 * stretch_env + 2.5 * shake_wave + 2.0 * groom_bob * groom_env
        torso_sx = 1.0 + 0.014 * breath - 0.04 * sb + 0.10 * stretch_env
        torso_sy = 1.0 - 0.012 * breath + 0.04 * sb - 0.08 * stretch_env

        wb = self._walk_blend
        if wb > 0.001:
            stride_bob = -4.0 * abs(math.sin(self._walk_phase)) * wb
            torso_cy += stride_bob
            torso_motion_angle += 2.0 * math.sin(self._walk_phase * 2.0) * wb
            self._crown_bob_vel += (-stride_bob * 1.1) * dt * 10.0

        if self._crouch_squash > 0.01:
            sq = math.sin(self._crouch_squash * math.pi)
            torso_cy += 7.5 * sq
            torso_sx *= 1.0 + 0.06 * sq
            torso_sy *= 1.0 - 0.08 * sq

        if state == "eat":
            chew = 0.5 - 0.5 * math.cos(self._eat_time * math.tau * 2.4)
            torso_cy += 5.0 + 1.8 * chew
            torso_motion_angle += 13.5 + 3.0 * chew
        elif state == "pet_purr":
            purr_vib = math.sin(self._time * 16.0)
            torso_cy += 1.5 + 0.8 * purr_vib
            torso_sx += 0.020
            torso_sy -= 0.016
            torso_motion_angle += 1.4 * math.sin(self._time * 3.6)
        elif state == "paw_swat":
            p = min(1.0, self._swat_time / 0.85)
            env = math.sin(math.pi * p)
            torso_cy -= 3.5 * env
            torso_motion_angle -= 5.0 * env
        elif state in ("drag", "leap"):
            torso_cy -= 10.0
            torso_motion_angle += max(-14.0, min(14.0, self._drag_sway * 0.42))

        torso_render_angle = TORSO_BASE_ANGLE_DEG + torso_motion_angle

        def attach(local_dx: float, local_dy: float) -> Tuple[float, float]:
            ox, oy = _rotate_offset(local_dx * torso_sx, local_dy * torso_sy, torso_motion_angle)
            return torso_cx + ox, torso_cy + oy

        # --- 1. Four Legs ---
        h_near_x, h_near_y = attach(-40.0 + 4.0 * sb - 4.0 * stretch_env, 23.0 + 2.0 * sb)
        h_far_x, h_far_y = attach(-18.0 + 4.0 * sb - 4.0 * stretch_env, 21.0 + 2.0 * sb)
        f_near_x, f_near_y = attach(24.0 - 4.0 * sb + 8.0 * stretch_env, 23.0 - 2.0 * sb + 8.0 * stretch_env)
        f_far_x, f_far_y = attach(37.0 - 3.0 * sb + 8.0 * stretch_env, 21.0 - 2.0 * sb + 8.0 * stretch_env)

        if state not in ("drag", "leap"):
            f_near_y = min(f_near_y, 244.0 + 12.0 * stretch_env)
            f_far_y = min(f_far_y, 242.5 + 12.0 * stretch_env)
            h_near_y = min(h_near_y, 244.0 + 6.0 * sb)
            h_far_y = min(h_far_y, 242.5 + 6.0 * sb)

        f_near_ang = _lerp(-2.0, 2.0, sb) - 34.0 * stretch_env
        f_far_ang = _lerp(4.0, 7.0, sb) - 30.0 * stretch_env
        h_near_ang = _lerp(2.0, -30.0, sb) + 8.0 * stretch_env
        h_far_ang = _lerp(-4.0, -35.0, sb) + 6.0 * stretch_env
        f_near_lift = f_far_lift = h_near_lift = h_far_lift = 0.0

        if wb > 0.001:
            ph_fn = self._walk_phase
            ph_hf = self._walk_phase + 0.16 * math.tau
            ph_ff = self._walk_phase + 0.50 * math.tau
            ph_hn = self._walk_phase + 0.66 * math.tau

            f_near_ang = _lerp(f_near_ang, -25.0 * math.sin(ph_fn), wb)
            f_far_ang = _lerp(f_far_ang, -25.0 * math.sin(ph_ff), wb)
            h_near_ang = _lerp(h_near_ang, -23.0 * math.sin(ph_hn), wb)
            h_far_ang = _lerp(h_far_ang, -23.0 * math.sin(ph_hf), wb)

            f_near_lift = 9.0 * max(0.0, math.cos(ph_fn)) * wb
            f_far_lift = 9.0 * max(0.0, math.cos(ph_ff)) * wb
            h_near_lift = 7.5 * max(0.0, math.cos(ph_hn)) * wb
            h_far_lift = 7.5 * max(0.0, math.cos(ph_hf)) * wb

        if state in ("drag", "leap"):
            kick = math.sin(self._time * 11.0)
            f_near_ang = self._drag_sway * 1.05 + 13.0 * kick
            f_far_ang = self._drag_sway * 0.95 - 13.0 * kick
            h_near_ang = self._drag_sway * 1.15 - 10.0 * kick
            h_far_ang = self._drag_sway * 1.00 + 10.0 * kick
            f_near_y += 4.0
            f_far_y += 4.0
            h_near_y += 5.0
            h_far_y += 5.0

        front_spec = DEFAULT_RIG_SPEC["front_leg"]
        front_sprite = "front_leg"
        draw_order = DRAW_ORDER
        if state == "paw_swat":
            front_spec = DEFAULT_RIG_SPEC["paw_swat"]
            front_sprite = "paw_swat"
            draw_order = SWAT_DRAW_ORDER
            p = min(1.0, self._swat_time / 0.85)
            env = math.sin(math.pi * p)
            bat = math.sin(3.0 * math.pi * p) * env
            f_near_x, f_near_y = attach(18.0 + 8.0 * env, 29.0 - 6.0 * env)
            f_near_ang = 12.0 - 17.0 * env + 18.0 * bat
            f_near_lift = 0.0
        elif state == "groom":
            front_spec = DEFAULT_RIG_SPEC["paw_swat"]
            front_sprite = "paw_swat"
            draw_order = SWAT_DRAW_ORDER
            # Tuck paw snugly up near muzzle/cheek and bob gently while licking & rubbing
            f_near_x, f_near_y = attach(16.0, 20.0 - 10.0 * groom_env - 4.0 * groom_bob)
            f_near_ang = -6.0 - 14.0 * groom_env - 8.0 * groom_bob
            f_near_lift = 0.0

        # --- 2. Tail ---
        tail_x, tail_y = attach(-52.0, -6.0 + 12.0 * sb - 6.0 * stretch_env)
        if state == "stretch":
            tail_quiver = 4.5 * math.sin(self._stretch_time * 24.0) * stretch_env
            tail_ang = 24.0 * stretch_env + tail_quiver
        elif state == "shake":
            tail_ang = 10.0 + 12.0 * shake_wave
        elif state == "walk":
            tail_ang = 10.0 + 14.0 * math.sin(self._walk_phase - 0.6)
        elif state == "eat":
            tail_ang = 10.0 + 20.0 * math.sin(self._eat_time * math.tau * 2.4)
        elif state in ("pet_purr", "groom"):
            tail_ang = -12.0 * sb + 10.0 * math.sin(self._time * 3.2)
        elif state in ("drag", "leap"):
            tail_ang = -14.0 + self._drag_sway * 1.30 + 8.0 * math.sin(self._time * 9.0)
        else:
            tail_ang = _lerp(10.0, -14.0, sb) + 8.5 * math.sin(self._time * 2.0 - 0.8)

        # --- 3. Cape ---
        cape_x, cape_y = attach(42.0, -30.0)
        cape_ang = CAPE_BASE_ANGLE_DEG + torso_motion_angle * 0.72 + self._drag_sway * 0.60 + 7.0 * shake_wave
        if wb > 0.001:
            cape_ang += (4.5 + 3.8 * math.sin(self._walk_phase * 2.0 - 1.0)) * wb
        elif state == "eat":
            cape_ang += 4.0
        else:
            cape_ang += 1.2 * math.sin(self._time * 2.4 - 0.5)

        # --- 4. Head ---
        head_x, head_y = attach(48.0, -34.0)
        head_y += self._look_nod_y
        inherited_torso = torso_motion_angle * (0.12 if sb > 0.2 else 0.55)
        head_ang = inherited_torso + self._look_angle

        if state == "stretch":
            head_sprite = "head_purr"
            head_x += 4.0 * stretch_env
            head_y += 12.0 * stretch_env
            head_ang = 12.0 * stretch_env
        elif state == "shake":
            head_sprite = "head_purr" if abs(shake_wave) > 0.35 else "head_alert"
            head_ang = 14.0 * shake_wave
            head_x += 3.0 * shake_wave
        elif state == "groom":
            # First half: cute pink tongue licking paw (head_eat); second half: cozy cheek/ear rub (head_purr)
            head_sprite = "head_eat" if (groom_phase < 0.52) else "head_purr"
            head_ang = 9.0 * groom_env + 7.5 * groom_bob
            head_x += 3.0 * groom_bob
            head_y += 6.0 * groom_env + 4.0 * groom_bob
        elif state == "pet_purr":
            head_sprite = "head_purr"
            head_ang += 5.0 * math.sin(self._time * 3.8)
            head_x += 2.0 * math.sin(self._time * 3.8)
            head_y += 1.5
        elif state == "eat":
            head_sprite = "head_eat"
            chew = 0.5 - 0.5 * math.cos(self._eat_time * math.tau * 2.4)
            head_ang = torso_motion_angle + 8.0 + 6.5 * chew
            head_x += 4.0
            head_y += 4.0 + 3.5 * chew
        elif state == "paw_swat":
            head_sprite = "head_curious"
            p = min(1.0, self._swat_time / 0.85)
            head_ang += -4.5 * math.sin(math.pi * p)
        else:
            if is_blinking:
                head_sprite = "head_purr"
            elif cursor_active:
                head_sprite = "head_curious"
            else:
                head_sprite = "head_alert"
            curious_wave = math.sin(self._time * 0.75) ** 3 * 3.2
            head_ang += 1.4 * math.sin(self._time * 1.9 + 0.4) + curious_wave

        # --- 5. Crown ---
        cr_dx, cr_dy = _rotate_offset(4.0, -56.0 + self._crown_bob, head_ang)
        crown_x = head_x + cr_dx
        crown_y = head_y + cr_dy
        crown_ang = head_ang + CROWN_LEVEL_OFFSET_DEG + self._crown_tilt + 9.0 * shake_wave

        def make_bone(
            slot: str,
            spec: PartSlotSpec,
            sprite: str,
            x: float,
            y: float,
            ang: float,
            sx: float = 1.0,
            sy: float = 1.0,
        ) -> BoneTransform:
            return BoneTransform(
                slot=slot,
                sprite_name=sprite,
                x=x,
                y=y,
                angle_deg=ang,
                scale_x=sx,
                scale_y=sy,
                width=spec.width,
                height=spec.height,
                pivot_x=spec.pivot_x,
                pivot_y=spec.pivot_y,
            )

        parts: Dict[str, BoneTransform] = {
            "tail": make_bone("tail", DEFAULT_RIG_SPEC["tail"], "tail", tail_x, tail_y, tail_ang),
            "far_hind_leg": make_bone(
                "far_hind_leg", DEFAULT_RIG_SPEC["far_hind_leg"], "far_hind_leg", h_far_x, h_far_y - h_far_lift, h_far_ang
            ),
            "far_front_leg": make_bone(
                "far_front_leg", DEFAULT_RIG_SPEC["far_front_leg"], "far_front_leg", f_far_x, f_far_y - f_far_lift, f_far_ang
            ),
            "torso": make_bone(
                "torso", DEFAULT_RIG_SPEC["torso"], "torso", torso_cx, torso_cy, torso_render_angle, torso_sx, torso_sy
            ),
            "hind_leg": make_bone(
                "hind_leg", DEFAULT_RIG_SPEC["hind_leg"], "hind_leg", h_near_x, h_near_y - h_near_lift, h_near_ang
            ),
            "front_leg": make_bone(
                "front_leg", front_spec, front_sprite, f_near_x, f_near_y - f_near_lift, f_near_ang
            ),
            "cape": make_bone("cape", DEFAULT_RIG_SPEC["cape"], "cape", cape_x, cape_y, cape_ang),
            "head": make_bone("head", DEFAULT_RIG_SPEC["head"], head_sprite, head_x, head_y, head_ang),
            "crown": make_bone("crown", DEFAULT_RIG_SPEC["crown"], "crown", crown_x, crown_y, crown_ang),
        }

        return RigPose(
            state=state,
            facing_right=facing_right,
            parts=parts,
            draw_order=draw_order,
            facing_scale_x=render_facing_scale,
            gaze_x=self._gaze_x,
            gaze_y=self._gaze_y,
        )
