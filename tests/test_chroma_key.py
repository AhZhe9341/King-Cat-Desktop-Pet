import os
import tempfile
import unittest
import cv2
import numpy as np

from tools.chroma_key import chroma_key_frame
from tools.verify_assets import verify


class TestChromaKeyRegression(unittest.TestCase):
    def test_removes_vignetted_corners_dark_green_floor_and_corner_watermark(self):
        bgr = np.zeros((320, 320, 3), dtype=np.uint8)
        bgr[:, :] = (10, 220, 10)
        # Vignetted dark green corners & floor shadow
        bgr[:40, :40] = (12, 110, 14)
        bgr[260:, :] = (38, 128, 42)
        # Warm orange ginger cat center
        cv2.circle(bgr, (160, 160), 60, (100, 165, 225), -1)

        keyed = chroma_key_frame(bgr)
        self.assertEqual(keyed.shape, (320, 320, 4))
        self.assertEqual(int(keyed[5, 5, 3]), 0)
        self.assertEqual(int(keyed[300, 160, 3]), 0)
        self.assertGreater(int(keyed[160, 160, 3]), 240)


class TestVerifyAssetsCatchesResidualBackground(unittest.TestCase):
    def test_rejects_frame_with_unkeyed_gray_green_floor_band(self):
        with tempfile.TemporaryDirectory() as tmp:
            sleep_dir = os.path.join(tmp, "frames", "sleep")
            os.makedirs(sleep_dir, exist_ok=True)
            bad = np.zeros((320, 320, 4), dtype=np.uint8)
            cv2.circle(bad, (160, 160), 70, (100, 165, 225, 255), -1)
            # Residual opaque green floor along bottom edge
            bad[308:, :, :] = (40, 140, 45, 255)
            cv2.imwrite(os.path.join(sleep_dir, "frame_000.webp"), bad)
            errs = verify(tmp, states=["sleep"], max_mb=12.0)
            self.assertTrue(len(errs) > 0, "Expected verify() to flag residual opaque green floor")


if __name__ == "__main__":
    unittest.main()
