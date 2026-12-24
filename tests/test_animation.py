import json
import os
import tempfile
import unittest

from core.animation import (
    ClipSpec,
    AnimationManifest,
    ClipPlayer,
    compute_walk_speed,
    load_manifest,
)


class TestComputeWalkSpeed(unittest.TestCase):
    def test_returns_zero_when_stride_or_frames_non_positive(self):
        spec = ClipSpec(name="idle", fps=16.0, loop=True, walk_px_per_cycle=0.0)
        self.assertEqual(compute_walk_speed(spec, frame_count=24, display_size=160), 0.0)

        walk = ClipSpec(name="walk", fps=16.0, loop=True, walk_px_per_cycle=120.0)
        self.assertEqual(compute_walk_speed(walk, frame_count=0, display_size=160), 0.0)

    def test_scales_walk_speed_proportionally_with_display_size(self):
        walk = ClipSpec(name="walk", fps=16.0, loop=True, walk_px_per_cycle=160.0)
        self.assertAlmostEqual(compute_walk_speed(walk, 16, 160), 80.0, places=4)
        self.assertAlmostEqual(compute_walk_speed(walk, 16, 320), 160.0, places=4)

    def test_respects_custom_base_size(self):
        walk = ClipSpec(name="walk", fps=16.0, loop=True, walk_px_per_cycle=200.0)
        self.assertAlmostEqual(compute_walk_speed(walk, 16, 200, base_size=400), 100.0, places=4)


class TestManifestLoading(unittest.TestCase):
    def test_loads_valid_manifest_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = os.path.join(tmp, "manifest.json")
            data = {
                "base_size": 320,
                "clips": {
                    "idle": {"fps": 16, "loop": True, "ping_pong": True, "foot_y_ratio": 0.95},
                    "walk": {"fps": 18, "loop": True, "foot_y_ratio": 0.96, "walk_px_per_cycle": 144},
                    "paw_swat": {"fps": 16, "loop": False, "next_state": "idle"},
                },
            }
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(data, f)

            manifest = load_manifest(mpath)
            self.assertEqual(manifest.base_size, 320)
            self.assertIn("walk", manifest.clips)
            self.assertEqual(manifest.clips["walk"].walk_px_per_cycle, 144.0)
            self.assertTrue(manifest.clips["idle"].ping_pong)
            self.assertFalse(manifest.clips["paw_swat"].loop)
            self.assertEqual(manifest.clips["paw_swat"].next_state, "idle")

    def test_missing_manifest_falls_back_to_safe_defaults(self):
        manifest = load_manifest("/nonexistent/path/manifest.json")
        self.assertIsInstance(manifest, AnimationManifest)
        self.assertIn("idle", manifest.clips)
        self.assertIn("walk", manifest.clips)
        self.assertIn("pet_purr", manifest.clips)
        self.assertIn("paw_swat", manifest.clips)
        self.assertTrue(manifest.clips["idle"].loop)

    def test_malformed_manifest_falls_back_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = os.path.join(tmp, "manifest.json")
            with open(mpath, "w", encoding="utf-8") as f:
                f.write("{invalid json")
            manifest = load_manifest(mpath)
            self.assertIn("idle", manifest.clips)


class TestClipPlayer(unittest.TestCase):
    def test_looping_clip_wraps_around_cleanly(self):
        spec = ClipSpec(name="idle", fps=10.0, loop=True)
        player = ClipPlayer(spec=spec, frame_count=4)
        self.assertEqual(player.frame_index, 0)

        self.assertFalse(player.advance(0.35))
        self.assertEqual(player.frame_index, 3)

        self.assertFalse(player.advance(0.10))
        self.assertEqual(player.frame_index, 0)

    def test_oneshot_clip_clamps_on_last_frame_and_signals_finished(self):
        spec = ClipSpec(name="paw_swat", fps=10.0, loop=False, next_state="idle")
        player = ClipPlayer(spec=spec, frame_count=3)

        self.assertFalse(player.advance(0.15))
        self.assertEqual(player.frame_index, 1)

        self.assertTrue(player.advance(0.25))
        self.assertEqual(player.frame_index, 2)
        self.assertTrue(player.finished)

    def test_single_frame_clip_stays_at_zero_without_crashing(self):
        spec = ClipSpec(name="sleep", fps=16.0, loop=True)
        player = ClipPlayer(spec=spec, frame_count=1)
        self.assertFalse(player.advance(1.0))
        self.assertEqual(player.frame_index, 0)

    def test_ping_pong_loop_reverses_at_endpoints(self):
        spec = ClipSpec(name="idle", fps=10.0, loop=True, ping_pong=True)
        player = ClipPlayer(spec=spec, frame_count=3)
        seq = [player.frame_index]
        for _ in range(6):
            player.advance(0.10)
            seq.append(player.frame_index)
        self.assertEqual(seq, [0, 1, 2, 1, 0, 1, 2])




class TestNaturalAnimationFeatures(unittest.TestCase):
    def test_manifest_parses_render_scale_allow_flip_and_loop_blend(self):
        with tempfile.TemporaryDirectory() as tmp:
            mpath = os.path.join(tmp, "manifest.json")
            data = {
                "base_size": 320,
                "clips": {
                    "idle": {
                        "fps": 14,
                        "loop": True,
                        "ping_pong": False,
                        "loop_blend_frames": 5,
                        "render_scale": 0.96,
                        "allow_flip": False,
                    },
                    "walk": {
                        "fps": 16,
                        "loop": True,
                        "ping_pong": False,
                        "loop_blend_frames": 4,
                        "render_scale": 1.30,
                        "allow_flip": True,
                        "walk_px_per_cycle": 380,
                    },
                },
            }
            with open(mpath, "w", encoding="utf-8") as f:
                json.dump(data, f)

            m = load_manifest(mpath)
            self.assertFalse(m.clips["idle"].ping_pong)
            self.assertFalse(m.clips["idle"].allow_flip)
            self.assertEqual(m.clips["idle"].loop_blend_frames, 5)
            self.assertAlmostEqual(m.clips["idle"].render_scale, 0.96, places=3)
            self.assertAlmostEqual(m.clips["walk"].render_scale, 1.30, places=3)
            self.assertTrue(m.clips["walk"].allow_flip)

    def test_forward_loop_crossfade_never_reverses_and_blends_seam_smoothly(self):
        spec = ClipSpec(name="idle", fps=10.0, loop=True, ping_pong=False, loop_blend_frames=4)
        player = ClipPlayer(spec=spec, frame_count=20)
        # Effective cycle length is 20 - 4 = 16 frames
        self.assertEqual(player.effective_frame_count, 16)

        # First playthrough before wrap: pure frames with no tail ghosting
        b0 = player.current_blend()
        self.assertEqual(b0.primary_index, 0)
        self.assertIsNone(b0.secondary_index)
        self.assertEqual(b0.secondary_weight, 0.0)

        # Advance 16 steps -> wraps once to frame 0, entering the 4-frame tail->head crossfade!
        for _ in range(16):
            player.advance(0.10)

        b_wrap = player.current_blend()
        self.assertEqual(b_wrap.primary_index, 16)   # tail frame immediately following 15
        self.assertEqual(b_wrap.secondary_index, 0)  # head frame fading in
        self.assertAlmostEqual(b_wrap.secondary_weight, 1.0 / 5.0, places=4)

        # Advance 3 more steps -> last blend frame (tail=19, head=3, weight=4/5)
        for _ in range(3):
            player.advance(0.10)
        b_end = player.current_blend()
        self.assertEqual(b_end.primary_index, 19)
        self.assertEqual(b_end.secondary_index, 3)
        self.assertAlmostEqual(b_end.secondary_weight, 4.0 / 5.0, places=4)

        # Advance 1 more step -> pure frame 4 (continues directly after 3)
        player.advance(0.10)
        b_post = player.current_blend()
        self.assertEqual(b_post.primary_index, 4)
        self.assertIsNone(b_post.secondary_index)
        self.assertEqual(b_post.secondary_weight, 0.0)


if __name__ == "__main__":
    unittest.main()
