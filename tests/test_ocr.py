import shutil
import unittest

from PIL import Image, ImageDraw, ImageFont

from waycircle.geometry import Pass, Rect, gesture
from waycircle.ocr import Glyph, Selection, parse_hocr, recognize, rows_on_path

HOCR = """<html xmlns='http://www.w3.org/1999/xhtml'><body>
<span class='ocr_line'>
  <span class='ocrx_word'>
    <span class='ocrx_cinfo' title='x_bboxes 4 2 20 30; x_conf 99'>H</span>
    <span class='ocrx_cinfo' title='x_bboxes 21 7 26 30; x_conf 99'>i</span>
  </span>
  <span class='ocrx_word'>
    <span class='ocrx_cinfo' title='x_bboxes 36 2 55 30; x_conf 99'>&amp;</span>
  </span>
</span>
<span class='ocr_line'>
  <span class='ocrx_word'>
    <span class='ocrx_cinfo' title='x_bboxes 4 40 21 68; x_conf 99'>你</span>
  </span>
  <span class='ocrx_word'>
    <span class='ocrx_cinfo' title='x_bboxes 22 40 60 68; x_conf 99'>好</span>
  </span>
</span>
</body></html>""".encode()


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.selection = Selection(parse_hocr(HOCR, (20, 10), (0.5, 0.5)))

    def test_scaling_cjk_and_line_boundaries(self):
        s = self.selection
        self.assertEqual(s.text, "")
        self.assertEqual(s.glyphs[0].box, Rect(22, 11, 8, 14))
        self.assertAlmostEqual(s.glyphs[3].box.center[0], 29)
        self.assertAlmostEqual(s.glyphs[4].box.center[0], 43)
        self.assertEqual(s.nearest((25, 36)), 3)
        s.all()
        self.assertEqual(s.text, "Hi &\n你好")

    def test_reverse_add_remove_extend(self):
        s = self.selection
        s.begin(3)
        s.drag(1)
        self.assertEqual(s.text, "i &\n你")
        s.begin(2, toggle=True)
        self.assertEqual(s.text, "i\n你")
        s.begin(0, toggle=True)
        self.assertEqual(s.text, "Hi\n你")
        s.begin(2, extend=True)
        self.assertEqual(s.text, "Hi &")
        s.begin(1, word=True)
        self.assertEqual(s.text, "Hi")

    def test_only_requested_rows_are_selectable(self):
        glyphs = [Glyph(char, Rect(20, 25 * i + 4, 50, 14), i, i) for i, char in enumerate("ABC")]
        top = Pass((10, 12), (85, 10))
        bottom = Pass((80, 74), (8, 74))
        distant = Pass((100, 39), (190, 39))
        selected = Selection(rows_on_path(glyphs, (bottom, top, distant, bottom)))
        selected.all()
        self.assertEqual(selected.text, "A\nC")
        self.assertEqual(len(selected.rows), 2)
        self.assertEqual(rows_on_path(glyphs, (distant,)), [])

    @unittest.skipUnless(shutil.which("tesseract"), "requires Tesseract")
    def test_zigzag_skips_intervening_text(self):
        image = Image.new("RGB", (410, 206), "white")
        draw = ImageDraw.Draw(image)
        for i, text in enumerate(("First line", "Middle line", "Last line")):
            draw.text((33, 20 + i * 56), text, fill="black", font=ImageFont.load_default(32))
        path = gesture([(24, 40), (295, 40), (24, 152), (295, 152)], image.size)
        crop = path.reading_area(image.size).pixels(image.size, image.size)
        glyphs = recognize(image, crop, image.size, "eng")
        self.assertEqual(len(Selection(glyphs).rows), 3)
        selected = Selection(rows_on_path(glyphs, path.passes))
        selected.all()
        self.assertEqual(selected.text, "First line\nLast line")

    def test_noncontiguous_characters(self):
        s = Selection([Glyph(c, Rect(i * 10, 0, 9, 20), 1, 1) for i, c in enumerate("ACGT")])
        s.begin(0)
        s.begin(2, toggle=True)
        self.assertEqual(s.text, "AG")
        s.begin(2, toggle=True)
        self.assertEqual(s.text, "A")

    def test_drag_past_short_line(self):
        s = Selection(
            [Glyph("A", Rect(0, 0, 12, 16), 0, 0), Glyph("B", Rect(120, 25, 12, 16), 1, 1)]
        )
        self.assertEqual(s.nearest((125, 6)), 0)
        self.assertEqual(s.nearest((1, 34)), 1)

    @unittest.skipUnless(shutil.which("tesseract"), "requires Tesseract")
    def test_local_engine(self):
        image = Image.new("RGB", (530, 140), "black")
        ImageDraw.Draw(image).text(
            (35, 34), "Blue moon", fill="white", font=ImageFont.load_default(46)
        )
        glyphs = recognize(image, (18, 24, 430, 125), image.size, "eng+chi_sim")
        s = Selection(glyphs)
        s.all()
        self.assertEqual(s.text, "Blue moon")
        self.assertAlmostEqual(glyphs[0].box.x, 35, delta=6)
        self.assertEqual(s.nearest(glyphs[-1].box.center), 7)
