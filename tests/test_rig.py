import math
import os
import tempfile
import unittest
import cv2
import numpy as np

from core.rig import CatRig, RigPose, DEFAULT_RIG_SPEC
from tools.build_rig_parts import extract_grid_parts, make_shaded_far_part


class TestRigPartExtractor(unittest.TestCase):
    def test_extracts_four_clean_parts_from_2x2_green_sheet(self):
        sheet = np.zeros((512, 512, 3), dtype=np.uint8)
        sheet[:, :] = (0, 254, 0)
        # Draw 4 colored shapes in the 4 quadrants
        cv2.circle(sheet, (128, 128), 50, (80, 140, 220), -1)
        cv2.circle(sheet, (384, 128), 45, (40, 40, 170), -1)
        cv2.circle(sheet, (128, 384), 48, (90, 160, 230), -1)
        cv2.circle(sheet, (384, 384), 40, (70, 180, 210), -1)

        parts = extract_grid_parts(sheet, names=("a", "b", "c", "d"), rows=2, cols=2, max_part_px=128)
        self.assertEqual(set(parts.keys()), {"a", "b", "c", "d"})
        for name, bgra in parts.items():
            self.assertEqual(bgra.ndim, 3)
            self.assertEqual(bgra.shape[2], 4)
            # Transparent corner, opaque center
            self.assertEqual(int(bgra[0, 0, 3]), 0)
            h, w = bgra.shape[:2]
            self.assertGreater(int(bgra[h // 2, w // 2, 3]), 200)
            self.assertLessEqual(max(h, w), 128)

    def test_make_shaded_far_part_darkens_rgb_while_preserving_alpha(self):
        part = np.zeros((64, 64, 4), dtype=np.uint8)
        part[16:48, 16:48] = (100, 150, 200, 255)
        shaded = make_shaded_far_part(part, brightness=0.80)
        self.assertEqual(int(shaded[32, 32, 3]), 255)
        self.assertEqual(int(shaded[0, 0, 3]), 0)
        self.assertLess(int(shaded[32, 32, 2]), 200)


class TestCatSkeletalRigKinematics(unittest.TestCase):
    def test_walk_moves_front_and_hind_legs_independently_out_of_phase(self):
        rig = CatRig()
        poses = []
        for _ in range(20):
            poses.append(rig.update(dt=0.04, state="walk", direction=1))

        # Front near leg and far front leg must swing significantly and in opposite phase
        front_angles = [p.parts["front_leg"].angle_deg for p in poses]
        far_front_angles = [p.parts["far_front_leg"].angle_deg for p in poses]
        hind_angles = [p.parts["hind_leg"].angle_deg for p in poses]

        self.assertGreater(max(front_angles) - min(front_angles), 25.0)
        self.assertGreater(max(hind_angles) - min(hind_angles), 20.0)
        # Opposite front legs should not be identical angles (independent gait!)
        max_phase_diff = max(abs(a - b) for a, b in zip(front_angles, far_front_angles))
        self.assertGreater(max_phase_diff, 20.0)

    def test_paw_swat_swaps_near_front_leg_to_swat_paw_with_independent_swing(self):
        rig = CatRig()
        p_idle = rig.update(dt=0.05, state="idle", direction=1)
        self.assertEqual(p_idle.parts["front_leg"].sprite_name, "front_leg")

        angles = []
        for _ in range(15):
            p = rig.update(dt=0.04, state="paw_swat", direction=1)
            self.assertEqual(p.parts["front_leg"].sprite_name, "paw_swat")
            angles.append(p.parts["front_leg"].angle_deg)
        self.assertGreater(max(angles) - min(angles), 15.0)

    def test_cursor_tracking_tilts_head_and_crown_follows_head_with_spring_lag(self):
        rig = CatRig()
        # Look up and toward front
        for _ in range(20):
            p_up = rig.update(dt=0.04, state="idle", direction=1, cursor_rel_x=140.0, cursor_rel_y=-140.0)
        for _ in range(20):
            p_down = rig.update(dt=0.04, state="idle", direction=1, cursor_rel_x=140.0, cursor_rel_y=120.0)

        self.assertNotAlmostEqual(p_up.parts["head"].angle_deg, p_down.parts["head"].angle_deg, delta=4.0)
        # Crown stays anchored above head center
        self.assertLess(p_up.parts["crown"].y, p_up.parts["head"].y)

    def test_dragging_makes_limbs_and_tail_dangle_with_velocity_sway(self):
        rig = CatRig()
        # Drag fast to the right -> limbs & tail trail backward (positive angle / leftward lag)
        for _ in range(12):
            p_right = rig.update(dt=0.03, state="drag", direction=1, drag_vx=450.0, drag_vy=-80.0)
        for _ in range(12):
            p_left = rig.update(dt=0.03, state="drag", direction=1, drag_vx=-450.0, drag_vy=40.0)

        self.assertNotAlmostEqual(
            p_right.parts["front_leg"].angle_deg,
            p_left.parts["front_leg"].angle_deg,
            delta=12.0,
        )
        self.assertNotAlmostEqual(
            p_right.parts["tail"].angle_deg,
            p_left.parts["tail"].angle_deg,
            delta=10.0,
        )

    def test_expressions_switch_for_pet_purr_eat_and_periodic_idle_blink(self):
        rig = CatRig()
        p_purr = rig.update(dt=0.05, state="pet_purr", direction=1)
        self.assertEqual(p_purr.parts["head"].sprite_name, "head_purr")

        p_eat = rig.update(dt=0.05, state="eat", direction=1)
        self.assertEqual(p_eat.parts["head"].sprite_name, "head_eat")

        # Idle should blink at least once over 7 seconds
        seen_blink = False
        for _ in range(140):
            p = rig.update(dt=0.05, state="idle", direction=1)
            if p.parts["head"].sprite_name == "head_purr":
                seen_blink = True
                break
        self.assertTrue(seen_blink, "Idle cat should blink naturally within 7 seconds")




class TestPackagedRigPartsIntegrity(unittest.TestCase):
    def test_all_13_gouache_parts_exist_and_have_clean_transparent_borders(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parts_dir = os.path.join(root, "assets", "parts")
        required = (
            "torso", "cape", "tail", "crown",
            "head_alert", "head_purr", "head_curious", "head_eat",
            "front_leg", "far_front_leg", "hind_leg", "far_hind_leg", "paw_swat",
        )
        for name in required:
            p = os.path.join(parts_dir, f"{name}.webp")
            self.assertTrue(os.path.exists(p), f"Missing skeletal part: {p}")
            im = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            self.assertIsNotNone(im)
            self.assertEqual(im.shape[2], 4, f"{name}.webp must be RGBA")
            # Corner pixels must be transparent (no green screen leak)
            self.assertLessEqual(int(im[0, 0, 3]), 10, f"{name}.webp corner not transparent")
            self.assertLessEqual(int(im[-1, -1, 3]), 10, f"{name}.webp corner not transparent")
            # Must contain substantial opaque subject pixels
            opaque_ratio = float(np.mean(im[:, :, 3] > 200))
            self.assertGreater(opaque_ratio, 0.15, f"{name}.webp looks unexpectedly empty")




class TestAnatomicalProportionsAndAlignment(unittest.TestCase):
    def test_kitten_legs_are_chunky_and_compact_not_skinny_stilts(self):
        """Regression for tall leggy goat-like posture: legs must stay compact (~66-76px)
        relative to torso width (~145-165px) and visible belly sits low (~y>=248)."""
        front = DEFAULT_RIG_SPEC["front_leg"]
        hind = DEFAULT_RIG_SPEC["hind_leg"]
        torso = DEFAULT_RIG_SPEC["torso"]
        self.assertLessEqual(front.height, 76.0, "Front leg too tall/leggy for a kitten!")
        self.assertLessEqual(hind.height, 76.0, "Hind leg too tall/leggy for a kitten!")
        self.assertGreaterEqual(torso.width / front.height, 1.95, "Torso must be wider relative to compact kitten legs")

    def test_cursor_upward_look_never_snaps_head_or_crown_backward(self):
        """Regression for Pez-dispenser backward head snap & tilted-back crown."""
        rig = CatRig()
        for _ in range(30):
            pose = rig.update(dt=0.04, state="idle", direction=1, cursor_rel_x=80.0, cursor_rel_y=-300.0, cursor_active=True)

        head = pose.parts["head"]
        crown = pose.parts["crown"]
        # Gentle upward curiosity tilt only (never snapping backward past -8 deg)
        self.assertGreaterEqual(head.angle_deg, -8.5)
        # Crown includes intrinsic +6.4 deg leveling compensation so it stays upright on the forehead!
        self.assertGreater(crown.angle_deg, head.angle_deg + 3.0)

    def test_cape_sits_high_on_shoulders_above_belly_not_hanging_like_skirt(self):
        """Regression for oversized red bell-skirt cape hiding belly & chest."""
        rig = CatRig()
        pose = rig.update(dt=0.04, state="idle", direction=1)
        cape = pose.parts["cape"]
        torso = pose.parts["torso"]
        # Cape pivot & visual height must stay sleek above lower belly
        self.assertLessEqual(cape.height, 92.0)
        self.assertLess(cape.y, torso.y - 25.0)




class TestSeamlessJointsAndDrawOrder(unittest.TestCase):
    def test_standing_and_walking_legs_tuck_behind_torso_to_hide_shoulder_seams(self):
        """Root-cause fix for visible leg-cap seams: all 4 standing/walking legs must render
        BEHIND the natural fluffy torso so torso fur naturally conceals shoulder/hip joints."""
        rig = CatRig()
        for st in ("idle", "walk", "pet_purr", "eat", "drag"):
            pose = rig.update(0.05, state=st, direction=1)
            order = list(pose.draw_order)
            torso_idx = order.index("torso")
            for leg in ("far_hind_leg", "far_front_leg", "hind_leg", "front_leg"):
                self.assertLess(
                    order.index(leg),
                    torso_idx,
                    f"In {st}, {leg} must render behind torso to avoid hard shoulder-cap seams! Order: {order}",
                )

    def test_torso_has_natural_rounded_belly_not_flat_horizontal_cut(self):
        """Regression for image_53790c flat knife-cut shelf across the bottom of torso.webp."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        torso = cv2.imread(os.path.join(root, "assets", "parts", "torso.webp"), cv2.IMREAD_UNCHANGED)
        self.assertIsNotNone(torso)
        rig = CatRig()
        pose = rig.update(0.05, state="idle", direction=1)
        b = pose.parts["torso"]
        tw, th = int(round(b.width)), int(round(b.height))
        f = torso.astype(np.float32)
        a = f[:, :, 3:4] / 255.0
        resized = cv2.resize(np.concatenate([f[:, :, :3] * a, f[:, :, 3:4]], axis=-1), (tw, th), interpolation=cv2.INTER_AREA)
        px, py = b.pivot_x * tw, b.pivot_y * th
        rad = math.radians(b.angle_deg)
        c, s = math.cos(rad), math.sin(rad)
        M = np.array([[c, -s, b.x - (c * px - s * py)], [s, c, b.y - (s * px + c * py)]], dtype=np.float32)
        warped = cv2.warpAffine(resized, M, (320, 320), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        mask = warped[:, :, 3] > 60
        xs = np.where(mask.any(axis=0))[0]
        bottom_ys = [int(np.where(mask[:, x])[0].max()) for x in range(int(xs.min()) + 12, int(xs.max()) - 12)]
        # A natural rounded fluffy cat belly curves meaningfully (>4% of torso height, vs ~2% for a flat knife-cut shelf!)
        rel_curve = float(np.std(bottom_ys)) / max(1.0, b.height)
        self.assertGreater(
            rel_curve,
            0.04,
            f"Rotated torso bottom is abnormally flat (std={np.std(bottom_ys):.2f}px, ratio={rel_curve:.3f}): likely sliced!",
        )

    def test_legs_are_opaque_with_zero_exposed_ghost_smudges_outside_torso(self):
        """Regression for blurry translucent smoke smudges on upper legs against dark backgrounds."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parts_dir = os.path.join(root, "assets", "parts")
        sprites = {
            os.path.splitext(fn)[0]: cv2.imread(os.path.join(parts_dir, fn), cv2.IMREAD_UNCHANGED)
            for fn in os.listdir(parts_dir)
            if fn.endswith(".webp")
        }
        # Standing legs must NOT have their upper shoulders alpha-faded into smoky ghosts
        for name in ("front_leg", "hind_leg", "far_front_leg", "far_hind_leg"):
            im = sprites[name]
            h = im.shape[0]
            upper_max_alpha = int(im[int(h * 0.12) : int(h * 0.35), :, 3].max())
            self.assertGreater(
                upper_max_alpha,
                240,
                f"{name}.webp upper shoulder was alpha-faded ({upper_max_alpha}); keep opaque and tuck behind torso!",
            )

        rig = CatRig()
        pose = rig.update(0.05, state="idle", direction=1)

        def warp_slot(slot):
            b = pose.parts[slot]
            src = sprites[b.sprite_name]
            tw, th = max(1, int(round(b.width * b.scale_x))), max(1, int(round(b.height * b.scale_y)))
            f = src.astype(np.float32)
            a = f[:, :, 3:4] / 255.0
            res = cv2.resize(np.concatenate([f[:, :, :3] * a, f[:, :, 3:4]], axis=-1), (tw, th), interpolation=cv2.INTER_AREA)
            px, py = b.pivot_x * tw, b.pivot_y * th
            rad = math.radians(b.angle_deg)
            c, s = math.cos(rad), math.sin(rad)
            M = np.array([[c, -s, b.x - (c * px - s * py)], [s, c, b.y - (s * px + c * py)]], dtype=np.float32)
            return cv2.warpAffine(res, M, (320, 320), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

        covered = (warp_slot("torso")[:, :, 3] > 120) | (warp_slot("cape")[:, :, 3] > 120) | (warp_slot("head")[:, :, 3] > 120)
        for leg in ("front_leg", "hind_leg", "far_front_leg", "far_hind_leg"):
            lw = warp_slot(leg)
            ys_l = np.where(lw[:, :, 3] > 10)[0]
            y_top, y_bot = int(ys_l.min()), int(ys_l.max())
            # Top 25% shoulder cap of every standing leg must tuck cleanly inside the torso silhouette!
            top_cap = np.zeros_like(covered)
            top_cap[y_top : y_top + int((y_bot - y_top) * 0.25), :] = True
            exposed_top = top_cap & (lw[:, :, 3] > 60) & (~covered)
            self.assertLessEqual(
                int(exposed_top.sum()),
                20,
                f"{leg} upper shoulder cap pokes outside torso by {int(exposed_top.sum())}px!",
            )

    def test_paw_swat_draws_front_paw_in_front_of_cape_and_torso(self):
        """During paw_swat, the raised pink-toe-bean paw must layer in front of the cape & torso."""
        rig = CatRig()
        pose = rig.update(0.25, state="paw_swat", direction=1)
        order = list(pose.draw_order)
        self.assertGreater(order.index("front_leg"), order.index("torso"))
        self.assertGreater(order.index("front_leg"), order.index("cape"))

    def test_head_never_detaches_from_cape_collar_even_when_eating(self):
        """Head neck pivot must stay tightly anchored to the cape collar across all states including eat."""
        rig = CatRig()
        for st in ("idle", "walk", "pet_purr", "paw_swat", "eat", "drag"):
            rig.reset_for_state(st)
            for _ in range(10):
                pose = rig.update(0.05, state=st, direction=1, drag_vx=300.0)
            head = pose.parts["head"]
            cape = pose.parts["cape"]
            neck_gap = math.hypot(head.x - cape.x, head.y - cape.y)
            self.assertLessEqual(neck_gap, 22.0)




class TestSittingPostureAndTightLimbTuck(unittest.TestCase):
    def test_idle_settles_into_cozy_sitting_posture_and_stands_up_for_walk(self):
        rig = CatRig()
        p_stand = rig.update(0.04, state="idle", direction=1)
        self.assertLess(rig.sit_blend, 0.1)

        # After ~3.5s of calm idle, cat settles smoothly into a seated posture
        for _ in range(90):
            p_sit = rig.update(0.04, state="idle", direction=1)
        self.assertGreater(rig.sit_blend, 0.85)
        # Seated torso tilts gently more upright (more negative angle) than standing
        self.assertLess(p_sit.parts["torso"].angle_deg, p_stand.parts["torso"].angle_deg - 8.0)
        # Hind leg tucks forward neatly compared to standing
        self.assertLess(p_sit.parts["hind_leg"].angle_deg, p_stand.parts["hind_leg"].angle_deg - 15.0)
        # Head counter-rotates so it stays level and upright (never tipped backward!)
        self.assertGreaterEqual(p_sit.parts["head"].angle_deg, -8.5)

        # Starting to walk smoothly stands the cat back up within 0.5s
        for _ in range(15):
            rig.update(0.04, state="walk", direction=1)
        self.assertLess(rig.sit_blend, 0.15)

    def test_far_front_leg_shoulder_is_completely_tucked_inside_torso(self):
        """Regression for far_front_leg upper shoulder poking out 77px past torso in v4."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parts_dir = os.path.join(root, "assets", "parts")
        sprites = {
            os.path.splitext(fn)[0]: cv2.imread(os.path.join(parts_dir, fn), cv2.IMREAD_UNCHANGED)
            for fn in os.listdir(parts_dir)
            if fn.endswith(".webp")
        }
        rig = CatRig()
        pose = rig.update(0.05, state="idle", direction=1)

        def warp_slot(slot):
            b = pose.parts[slot]
            src = sprites[b.sprite_name]
            tw, th = max(1, int(round(b.width * b.scale_x))), max(1, int(round(b.height * b.scale_y)))
            f = src.astype(np.float32)
            a = f[:, :, 3:4] / 255.0
            res = cv2.resize(np.concatenate([f[:, :, :3] * a, f[:, :, 3:4]], axis=-1), (tw, th), interpolation=cv2.INTER_AREA)
            px, py = b.pivot_x * tw, b.pivot_y * th
            rad = math.radians(b.angle_deg)
            c, s = math.cos(rad), math.sin(rad)
            M = np.array([[c, -s, b.x - (c * px - s * py)], [s, c, b.y - (s * px + c * py)]], dtype=np.float32)
            return cv2.warpAffine(res, M, (320, 320), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

        covered = (warp_slot("torso")[:, :, 3] > 120) | (warp_slot("cape")[:, :, 3] > 120) | (warp_slot("head")[:, :, 3] > 120)
        lw = warp_slot("far_front_leg")
        ys_l = np.where(lw[:, :, 3] > 10)[0]
        y_top, y_bot = int(ys_l.min()), int(ys_l.max())
        top25 = np.zeros_like(covered)
        top25[y_top : y_top + int((y_bot - y_top) * 0.25), :] = True
        exposed = int((top25 & (lw[:, :, 3] > 60) & (~covered)).sum())
        self.assertLessEqual(exposed, 15, f"far_front_leg top shoulder still exposed by {exposed}px!")


if __name__ == "__main__":
    unittest.main()
