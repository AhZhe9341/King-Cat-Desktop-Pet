import os
import tempfile
import unittest

from core.animation import compute_hidpi_pixel_size
from core.behavior import BehaviorConfig, CatBehavior
from core.rig import compute_rig_repaint_interval
from core.settings import (
    PetSettings,
    SingleInstanceGuard,
    choose_fish_drop_x,
    clamp_restored_position,
    load_settings,
    save_settings,
)


class TestFishTreatFeedingFlow(unittest.TestCase):
    def test_dropping_fish_wakes_sleeping_cat_walks_to_fish_eats_and_purrs(self):
        beh = CatBehavior(config=BehaviorConfig())
        beh.state = "sleep"

        beh.drop_fish(fish_x=600.0, cat_x=800.0)
        self.assertTrue(beh.has_fish)
        self.assertEqual(beh.state, "walk")
        self.assertEqual(beh.direction, -1)
        self.assertGreater(beh.walk_speed_multiplier, 1.1)

        beh.update_fish_chase(cat_x=660.0, dt=0.1)
        self.assertEqual(beh.state, "walk")

        beh.update_fish_chase(cat_x=612.0, dt=0.1)
        self.assertEqual(beh.state, "eat")

        for _ in range(18):
            beh.step(0.1, allow_random=False)
        self.assertFalse(beh.has_fish)
        self.assertEqual(beh.state, "pet_purr")


class TestSettingsPersistenceAndHiDPI(unittest.TestCase):
    def test_settings_roundtrip_and_corrupt_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "settings.json")
            s = PetSettings(
                display_size=224,
                muted=True,
                window_perch_enabled=False,
                click_through=True,
                auto_hide_fullscreen=False,
                last_x=1420,
                last_y=840,
            )
            save_settings(s, cfg_path)
            loaded = load_settings(cfg_path)
            self.assertEqual(loaded.display_size, 224)
            self.assertTrue(loaded.muted)
            self.assertFalse(loaded.window_perch_enabled)
            self.assertTrue(loaded.click_through)
            self.assertFalse(loaded.auto_hide_fullscreen)
            self.assertEqual(loaded.last_x, 1420)
            self.assertEqual(loaded.last_y, 840)

            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("{broken json")
            fallback = load_settings(cfg_path)
            self.assertEqual(fallback.display_size, 180)
            self.assertFalse(fallback.muted)

    def test_compute_hidpi_pixel_size_scales_sharply_for_fractional_dpr(self):
        self.assertEqual(compute_hidpi_pixel_size(180, render_scale=1.0, dpr=1.5), 270)
        self.assertEqual(compute_hidpi_pixel_size(180, render_scale=1.2, dpr=1.25), 270)

    def test_clamps_restored_position_safely_within_screen(self):
        rx, ry = clamp_restored_position(1420, 840, 240, 210, 0, 0, 1920, 1040)
        self.assertEqual((rx, ry), (1420.0, 830.0))
        cx, cy = clamp_restored_position(3200, -400, 240, 210, 0, 0, 1920, 1040)
        self.assertLessEqual(cx, 1920 - 240)
        self.assertGreaterEqual(cx, 0)
        self.assertGreaterEqual(cy, 0)


class TestFishDropPlacementAndSingleInstance(unittest.TestCase):
    def test_choose_fish_drop_x_picks_reachable_spot_toward_roomier_side(self):
        fx_left = choose_fish_drop_x(cat_cx=1720.0, min_cx=120.0, max_cx=1800.0, distance=200.0)
        self.assertLess(fx_left, 1650.0)
        self.assertGreaterEqual(fx_left, 120.0)

        fx_right = choose_fish_drop_x(cat_cx=180.0, min_cx=120.0, max_cx=1800.0, distance=200.0)
        self.assertGreater(fx_right, 250.0)
        self.assertLessEqual(fx_right, 1800.0)

    def test_single_instance_guard_detects_duplicate_and_releases_cleanly(self):
        guard = SingleInstanceGuard(name="TestMutex_KingCat")
        self.assertTrue(guard.acquire())
        guard.release()

        dup_guard = SingleInstanceGuard(
            name="TestMutex_KingCat",
            _win32_creator=lambda _name: (12345, 183),
            _win32_closer=lambda _h: None,
        )
        self.assertFalse(dup_guard.acquire())
        dup_guard.release()

    def test_adaptive_repaint_interval_throttles_calm_idle_to_25hz_and_keeps_active_50hz(self):
        self.assertAlmostEqual(compute_rig_repaint_interval("walk", False, False), 0.02, places=3)
        self.assertAlmostEqual(compute_rig_repaint_interval("paw_swat", False, False), 0.02, places=3)
        self.assertAlmostEqual(compute_rig_repaint_interval("idle", True, False), 0.02, places=3)
        self.assertAlmostEqual(compute_rig_repaint_interval("idle", False, True), 0.02, places=3)
        self.assertAlmostEqual(compute_rig_repaint_interval("idle", False, False), 0.04, places=3)
        self.assertAlmostEqual(compute_rig_repaint_interval("pet_purr", False, False), 0.04, places=3)


if __name__ == "__main__":
    unittest.main()
