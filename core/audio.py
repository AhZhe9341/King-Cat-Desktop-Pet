from __future__ import annotations

import os
from typing import Any, Optional


DEFAULT_TARGET_VOLUME = 0.18
MAX_VOLUME_CAP = 0.25


def create_qt_sound_backend(wav_path: str) -> Optional[Any]:
    """Create a PyQt6 QSoundEffect backend for looping purr audio; return None on any error."""
    if not wav_path or not os.path.exists(wav_path):
        return None
    try:
        from PyQt6.QtCore import QUrl
        from PyQt6.QtMultimedia import QSoundEffect

        effect = QSoundEffect()
        effect.setSource(QUrl.fromLocalFile(os.path.abspath(wav_path)))
        # PyQt6 QSoundEffect.setLoopCount expects an int (-2 == Infinite), not a Loop enum
        infinite_val = getattr(QSoundEffect.Loop.Infinite, "value", -2)
        effect.setLoopCount(int(infinite_val))
        effect.setVolume(0.0)
        return effect
    except Exception:
        return None


class PurrAudioController:
    """Smooth fade-in / fade-out controller with strict volume cap and instant mute."""

    def __init__(
        self,
        backend: Optional[Any] = None,
        target_volume: float = DEFAULT_TARGET_VOLUME,
        fade_in_sec: float = 0.40,
        fade_out_sec: float = 0.45,
    ):
        self._backend = backend
        self.target_volume = max(0.0, min(MAX_VOLUME_CAP, float(target_volume)))
        self.fade_in_sec = max(0.05, float(fade_in_sec))
        self.fade_out_sec = max(0.05, float(fade_out_sec))

        self.muted: bool = False
        self.active: bool = False
        self.current_volume: float = 0.0

    @classmethod
    def from_wav(
        cls,
        wav_path: str,
        target_volume: float = DEFAULT_TARGET_VOLUME,
        fade_in_sec: float = 0.40,
        fade_out_sec: float = 0.45,
    ) -> "PurrAudioController":
        backend = create_qt_sound_backend(wav_path)
        return cls(
            backend=backend,
            target_volume=target_volume,
            fade_in_sec=fade_in_sec,
            fade_out_sec=fade_out_sec,
        )

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        if self.muted:
            self.current_volume = 0.0
            self._safe_set_volume(0.0)
            self._safe_stop()

    def toggle_mute(self) -> bool:
        self.set_muted(not self.muted)
        return self.muted

    def set_active(self, active: bool) -> None:
        self.active = bool(active)
        if self.active and not self.muted and self._backend is not None:
            if not self._safe_is_playing():
                self._safe_set_volume(self.current_volume)
                self._safe_play()

    def update(self, dt: float) -> None:
        if dt <= 0.0 or self._backend is None:
            return

        if self.muted:
            if self._safe_is_playing():
                self._safe_set_volume(0.0)
                self._safe_stop()
            self.current_volume = 0.0
            return

        if self.active:
            if not self._safe_is_playing():
                self._safe_set_volume(self.current_volume)
                self._safe_play()
            step = (self.target_volume / self.fade_in_sec) * dt
            self.current_volume = min(self.target_volume, self.current_volume + step)
            self._safe_set_volume(self.current_volume)
        else:
            if self.current_volume > 0.0:
                step = (self.target_volume / self.fade_out_sec) * dt
                self.current_volume = max(0.0, self.current_volume - step)
                self._safe_set_volume(self.current_volume)
            if self.current_volume <= 0.0005 and self._safe_is_playing():
                self.current_volume = 0.0
                self._safe_set_volume(0.0)
                self._safe_stop()

    def _safe_is_playing(self) -> bool:
        try:
            return bool(self._backend and self._backend.isPlaying())
        except Exception:
            return False

    def _safe_play(self) -> None:
        try:
            if self._backend:
                self._backend.play()
        except Exception:
            pass

    def _safe_stop(self) -> None:
        try:
            if self._backend:
                self._backend.stop()
        except Exception:
            pass

    def _safe_set_volume(self, vol: float) -> None:
        try:
            if self._backend:
                self._backend.setVolume(max(0.0, min(MAX_VOLUME_CAP, float(vol))))
        except Exception:
            pass
def create_qt_oneshot_backend(wav_path: str) -> Optional[Any]:
    """Create a one-shot PyQt6 QSoundEffect backend for gentle daily micro-SFX; return None on error."""
    if not wav_path or not os.path.exists(wav_path):
        return None
    try:
        from PyQt6.QtCore import QUrl
        from PyQt6.QtMultimedia import QSoundEffect

        effect = QSoundEffect()
        effect.setSource(QUrl.fromLocalFile(os.path.abspath(wav_path)))
        effect.setLoopCount(1)
        effect.setVolume(0.0)
        return effect
    except Exception:
        return None


class SfxAudioController:
    """One-shot micro-SFX player sharing strict volume cap and mute switch with PurrAudioController."""

    def __init__(
        self,
        backends: Optional[dict[str, Any]] = None,
        volume: float = 0.16,
    ) -> None:
        self._backends: dict[str, Any] = dict(backends or {})
        self.volume = max(0.0, min(MAX_VOLUME_CAP, float(volume)))
        self.muted: bool = False

    @classmethod
    def from_audio_dir(cls, audio_dir: str, volume: float = 0.16) -> "SfxAudioController":
        backends: dict[str, Any] = {}
        for name in ("munch", "chirp"):
            p = os.path.join(audio_dir, f"{name}.wav")
            b = create_qt_oneshot_backend(p)
            if b is not None:
                backends[name] = b
        return cls(backends=backends, volume=volume)

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        if self.muted:
            for b in self._backends.values():
                try:
                    b.setVolume(0.0)
                    b.stop()
                except Exception:
                    pass

    def play(self, name: str) -> None:
        if self.muted:
            return
        b = self._backends.get(name)
        if b is None:
            return
        try:
            b.setVolume(self.volume)
            b.play()
        except Exception:
            pass
