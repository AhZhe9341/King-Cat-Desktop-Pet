"""Pure-Python bouncy toy physics for King Cat Desktop Pet."""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass
class YarnBall:
    """Elastic rolling & bouncing yarn ball toy that the cat chases and bats across the taskbar."""

    radius: float = 15.0
    gravity: float = 1450.0
    bounce_restitution: float = 0.62
    wall_restitution: float = 0.78
    rolling_friction: float = 1.65
    max_lifetime_sec: float = 28.0

    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    spin_deg: float = 0.0
    active: bool = False
    age_sec: float = 0.0
    bats_count: int = 0

    def spawn(self, x: float, y: float, vx: float = 140.0, vy: float = -220.0) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.spin_deg = 0.0
        self.active = True
        self.age_sec = 0.0
        self.bats_count = 0

    def dismiss(self) -> None:
        self.active = False
        self.vx = 0.0
        self.vy = 0.0

    def bat(self, direction: int, power: float = 1.0) -> None:
        """Apply a playful paw-swat impulse sending the yarn ball bouncing away."""
        d = 1.0 if direction >= 0 else -1.0
        p = max(0.7, min(1.4, float(power)))
        self.vx = d * (310.0 + 45.0 * (self.bats_count % 3)) * p
        self.vy = -(260.0 + 35.0 * (self.bats_count % 2)) * p
        self.age_sec = 0.0  # Keep ball alive while actively played with
        self.bats_count += 1

    def step(self, dt: float, floor_y: float, min_x: float, max_x: float) -> bool:
        """Advance physics by dt seconds. Returns True while active."""
        if not self.active or dt <= 0.0:
            return self.active

        dt = min(0.06, float(dt))
        self.age_sec += dt
        if self.age_sec >= self.max_lifetime_sec and abs(self.vx) < 12.0:
            self.active = False
            return False

        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt

        # Floor bounce & rolling drag
        ground_y = float(floor_y) - self.radius
        if self.y >= ground_y:
            self.y = ground_y
            if abs(self.vy) > 55.0:
                self.vy = -abs(self.vy) * self.bounce_restitution
            else:
                self.vy = 0.0
            # Rolling friction only when touching ground
            drag = max(0.0, 1.0 - self.rolling_friction * dt)
            self.vx *= drag
            if abs(self.vx) < 4.0:
                self.vx = 0.0

        # Screen-edge elastic rebound
        lo_x = float(min_x) + self.radius
        hi_x = max(lo_x, float(max_x) - self.radius)
        if self.x <= lo_x:
            self.x = lo_x
            self.vx = abs(self.vx) * self.wall_restitution
        elif self.x >= hi_x:
            self.x = hi_x
            self.vx = -abs(self.vx) * self.wall_restitution

        # Roll rotation matches horizontal travel arc
        if abs(self.vx) > 0.5:
            self.spin_deg = (self.spin_deg + math.degrees((self.vx * dt) / max(4.0, self.radius))) % 360.0

        return self.active
