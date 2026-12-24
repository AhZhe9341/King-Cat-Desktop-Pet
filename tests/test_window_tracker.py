import unittest

from core.behavior import RectBox
from core.window_tracker import (
    WindowSurface,
    select_perch_surface,
    compute_perch_walk_bounds,
    physical_rect_to_logical,
)


class TestWindowTrackerLogic(unittest.TestCase):
    def test_physical_rect_to_logical_scales_for_high_dpi(self):
        surf = physical_rect_to_logical(hwnd=101, rect=(150, 300, 1650, 1200), dpr=1.5, title="VS Code")
        self.assertAlmostEqual(surf.left, 100.0)
        self.assertAlmostEqual(surf.top, 200.0)
        self.assertAlmostEqual(surf.right, 1100.0)
        self.assertAlmostEqual(surf.bottom, 800.0)
        self.assertEqual(surf.width, 1000.0)

    def test_selects_topmost_matching_window_edge_within_snap_distance(self):
        # surfaces are ordered front-to-back (Z-order)
        front = WindowSurface(hwnd=1, left=100, top=220, right=600, bottom=700, title="Front")
        back = WindowSurface(hwnd=2, left=50, top=225, right=800, bottom=750, title="Back")
        chosen = select_perch_surface(
            cat_center_x=300,
            cat_foot_y=210,
            cat_width=160,
            surfaces=[front, back],
            snap_distance=24.0,
        )
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen.hwnd, 1)

    def test_ignores_windows_too_narrow_or_out_of_horizontal_span(self):
        narrow = WindowSurface(hwnd=1, left=260, top=220, right=320, bottom=400, title="Tiny")
        far_right = WindowSurface(hwnd=2, left=700, top=220, right=1100, bottom=600, title="Far")
        chosen = select_perch_surface(
            cat_center_x=300,
            cat_foot_y=215,
            cat_width=160,
            surfaces=[narrow, far_right],
            snap_distance=24.0,
        )
        self.assertIsNone(chosen)

    def test_autonomous_perch_avoids_central_60_percent_workspace(self):
        screen = RectBox(left=0, top=0, width=1000, height=1000)
        # Top edge at y=500, center x=500 -> inside central 60% workspace [200..800, 200..800]
        mid_win = WindowSurface(hwnd=10, left=300, top=500, right=700, bottom=850, title="Center")
        # Autonomous mode rejects it
        self.assertIsNone(
            select_perch_surface(
                cat_center_x=500,
                cat_foot_y=495,
                cat_width=160,
                surfaces=[mid_win],
                snap_distance=24.0,
                screen_box=screen,
                avoid_central=True,
            )
        )
        # Manual drop (avoid_central=False) allows user to place cat on any window top edge
        manual = select_perch_surface(
            cat_center_x=500,
            cat_foot_y=495,
            cat_width=160,
            surfaces=[mid_win],
            snap_distance=24.0,
            screen_box=screen,
            avoid_central=False,
        )
        self.assertIsNotNone(manual)
        self.assertEqual(manual.hwnd, 10)

    def test_compute_perch_walk_bounds_stays_inside_window_titlebar(self):
        surf = WindowSurface(hwnd=1, left=200, top=300, right=700, bottom=800, title="App")
        min_x, max_x = compute_perch_walk_bounds(surf, cat_width=160, margin=10.0)
        # Left edge of cat widget stays >= 200 - 160*0.25? Better: cat center stays in [left+pad, right-pad]
        # Specifically widget x (top-left) returned so cat paws stay strictly on [left+margin, right-margin]
        self.assertLess(min_x, max_x)
        self.assertGreaterEqual(min_x + 80.0, surf.left + 10.0)
        self.assertLessEqual(max_x + 80.0, surf.right - 10.0)


if __name__ == "__main__":
    unittest.main()
