import math
import unittest

from waycircle.geometry import Pass, Rect, gesture

SCREEN = (1440, 900)


def ellipse(turns=1, center=(440, 330), radius=(130, 98)):
    return [
        (
            center[0] + radius[0] * math.cos(i * math.tau * turns / 72),
            center[1] + radius[1] * math.sin(i * math.tau * turns / 72),
        )
        for i in range(73)
    ]


class GestureTests(unittest.TestCase):
    def test_closed_and_open_strokes_match_extrema(self):
        for turns in (1, -0.86, 1.08, 0.5, 0.33):
            with self.subTest(turns=turns):
                points = ellipse(turns)
                result = gesture(points, SCREEN)
                self.assertFalse(result.passes)
                self.assertEqual(result.region, Rect.around(points))
        self.assertEqual(gesture(ellipse(), SCREEN).region, Rect(310, 232, 260, 196))

    def test_near_edge_and_non_circular_shapes(self):
        for points, expected in (
            (ellipse(center=(132, 100)), Rect(2, 2, 260, 196)),
            ([(280, 25), (3, 60), (440, 130), (50, 75)], Rect(3, 25, 437, 105)),
            ([(0, 0), (80, 80), (0, 0)], Rect(0, 0, 80, 80)),
            ([(8, 50), (8, 25), (300, 25), (300, 50), (8, 50)], Rect(8, 25, 292, 25)),
        ):
            result = gesture(points, SCREEN)
            self.assertEqual(result.region, expected)
            self.assertFalse(result.passes)

    def test_zigzag_ignores_connectors(self):
        top = [(20, 60), (90, 58), (190, 62), (300, 60)]
        for bottom in ([(300, 121), (80, 120), (20, 120)], [(20, 121), (220, 118), (295, 120)]):
            result = gesture(top + bottom, SCREEN)
            self.assertEqual(result.passes, (Pass(top[0], top[-1]), Pass(bottom[0], bottom[-1])))
            self.assertEqual(result.region, Rect.around(top + bottom))

    def test_line_has_separate_ocr_context(self):
        for points in (
            [(42, 30), (0, 30)],
            [(100, 100), (158, 152), (220, 210)],
            [(50, 875), (75, 878), (115, 872), (140, 874)],
        ):
            result = gesture(points, SCREEN)
            self.assertEqual(len(result.passes), 1)
            self.assertEqual(result.region, Rect.around(points))
            padded = result.reading_area(SCREEN)
            self.assertEqual(padded, padded.clipped(SCREEN))
            self.assertTrue(all(padded.contains(p) for p in points))
            self.assertGreaterEqual(padded.h, 40)

    def test_not_a_drag(self):
        for points in ([], [(1, 1)], [(50, 45), (51, 46)]):
            self.assertIsNone(gesture(points, SCREEN))

    def test_fractional_and_independently_rounded_coordinates(self):
        self.assertEqual(Rect(10, 12, 60, 20).pixels((1280, 800), (1920, 1200)), (15, 18, 105, 48))
        self.assertEqual(Rect(763, 202.5, 509, 509).pixels(SCREEN, SCREEN), (763, 202, 1272, 712))
        box = Rect(1156, 683, 262, 262)
        self.assertEqual(box.pixels((1418, 945), (3120, 2080))[2:], (3120, 2080))

    def test_handles_do_not_invert(self):
        box = Rect(100, 40, 180, 200)
        self.assertEqual(box.hit((101, 240)), "sw")
        self.assertEqual(box.hit((150, 140)), "move")
        self.assertEqual(box.hit((10, 15)), "")
        self.assertEqual(box.adjusted("nw", (300, 400), SCREEN), Rect(268, 228, 12, 12))
        self.assertEqual(box.adjusted("move", (4000, -200), SCREEN), Rect(1260, 0, 180, 200))
