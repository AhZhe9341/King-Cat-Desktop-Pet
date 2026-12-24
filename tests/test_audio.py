import os
import tempfile
import unittest
import wave

from core.audio import PurrAudioController, MAX_VOLUME_CAP, DEFAULT_TARGET_VOLUME
from tools.gen_purr_audio import generate_purr_wav


class FakeSoundBackend:
    def __init__(self):
        self.playing = False
        self.volume = 0.0
        self.loop_count = 0

    def setLoopCount(self, count: int) -> None:
        self.loop_count = count

    def setVolume(self, vol: float) -> None:
        self.volume = vol

    def isPlaying(self) -> bool:
        return self.playing

    def play(self) -> None:
        self.playing = True

    def stop(self) -> None:
        self.playing = False


class TestPurrAudioController(unittest.TestCase):
    def test_enforces_volume_hard_cap(self):
        backend = FakeSoundBackend()
        ctrl = PurrAudioController(backend=backend, target_volume=0.80)
        self.assertLessEqual(ctrl.target_volume, MAX_VOLUME_CAP)
        self.assertLessEqual(DEFAULT_TARGET_VOLUME, 0.18)

    def test_fades_in_when_active_and_fades_out_within_half_second(self):
        backend = FakeSoundBackend()
        ctrl = PurrAudioController(backend=backend, target_volume=0.16, fade_in_sec=0.4, fade_out_sec=0.4)
        ctrl.set_active(True)
        for _ in range(5):
            ctrl.update(0.1)
        self.assertTrue(backend.isPlaying())
        self.assertAlmostEqual(backend.volume, 0.16, places=4)

        ctrl.set_active(False)
        for _ in range(5):
            ctrl.update(0.1)
        self.assertFalse(backend.isPlaying())
        self.assertAlmostEqual(backend.volume, 0.0, places=4)

    def test_mute_silences_immediately_and_blocks_restart(self):
        backend = FakeSoundBackend()
        ctrl = PurrAudioController(backend=backend, target_volume=0.16)
        ctrl.set_active(True)
        ctrl.update(0.5)
        self.assertTrue(backend.isPlaying())

        ctrl.set_muted(True)
        self.assertFalse(backend.isPlaying())
        self.assertEqual(backend.volume, 0.0)

        ctrl.set_active(True)
        ctrl.update(0.5)
        self.assertFalse(backend.isPlaying())

    def test_missing_backend_degrades_safely_without_crashing(self):
        ctrl = PurrAudioController(backend=None)
        ctrl.set_active(True)
        ctrl.update(0.5)
        ctrl.set_muted(True)
        ctrl.set_active(False)
        ctrl.update(0.5)
        self.assertTrue(ctrl.muted)


class TestPurrWavGenerator(unittest.TestCase):
    def test_generates_valid_16bit_mono_pcm_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_path = os.path.join(tmp, "purr_loop.wav")
            generate_purr_wav(out_path, duration_sec=2.0, sample_rate=22050)
            self.assertTrue(os.path.exists(out_path))
            with wave.open(out_path, "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 22050)
                self.assertEqual(wf.getnframes(), 44100)


if __name__ == "__main__":
    unittest.main()
