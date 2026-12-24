import os
import struct
import tempfile
import unittest
import wave

from core.behavior import (
    BehaviorConfig,
    CatBehavior,
    classify_cursor_zone,
)
from tools.gen_purr_audio import generate_purr_wav


class TestMouseInteractionResponsiveness(unittest.TestCase):
    def test_head_and_ears_area_counts_as_on_body_for_petting(self):
        # Cat display_size=180, foot anchor at y=0, cat spans roughly y in [-165..0]
        # Petting top of head/ears (rel_x=10, rel_y_from_foot=-145) must register on_body=True
        on_body, _dist = classify_cursor_zone(rel_x=10.0, rel_y_from_foot=-145.0, display_size=180)
        self.assertTrue(on_body, "Petting the cat's head/ears should register as on_body=True")

        # Petting chest/back (rel_x=-25, rel_y_from_foot=-80) -> on_body=True
        on_body_chest, _ = classify_cursor_zone(rel_x=-25.0, rel_y_from_foot=-80.0, display_size=180)
        self.assertTrue(on_body_chest)

        # Hovering right beside face/paws (rel_x=110, rel_y_from_foot=-85) -> not on_body, within near radius
        on_body_side, dist_side = classify_cursor_zone(rel_x=110.0, rel_y_from_foot=-85.0, display_size=180)
        self.assertFalse(on_body_side)
        self.assertLessEqual(dist_side, 175.0)

    def test_normal_back_and_forth_petting_stroke_triggers_pet_purr(self):
        beh = CatBehavior(config=BehaviorConfig())
        # Realistic gentle mouse petting back-and-forth (~520 px/s) for 0.5s
        for _ in range(10):
            beh.on_pointer_hover(0.05, cursor_speed=520.0, on_body=True, distance=20.0)
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "pet_purr")
        self.assertTrue(beh.wants_purr_audio)

    def test_gentle_teasing_wiggle_near_cat_triggers_paw_swat(self):
        beh = CatBehavior(config=BehaviorConfig())
        # Teasing cursor gently (~260 px/s) beside the cat for 1.1s
        for _ in range(22):
            beh.on_pointer_hover(0.05, cursor_speed=260.0, on_body=False, distance=110.0, cursor_dx=100.0)
            beh.step(0.05, allow_random=False, swat_roll=0.0)
        self.assertEqual(beh.state, "paw_swat")
        self.assertEqual(beh.direction, 1)

    def test_short_tap_on_cat_gives_immediate_interactive_reaction(self):
        beh = CatBehavior(config=BehaviorConfig())
        # First tap triggers playful paw_swat toward tap side
        res1 = beh.on_tap(cursor_dx=-40.0)
        self.assertEqual(res1, "paw_swat")
        self.assertEqual(beh.state, "paw_swat")
        self.assertEqual(beh.direction, -1)

        # Finish swat -> tap again during cooldown gives happy pet_purr burst instead of doing nothing
        beh.on_clip_finished("paw_swat", next_state="idle")
        res2 = beh.on_tap(cursor_dx=20.0)
        self.assertEqual(res2, "pet_purr")
        self.assertEqual(beh.state, "pet_purr")
        self.assertTrue(beh.wants_purr_audio)

    def test_petting_pauses_walking_so_cat_does_not_walk_away_from_cursor(self):
        beh = CatBehavior(config=BehaviorConfig())
        beh.state = "walk"
        beh.on_pointer_hover(0.05, cursor_speed=120.0, on_body=True, distance=15.0)
        beh.step(0.05, allow_random=False)
        self.assertNotEqual(beh.state, "walk")


class TestAudioPyQt6LoopAndAudibility(unittest.TestCase):
    def test_create_qt_sound_backend_passes_int_to_setLoopCount(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "core", "audio.py"), "r", encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn(
            "setLoopCount(QSoundEffect.Loop.Infinite)",
            src,
            "PyQt6 setLoopCount expects int (QSoundEffect.Loop.Infinite.value), not Loop enum!",
        )

    def test_purr_wav_has_warm_laptop_audible_harmonics(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "purr.wav")
            generate_purr_wav(out, duration_sec=2.0, sample_rate=22050)
            with wave.open(out, "rb") as wf:
                frames = wf.readframes(wf.getnframes())
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            fft = np.abs(np.fft.rfft(samples))
            freqs = np.fft.rfftfreq(len(samples), d=1.0 / 22050.0)
            # Energy in 100-350 Hz warm throat band (audible on laptop speakers) must be substantial
            warm_band = float(np.sum(fft[(freqs >= 100.0) & (freqs <= 350.0)] ** 2))
            total_energy = float(np.sum(fft ** 2)) + 1e-9
            self.assertGreater(
                warm_band / total_energy,
                0.25,
                f"Purr WAV warm band (100-350Hz) energy ratio too low ({warm_band/total_energy:.2%}) for laptop speakers!",
            )


if __name__ == "__main__":
    unittest.main()
