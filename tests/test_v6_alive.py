import math
import os
import tempfile
import unittest
import wave

from core.audio import SfxAudioController, MAX_VOLUME_CAP
from core.behavior import BehaviorConfig, CatBehavior, circadian_profile
from core.rig import CatRig


class FakeSfxBackend:
    def __init__(self):
        self.playing = False
        self.volume = 0.0
        self.play_count = 0

    def setLoopCount(self, _count: int) -> None:
        pass

    def setVolume(self, vol: float) -> None:
        self.volume = vol

    def isPlaying(self) -> bool:
        return self.playing

    def play(self) -> None:
        self.playing = True
        self.play_count += 1

    def stop(self) -> None:
        self.playing = False


class TestV6MicroBehaviorsAndCircadian(unittest.TestCase):
    def test_waking_from_sleep_triggers_stretch_then_returns_to_idle(self):
        beh = CatBehavior(config=BehaviorConfig())
        beh.state = "sleep"
        beh.wake_up()
        self.assertEqual(beh.state, "stretch")

        # After ~2.0s stretch completes and returns cleanly to idle
        for _ in range(45):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "idle")

    def test_landing_from_drag_triggers_head_shake_then_returns_to_idle(self):
        beh = CatBehavior(config=BehaviorConfig())
        beh.start_drag()
        beh.release_drag(thrown=True)
        beh.on_landed(hard_impact=False)
        self.assertEqual(beh.state, "shake")

        for _ in range(20):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "idle")

    def test_circadian_profile_makes_late_night_sleepier_than_daytime(self):
        night_sleep_mult, night_walk_mult = circadian_profile(23)
        day_sleep_mult, day_walk_mult = circadian_profile(14)
        self.assertLess(night_sleep_mult, day_sleep_mult)
        self.assertLess(night_walk_mult, day_walk_mult)

        # Behavior injected with late-night hour falls asleep sooner than daytime
        night_beh = CatBehavior(config=BehaviorConfig(sleep_after_sec=25.0), hour_provider=lambda: 23)
        day_beh = CatBehavior(config=BehaviorConfig(sleep_after_sec=25.0), hour_provider=lambda: 14)
        for _ in range(18):
            night_beh.step(1.0, allow_random=False)
            day_beh.step(1.0, allow_random=False)
        self.assertEqual(night_beh.state, "sleep")
        self.assertEqual(day_beh.state, "idle")


class TestV6RigStretchShakeAndSmoothTurn(unittest.TestCase):
    def test_stretch_pose_bows_chest_forward_and_raises_tail(self):
        rig = CatRig()
        p_stand = rig.update(0.04, state="idle", direction=1)
        rig.reset_for_state("stretch")
        for _ in range(18):
            p_stretch = rig.update(0.04, state="stretch", direction=1)

        # Front leg reaches forward (negative angle = leg tips forward-right) and head dips lower
        self.assertLess(p_stretch.parts["front_leg"].angle_deg, p_stand.parts["front_leg"].angle_deg - 15.0)
        self.assertGreater(p_stretch.parts["head"].y, p_stand.parts["head"].y + 12.0)
        self.assertEqual(p_stretch.parts["head"].sprite_name, "head_purr")

    def test_shake_pose_oscillates_head_rapidly_with_damping(self):
        rig = CatRig()
        rig.reset_for_state("shake")
        angles = [rig.update(0.03, state="shake", direction=1).parts["head"].angle_deg for _ in range(18)]
        self.assertGreater(max(angles) - min(angles), 14.0)
        # Early oscillation should be stronger than end damping
        early_amp = max(abs(a) for a in angles[:6])
        late_amp = max(abs(a) for a in angles[-4:])
        self.assertGreater(early_amp, late_amp)

    def test_smooth_turnaround_interpolates_facing_scale_x_instead_of_instant_snap(self):
        rig = CatRig()
        p1 = rig.update(0.02, state="walk", direction=1)
        self.assertAlmostEqual(p1.facing_scale_x, 1.0, places=2)

        # Flip to left (-1): first tick must be mid-turn, not instantly -1.0
        p_mid = rig.update(0.02, state="walk", direction=-1)
        self.assertGreater(p_mid.facing_scale_x, -0.95)
        self.assertLess(p_mid.facing_scale_x, 0.95)

        # Within 0.20s it converges cleanly to -1.0
        for _ in range(10):
            p_end = rig.update(0.02, state="walk", direction=-1)
        self.assertAlmostEqual(p_end.facing_scale_x, -1.0, places=2)


class TestV6MicroSfxAndSlimAssets(unittest.TestCase):
    def test_sfx_controller_respects_volume_cap_and_shared_mute(self):
        munch_b = FakeSfxBackend()
        chirp_b = FakeSfxBackend()
        sfx = SfxAudioController(backends={"munch": munch_b, "chirp": chirp_b}, volume=0.90)
        self.assertLessEqual(sfx.volume, MAX_VOLUME_CAP)

        sfx.play("munch")
        self.assertEqual(munch_b.play_count, 1)
        self.assertLessEqual(munch_b.volume, MAX_VOLUME_CAP)

        sfx.set_muted(True)
        sfx.play("chirp")
        self.assertEqual(chirp_b.play_count, 0)

    def test_generates_valid_munch_and_chirp_wavs(self):
        from tools.gen_sfx_audio import generate_munch_wav, generate_chirp_wav

        with tempfile.TemporaryDirectory() as tmp:
            m_path = generate_munch_wav(os.path.join(tmp, "munch.wav"))
            c_path = generate_chirp_wav(os.path.join(tmp, "chirp.wav"))
            for p in (m_path, c_path):
                self.assertTrue(os.path.exists(p))
                with wave.open(p, "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1)
                    self.assertEqual(wf.getsampwidth(), 2)
                    self.assertGreater(wf.getnframes(), 2000)

    def test_assets_slimmed_under_1mb_without_unused_legacy_frame_dirs(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        frames_dir = os.path.join(root, "assets", "frames")
        # Legacy states replaced by 2D skeletal rig must be removed
        for legacy in ("idle", "walk", "pet_purr", "paw_swat", "eat"):
            self.assertFalse(
                os.path.exists(os.path.join(frames_dir, legacy)),
                f"Unused legacy frames dir assets/frames/{legacy} should be pruned!",
            )
        # Sleep frames + skeletal parts + audio must exist
        self.assertTrue(os.path.isdir(os.path.join(frames_dir, "sleep")))
        self.assertTrue(os.path.isdir(os.path.join(root, "assets", "parts")))

        total_bytes = 0
        for dp, _, fns in os.walk(os.path.join(root, "assets")):
            for fn in fns:
                total_bytes += os.path.getsize(os.path.join(dp, fn))
        self.assertLess(total_bytes, 1_000_000, f"Total assets ({total_bytes/1024:.1f} KB) should be < 1 MB!")


if __name__ == "__main__":
    unittest.main()
