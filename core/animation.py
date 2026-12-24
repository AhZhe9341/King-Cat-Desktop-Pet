from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Dict, List, Optional


DEFAULT_BASE_SIZE = 320


@dataclass(frozen=True)
class ClipSpec:
    """Metadata describing a single animation state clip."""
    name: str
    fps: float = 16.0
    loop: bool = True
    ping_pong: bool = False
    loop_blend_frames: int = 0
    foot_y_ratio: float = 0.96
    walk_px_per_cycle: float = 0.0
    render_scale: float = 1.0
    allow_flip: bool = True
    next_state: Optional[str] = None
    align: str = "bottom"  # "bottom" or "center"


@dataclass(frozen=True)
class FrameBlend:
    """Describes the exact frame(s) and linear blend weight to render for a tick."""
    primary_index: int
    secondary_index: Optional[int] = None
    secondary_weight: float = 0.0


@dataclass
class AnimationManifest:
    base_size: int = DEFAULT_BASE_SIZE
    clips: Dict[str, ClipSpec] = field(default_factory=dict)

    def get_clip(self, state_name: str) -> ClipSpec:
        if state_name in self.clips:
            return self.clips[state_name]
        return default_clips().get(state_name, ClipSpec(name=state_name))


def default_clips() -> Dict[str, ClipSpec]:
    return {
        "idle": ClipSpec(
            name="idle",
            fps=14.0,
            loop=True,
            ping_pong=False,
            loop_blend_frames=5,
            foot_y_ratio=0.96,
            render_scale=0.96,
            allow_flip=False,
        ),
        "walk": ClipSpec(
            name="walk",
            fps=16.0,
            loop=True,
            ping_pong=False,
            loop_blend_frames=4,
            foot_y_ratio=0.96,
            walk_px_per_cycle=380.0,
            render_scale=1.30,
            allow_flip=True,
        ),
        "pet_purr": ClipSpec(
            name="pet_purr",
            fps=14.0,
            loop=True,
            ping_pong=False,
            loop_blend_frames=5,
            foot_y_ratio=0.96,
            render_scale=1.05,
            allow_flip=False,
        ),
        "paw_swat": ClipSpec(
            name="paw_swat",
            fps=26.0,
            loop=False,
            ping_pong=False,
            loop_blend_frames=0,
            foot_y_ratio=0.96,
            render_scale=1.00,
            allow_flip=True,
            next_state="idle",
        ),
        "eat": ClipSpec(
            name="eat",
            fps=14.0,
            loop=True,
            ping_pong=False,
            loop_blend_frames=3,
            foot_y_ratio=0.96,
            render_scale=1.00,
            allow_flip=True,
        ),
        "sleep": ClipSpec(
            name="sleep",
            fps=10.0,
            loop=True,
            ping_pong=False,
            loop_blend_frames=5,
            foot_y_ratio=0.96,
            render_scale=1.05,
            allow_flip=False,
        ),
        "drag": ClipSpec(
            name="drag",
            fps=14.0,
            loop=True,
            foot_y_ratio=0.96,
            render_scale=0.96,
            allow_flip=False,
            align="center",
        ),
        "leap": ClipSpec(
            name="leap",
            fps=16.0,
            loop=True,
            foot_y_ratio=0.96,
            render_scale=1.25,
            allow_flip=True,
            align="center",
        ),
        "crouch": ClipSpec(
            name="crouch",
            fps=16.0,
            loop=False,
            foot_y_ratio=0.96,
            render_scale=0.96,
            allow_flip=False,
            next_state="idle",
        ),
    }


def load_manifest(manifest_path: str) -> AnimationManifest:
    """Load assets/manifest.json with graceful fallback to safe defaults."""
    clips = default_clips()
    if not manifest_path or not os.path.exists(manifest_path):
        return AnimationManifest(base_size=DEFAULT_BASE_SIZE, clips=clips)

    try:
        with open(manifest_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError, TypeError):
        return AnimationManifest(base_size=DEFAULT_BASE_SIZE, clips=clips)

    if not isinstance(raw, dict):
        return AnimationManifest(base_size=DEFAULT_BASE_SIZE, clips=clips)

    base_size = int(raw.get("base_size", DEFAULT_BASE_SIZE))
    if base_size <= 0:
        base_size = DEFAULT_BASE_SIZE

    raw_clips = raw.get("clips", {})
    if isinstance(raw_clips, dict):
        for name, cfg in raw_clips.items():
            if not isinstance(cfg, dict):
                continue
            base = clips.get(name, ClipSpec(name=name))
            fps = float(cfg.get("fps", base.fps))
            render_scale = float(cfg.get("render_scale", base.render_scale))
            blend_frames = max(0, int(cfg.get("loop_blend_frames", base.loop_blend_frames)))
            clips[name] = ClipSpec(
                name=name,
                fps=fps if fps > 0 else base.fps,
                loop=bool(cfg.get("loop", base.loop)),
                ping_pong=bool(cfg.get("ping_pong", base.ping_pong)),
                loop_blend_frames=blend_frames,
                foot_y_ratio=float(cfg.get("foot_y_ratio", base.foot_y_ratio)),
                walk_px_per_cycle=float(cfg.get("walk_px_per_cycle", base.walk_px_per_cycle)),
                render_scale=render_scale if render_scale > 0.1 else base.render_scale,
                allow_flip=bool(cfg.get("allow_flip", base.allow_flip)),
                next_state=cfg.get("next_state", base.next_state),
                align=str(cfg.get("align", base.align)),
            )

    return AnimationManifest(base_size=base_size, clips=clips)


def compute_walk_speed(
    spec: ClipSpec,
    frame_count: int,
    display_size: int,
    base_size: int = DEFAULT_BASE_SIZE,
) -> float:
    """Compute horizontal speed (px/s) locked to walk cycle stride to prevent foot sliding."""
    if spec.walk_px_per_cycle <= 0.0 or frame_count <= 0 or spec.fps <= 0.0 or display_size <= 0:
        return 0.0
    cycle_seconds = frame_count / spec.fps
    scaled_stride = spec.walk_px_per_cycle * (display_size / float(base_size))
    return scaled_stride / cycle_seconds


def discover_frame_files(frames_root: str, state_name: str) -> List[str]:
    """Return sorted frame paths (.webp preferred, .png fallback) for a state directory."""
    state_dir = os.path.join(frames_root, state_name)
    if not os.path.isdir(state_dir):
        return []
    exts = (".webp", ".png")
    return [
        os.path.join(state_dir, fn)
        for fn in sorted(os.listdir(state_dir))
        if os.path.splitext(fn)[1].lower() in exts
    ]


class ClipPlayer:
    """Framework-agnostic frame index controller supporting seamless forward loop crossfade,
    oneshot playback, and optional ping-pong."""

    def __init__(self, spec: ClipSpec, frame_count: int):
        self.spec = spec
        self.frame_count = max(1, int(frame_count))
        self.frame_index = 0
        self.finished = False
        self._accum = 0.0
        self._step_dir = 1
        self._has_wrapped = False

    @property
    def _blend_len(self) -> int:
        if (
            not self.spec.loop
            or self.spec.ping_pong
            or self.spec.loop_blend_frames <= 0
            or self.frame_count < 3
        ):
            return 0
        return min(self.spec.loop_blend_frames, self.frame_count // 3)

    @property
    def effective_frame_count(self) -> int:
        return max(1, self.frame_count - self._blend_len)

    def reset(self, spec: Optional[ClipSpec] = None, frame_count: Optional[int] = None) -> None:
        if spec is not None:
            self.spec = spec
        if frame_count is not None:
            self.frame_count = max(1, int(frame_count))
        self.frame_index = 0
        self.finished = False
        self._accum = 0.0
        self._step_dir = 1
        self._has_wrapped = False

    def current_blend(self) -> FrameBlend:
        """Return the current frame index and optional forward loop cross-dissolve partner."""
        k = self._blend_len
        if k > 0 and self._has_wrapped and self.frame_index < k:
            tail_idx = self.frame_count - k + self.frame_index
            head_idx = self.frame_index
            weight = (self.frame_index + 1) / float(k + 1)
            return FrameBlend(
                primary_index=tail_idx,
                secondary_index=head_idx,
                secondary_weight=weight,
            )
        return FrameBlend(primary_index=self.frame_index)

    def advance(self, dt: float) -> bool:
        """Advance playback by dt seconds. Returns True when a non-looping clip finishes."""
        if dt <= 0.0 or self.frame_count <= 1 or self.spec.fps <= 0.0:
            return self.finished

        if self.finished and not self.spec.loop:
            return True

        step_t = 1.0 / self.spec.fps
        self._accum += dt
        steps = int(self._accum / step_t)
        if steps <= 0:
            return False
        self._accum -= steps * step_t

        eff_count = self.effective_frame_count

        for _ in range(steps):
            if self.spec.loop:
                if self.spec.ping_pong:
                    next_idx = self.frame_index + self._step_dir
                    if next_idx >= self.frame_count:
                        self._step_dir = -1
                        next_idx = max(0, self.frame_count - 2)
                    elif next_idx < 0:
                        self._step_dir = 1
                        next_idx = min(self.frame_count - 1, 1)
                    self.frame_index = next_idx
                else:
                    next_idx = self.frame_index + 1
                    if next_idx >= eff_count:
                        self.frame_index = 0
                        self._has_wrapped = True
                    else:
                        self.frame_index = next_idx
            else:
                if self.frame_index + 1 >= self.frame_count:
                    self.frame_index = self.frame_count - 1
                    self.finished = True
                    return True
                self.frame_index += 1

        return self.finished


def compute_hidpi_pixel_size(
    display_size: int,
    render_scale: float = 1.0,
    dpr: float = 1.0,
    max_source_px: int = 448,
) -> int:
    """Compute physical device pixel size for razor-sharp High-DPI rendering."""
    safe_dpr = max(1.0, min(3.0, float(dpr or 1.0)))
    logical_px = max(64.0, float(display_size) * max(0.5, float(render_scale)))
    return min(max_source_px, max(64, int(round(logical_px * safe_dpr))))
