import unittest

from core.behavior import (
    CatBehavior,
    BehaviorConfig,
    RectBox,
    is_in_central_workspace,
    clamp_outside_workspace_x,
)


class TestWorkspaceAvoidance(unittest.TestCase):
    def test_detects_points_inside_central_60_percent_workspace(self):
        screen = RectBox(left=0, top=0, width=1000, height=1000)
        self.assertTrue(is_in_central_workspace(500, 500, screen))
        self.assertTrue(is_in_central_workspace(250, 750, screen))
        self.assertFalse(is_in_central_workspace(500, 920, screen))
        self.assertFalse(is_in_central_workspace(100, 500, screen))
        self.assertFalse(is_in_central_workspace(900, 500, screen))

    def test_clamps_mid_height_target_x_outside_central_workspace(self):
        screen = RectBox(left=0, top=0, width=1000, height=1000)
        clamped = clamp_outside_workspace_x(450, 500, screen, min_x=40, max_x=960)
        self.assertFalse(is_in_central_workspace(clamped, 500, screen))

        bottom_x = clamp_outside_workspace_x(450, 920, screen, min_x=40, max_x=960)
        self.assertEqual(bottom_x, 450)


class TestCatBehaviorStateMachine(unittest.TestCase):
    def setUp(self):
        self.cfg = BehaviorConfig(
            sleep_after_sec=25.0,
            pet_trigger_sec=0.6,
            pet_release_sec=0.5,
            swat_hover_min_sec=1.5,
            swat_cooldown_sec=8.0,
            swat_near_radius=120.0,
        )
        self.beh = CatBehavior(config=self.cfg)

    def test_transitions_to_sleep_after_25s_idle(self):
        self.assertEqual(self.beh.state, "idle")
        for _ in range(24):
            self.beh.step(1.0, allow_random=False)
        self.assertEqual(self.beh.state, "idle")

        self.beh.step(1.5, allow_random=False)
        self.assertEqual(self.beh.state, "sleep")

    def test_sustained_gentle_petting_triggers_pet_purr_and_releases_cleanly(self):
        for _ in range(7):
            self.beh.on_pointer_hover(0.1, cursor_speed=60.0, on_body=True, distance=10.0)
            self.beh.step(0.1, allow_random=False)
        self.assertEqual(self.beh.state, "pet_purr")
        self.assertTrue(self.beh.wants_purr_audio)

        for _ in range(6):
            self.beh.step(0.1, allow_random=False)
        self.assertEqual(self.beh.state, "idle")
        self.assertFalse(self.beh.wants_purr_audio)

    def test_fast_cursor_flyby_does_not_trigger_paw_swat(self):
        for _ in range(25):
            self.beh.on_pointer_hover(0.1, cursor_speed=900.0, on_body=False, distance=70.0)
            self.beh.step(0.1, allow_random=False)
        self.assertNotEqual(self.beh.state, "paw_swat")

    def test_slow_nearby_cursor_hover_triggers_paw_swat_with_cooldown(self):
        for _ in range(18):
            self.beh.on_pointer_hover(0.1, cursor_speed=15.0, on_body=False, distance=80.0)
            self.beh.step(0.1, allow_random=False, swat_roll=0.0)
        self.assertEqual(self.beh.state, "paw_swat")

        self.beh.on_clip_finished("paw_swat", next_state="idle")
        self.assertEqual(self.beh.state, "idle")

        for _ in range(25):
            self.beh.on_pointer_hover(0.1, cursor_speed=10.0, on_body=False, distance=80.0)
            self.beh.step(0.1, allow_random=False, swat_roll=0.0)
        self.assertEqual(self.beh.state, "idle")

    def test_dragging_interrupts_pet_purr_and_stops_purr(self):
        for _ in range(7):
            self.beh.on_pointer_hover(0.1, cursor_speed=50.0, on_body=True, distance=5.0)
            self.beh.step(0.1, allow_random=False)
        self.assertEqual(self.beh.state, "pet_purr")

        self.beh.start_drag()
        self.assertEqual(self.beh.state, "drag")
        self.assertFalse(self.beh.wants_purr_audio)




class TestDirectionStability(unittest.TestCase):
    def test_idle_cursor_hover_does_not_flip_direction_until_paw_swat_triggers(self):
        cfg = BehaviorConfig(swat_hover_min_sec=1.5, swat_cooldown_sec=8.0, swat_near_radius=120.0)
        beh = CatBehavior(config=cfg)
        beh.direction = 1

        # Cursor sits on left side briefly (0.5s < 1.5s) -> must NOT flip sitting direction
        for _ in range(5):
            beh.on_pointer_hover(0.1, cursor_speed=10.0, on_body=False, distance=70.0, cursor_dx=-60.0)
            beh.step(0.1, allow_random=False, swat_roll=0.0)
        self.assertEqual(beh.state, "idle")
        self.assertEqual(beh.direction, 1)

        # Continue hovering until paw_swat triggers -> NOW direction faces the cursor (-1)
        for _ in range(12):
            beh.on_pointer_hover(0.1, cursor_speed=10.0, on_body=False, distance=70.0, cursor_dx=-60.0)
            beh.step(0.1, allow_random=False, swat_roll=0.0)
        self.assertEqual(beh.state, "paw_swat")
        self.assertEqual(beh.direction, -1)


if __name__ == "__main__":
    unittest.main()
