import os
import unittest

from core.behavior import BehaviorConfig, CatBehavior, RectBox
from core.rig import CatRig, compute_skeletal_walk_speed
from core.settings import build_autostart_command, get_autostart_enabled, set_autostart_enabled
from core.toys import YarnBall
from core.window_tracker import is_fullscreen_rect


class TestTimingWalkSpeedAndFocus(unittest.TestCase):
    def test_paw_swat_and_crouch_finish_via_behavior_timers_without_legacy_frames(self):
        beh = CatBehavior(config=BehaviorConfig(swat_duration_sec=0.85, crouch_duration_sec=0.35))
        beh.on_tap(cursor_dx=40.0)
        self.assertEqual(beh.state, "paw_swat")

        for _ in range(14):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "paw_swat")
        for _ in range(4):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "idle")

        beh.on_landed(hard_impact=True)
        self.assertEqual(beh.state, "crouch")
        for _ in range(8):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "idle")

    def test_skeletal_walk_speed_scales_linearly(self):
        spd_180 = compute_skeletal_walk_speed(display_size=180)
        spd_224 = compute_skeletal_walk_speed(display_size=224)
        self.assertGreater(spd_180, 95.0)
        self.assertLess(spd_180, 145.0)
        self.assertAlmostEqual(spd_224 / spd_180, 224.0 / 180.0, places=3)

    def test_is_fullscreen_rect_detects_borderless_fullscreen_and_ignores_normal_windows(self):
        screen = RectBox(0, 0, 1920, 1080)
        self.assertTrue(is_fullscreen_rect(RectBox(0, 0, 1920, 1080), screen))
        self.assertFalse(is_fullscreen_rect(RectBox(100, 80, 1200, 760), screen))
        self.assertFalse(is_fullscreen_rect(RectBox(0, 0, 1920, 1032), screen))

    def test_autostart_command_and_registry_abstraction_roundtrip(self):
        cmd_py = build_autostart_command(frozen=False, executable=r"C:\Python\python.exe", script_path=r"C:\cat\desktop_pet.py")
        self.assertIn("pythonw.exe", cmd_py.lower())
        cmd_exe = build_autostart_command(frozen=True, executable=r"C:\cat\KingCatPet.exe", script_path="")
        self.assertEqual(cmd_exe, '"C:\\cat\\KingCatPet.exe"')

        fake_reg = {}
        self.assertFalse(get_autostart_enabled(_store=fake_reg))
        self.assertTrue(set_autostart_enabled(True, cmd_py, _store=fake_reg))
        self.assertTrue(get_autostart_enabled(_store=fake_reg))
        self.assertTrue(set_autostart_enabled(False, cmd_py, _store=fake_reg))
        self.assertFalse(get_autostart_enabled(_store=fake_reg))


class TestGroomGazeAndYarnBall(unittest.TestCase):
    def test_groom_alternates_lick_and_cheek_rub_then_returns_to_idle(self):
        beh = CatBehavior(config=BehaviorConfig(groom_duration_sec=2.4))
        beh.trigger_groom()
        self.assertEqual(beh.state, "groom")

        rig = CatRig()
        rig.reset_for_state("groom")
        seen_lick = seen_rub = False
        for _ in range(40):
            pose = rig.update(0.05, state="groom", direction=1)
            self.assertEqual(pose.parts["front_leg"].sprite_name, "paw_swat")
            seen_lick |= pose.parts["head"].sprite_name == "head_eat"
            seen_rub |= pose.parts["head"].sprite_name == "head_purr"
        self.assertTrue(seen_lick and seen_rub)

        for _ in range(52):
            beh.step(0.05, allow_random=False)
        self.assertEqual(beh.state, "idle")

    def test_curious_gaze_tracks_cursor_and_lingering_opposite_cursor_turns_cat(self):
        beh = CatBehavior(config=BehaviorConfig())
        beh.direction = 1
        for _ in range(16):
            beh.on_pointer_hover(0.05, cursor_speed=15.0, on_body=False, distance=130.0, cursor_dx=-110.0)
            beh.step(0.05, allow_random=False, swat_roll=1.0)
        self.assertEqual(beh.direction, -1)

        rig = CatRig()
        for _ in range(15):
            p_up = rig.update(0.04, state="idle", direction=1, cursor_rel_x=120.0, cursor_rel_y=-120.0, cursor_active=True)
        for _ in range(15):
            p_dn = rig.update(0.04, state="idle", direction=1, cursor_rel_x=120.0, cursor_rel_y=120.0, cursor_active=True)
        self.assertLess(p_up.gaze_y, -0.3)
        self.assertGreater(p_dn.gaze_y, 0.3)

    def test_yarn_ball_bounces_rebounds_and_cat_bats_it(self):
        ball = YarnBall()
        ball.spawn(x=500.0, y=800.0, vx=160.0, vy=-180.0)
        bounced = False
        for _ in range(60):
            ball.step(0.02, floor_y=1000.0, min_x=20.0, max_x=1900.0)
            if ball.y >= 985.0 and ball.vy < 0.0:
                bounced = True
                break
        self.assertTrue(bounced)
        self.assertNotEqual(ball.spin_deg, 0.0)

        ball.x, ball.vx = 1895.0, 260.0
        ball.step(0.05, floor_y=1000.0, min_x=20.0, max_x=1900.0)
        self.assertLess(ball.vx, 0.0)

        beh = CatBehavior(config=BehaviorConfig())
        self.assertTrue(beh.update_yarn_chase(cat_x=460.0, ball_x=505.0, ball_y=990.0, cat_foot_y=1000.0, dt=0.05))
        self.assertEqual(beh.state, "paw_swat")
        ball.bat(direction=1)
        self.assertGreater(ball.vx, 200.0)
        self.assertLess(ball.vy, -150.0)


class TestV8MinimalArchitectureAndStabilityGuards(unittest.TestCase):
    def test_zero_screen_capture_laser_aim_rpg_or_legacy_tool_bloat(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

        with open(os.path.join(root, "desktop_pet.py"), "r", encoding="utf-8") as f:
            dp_src = f.read()
        with open(os.path.join(root, "ui", "props_overlay.py"), "r", encoding="utf-8") as f:
            po_src = f.read()
        with open(os.path.join(root, "ui", "renderer.py"), "r", encoding="utf-8") as f:
            rr_src = f.read()
        with open(os.path.join(root, "ui", "tray_menu.py"), "r", encoding="utf-8") as f:
            tm_src = f.read()

        # Compact, focused main entry (< 760 lines)
        self.assertLess(len(dp_src.splitlines()), 760)
        # Zero grabWindow screen capture overhead
        self.assertNotIn("grabWindow", dp_src + rr_src)
        # Zero redundant overlays
        self.assertNotIn("TeaserLightOverlay", po_src)
        self.assertNotIn("FishAimOverlay", po_src)
        # Zero RPG numeric meters
        self.assertNotIn("饱食", tm_src)
        self.assertNotIn("亲密", tm_src)
        self.assertNotIn("亲密", CatBehavior().mood_summary)
        # Zero obsolete video/warp build scripts
        self.assertFalse(os.path.exists(os.path.join(root, "tools", "build_frames.py")))
        self.assertFalse(os.path.exists(os.path.join(root, "tools", "build_stylized_frames.py")))
        # Windows stability guards remain active
        self.assertNotIn("def nativeEvent(", dp_src)
        self.assertIn("faulthandler", dp_src)

    def test_win32_ctypes_handles_use_64bit_safe_restypes(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "core", "settings.py"), "r", encoding="utf-8") as f:
            st_src = f.read()
        self.assertIn("CreateMutexW.restype", st_src)
        self.assertIn("CloseHandle.argtypes", st_src)

        with open(os.path.join(root, "core", "window_tracker.py"), "r", encoding="utf-8") as f:
            wt_src = f.read()
        self.assertIn("GetForegroundWindow.restype", wt_src)
        self.assertIn("SHQueryUserNotificationState.argtypes", wt_src)


    def test_github_and_exe_release_artifacts_are_ready(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel in (
            "README.md",
            ".gitignore",
            "LICENSE",
            "CHANGELOG.md",
            "requirements.txt",
            "requirements-dev.txt",
            os.path.join("assets", "king_cat.ico"),
            os.path.join(".github", "workflows", "ci.yml"),
            os.path.join(".github", "workflows", "release.yml"),
        ):
            self.assertTrue(os.path.exists(os.path.join(root, rel)), f"Missing release file: {rel}")

        with open(os.path.join(root, ".gitignore"), "r", encoding="utf-8") as f:
            gi = f.read()
        self.assertIn("dist/", gi)
        self.assertIn("build/", gi)
        self.assertIn("*.zip", gi)

        from build_exe import build_pyinstaller_cmd
        old_cwd = os.getcwd()
        try:
            os.chdir(root)
            cmd = build_pyinstaller_cmd(onedir=False)
        finally:
            os.chdir(old_cwd)
        self.assertIn("--onefile", cmd)
        self.assertIn("--icon", cmd)
        self.assertIn(os.path.join("assets", "king_cat.ico"), cmd)


    def test_win32_click_through_toggle_sets_and_clears_ws_ex_transparent_safely(self):
        from core.window_tracker import WS_EX_TRANSPARENT, compute_click_through_ex_style

        base_style = 0x00080088  # WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
        enabled_style = compute_click_through_ex_style(base_style, True)
        self.assertEqual(enabled_style & WS_EX_TRANSPARENT, WS_EX_TRANSPARENT)
        self.assertEqual(enabled_style & ~WS_EX_TRANSPARENT, base_style)

        disabled_style = compute_click_through_ex_style(enabled_style, False)
        self.assertEqual(disabled_style & WS_EX_TRANSPARENT, 0)
        self.assertEqual(disabled_style, base_style)

        # Ensure desktop_pet.py toggles native Win32 WS_EX_TRANSPARENT instead of buggy Qt6 setWindowFlag
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "desktop_pet.py"), "r", encoding="utf-8") as f:
            dp_src = f.read()
        self.assertIn("set_click_through(", dp_src)
        self.assertNotIn("setWindowFlag(Qt.WindowType.WindowTransparentForInput", dp_src)

        with open(os.path.join(root, "core", "window_tracker.py"), "r", encoding="utf-8") as f:
            wt_src = f.read()
        self.assertIn("SetWindowLongW.argtypes", wt_src)
        self.assertIn("SetWindowPos.argtypes", wt_src)


    def test_cli_scripts_and_ci_workflows_handle_windows_cp1252_locale_without_crash(self):
        """Regression for GitHub Actions windows-latest UnicodeEncodeError under cp1252."""
        import subprocess
        import sys

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1252"
        env.pop("PYTHONUTF8", None)

        # 1. tools/verify_assets.py must succeed cleanly even when console encoding is cp1252
        r_ver = subprocess.run(
            [sys.executable, "-B", "tools/verify_assets.py", "--assets", "assets", "--states", "sleep", "--max-mb", "2"],
            cwd=root, env=env, capture_output=True, text=True, errors="replace",
        )
        self.assertEqual(r_ver.returncode, 0, f"verify_assets.py crashed under cp1252:\n{r_ver.stderr}")

        # 2. build_exe.py must print non-ASCII status messages safely even under cp1252
        r_bld = subprocess.run(
            [sys.executable, "-B", "build_exe.py", "--help"],
            cwd=root, env=env, capture_output=True, text=True, errors="replace",
        )
        self.assertEqual(r_bld.returncode, 0, f"build_exe.py crashed under cp1252:\n{r_bld.stderr}")

        # 3. GitHub Actions workflows must explicitly enforce UTF-8 on windows-latest runners
        for wf in ("ci.yml", "release.yml"):
            with open(os.path.join(root, ".github", "workflows", wf), "r", encoding="utf-8") as f:
                wf_txt = f.read()
            self.assertIn("PYTHONUTF8", wf_txt, f"{wf} must set PYTHONUTF8 for windows-latest!")
            self.assertIn("PYTHONIOENCODING", wf_txt, f"{wf} must set PYTHONIOENCODING for windows-latest!")


if __name__ == "__main__":
    unittest.main()
