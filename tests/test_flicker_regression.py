import os
import unittest


class TestFlickerRegression(unittest.TestCase):
    def test_composition_mode_plus_is_only_ever_used_at_full_opacity(self):
        """Qt6 CompositionMode_Plus with opacity < 1.0 saturates dst+src before lerping,
        dropping opaque pixels to ~76% alpha and causing periodic dimming/translucency flicker."""
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidates = [
            os.path.join(root, "desktop_pet.py"),
            os.path.join(root, "ui", "renderer.py"),
        ]

        plus_hits = 0
        for src_path in candidates:
            if not os.path.exists(src_path):
                continue
            with open(src_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for i, line in enumerate(lines):
                if "setCompositionMode(" in line and "CompositionMode_Plus" in line:
                    plus_hits += 1
                    window = "".join(lines[i : i + 4])
                    self.assertIn(
                        "setOpacity(1.0)",
                        window,
                        f"{os.path.basename(src_path)}:{i + 1}: CompositionMode_Plus MUST be paired with setOpacity(1.0)!\n{window}",
                    )
        self.assertGreater(plus_hits, 0, "Expected premultiplied two-buffer CompositionMode_Plus helper")


if __name__ == "__main__":
    unittest.main()
