import io
import random

from PIL import Image

from odoo.tests import TransactionCase, tagged

from ..models import colors, pictures
from .common import picture


@tagged("post_install", "-at_install")
class TestColors(TransactionCase):

    def test_text_can_be_read_on_every_color(self):
        some = random.Random(20)
        picks = [f"#{some.randrange(2 ** 24):06x}" for _ in range(3000)] + ["#ffffff", "#000000", "#ffcc00", "#ffff00", "#00ff00", "#808080", "#ff0000"]
        for pick in picks:
            found = colors.palette(pick, pick, pick)
            for text, behind in (
                (found["on_bar"], found["bar"]), (found["on_bar"], found["bar_over"]), (found["strong"], colors.WHITE), (found["strong"], colors.PAPER),
                (found["link"], colors.PAPER), (found["link"], found["soft"]), (found["on_panel"], found["panel"]), (found["on_panel"], found["panel_deep"]),
            ):
                self.assertGreaterEqual(colors.contrast(text, behind), colors.READABLE, f"{text} on {behind}, made from {pick}")

    def test_a_dark_color_stays_as_it_is(self):
        self.assertEqual(colors.palette("#2f6b4f", "#a94a22", "#24523d")["bar"], "#2f6b4f")
        self.assertEqual(colors.palette("#2f6b4f", "#a94a22", "#24523d")["link"], "#a94a22")

    def test_a_light_color_gets_dark_text(self):
        found = colors.palette("#ffcc00", "#ffcc00", "#ffcc00")
        self.assertEqual((found["bar"], found["on_bar"]), ("#ffcc00", colors.INK))
        self.assertNotEqual(found["link"], "#ffcc00", "yellow links on white can't be read")

    def test_ways_to_write_a_color(self):
        self.assertEqual([colors.clean(color) for color in ("#2F6B4F", "2f6b4f", " #abc ", "green", "#12345", "", None)],
                         ["#2f6b4f", "#2f6b4f", "#aabbcc", None, None, None, None])

    def test_icons_in_every_size(self):
        for data in (picture().content, picture(size=(300, 120)).content, b""):
            for size in pictures.SIZES:
                for whole in (False, True):
                    icon = Image.open(io.BytesIO(pictures.icon(data, "Juniper Desk", "#2f6b4f", size, whole=whole)))
                    self.assertEqual((icon.size, icon.format), ((size, size), "PNG"))
                    if whole:
                        self.assertEqual(icon.mode, "RGB", "phones put black behind transparent corners")
        self.assertEqual(Image.open(io.BytesIO(pictures.favicon(b"", "Juniper Desk", "#2f6b4f"))).ico.sizes(), {(16, 16), (32, 32), (48, 48)})

    def test_a_white_logo_is_noticed(self):
        logo = Image.new("RGBA", (200, 60), (0, 0, 0, 0))
        for color, light in (((255, 255, 255, 255), True), ((30, 70, 50, 255), False)):
            logo.paste(color, (20, 20, 120, 40))
            out = io.BytesIO()
            logo.save(out, "PNG")
            self.assertEqual(pictures.is_light(out.getvalue()), light)
        self.assertFalse(pictures.is_light(picture((255, 255, 255, 255)).content), "a logo with a background of its own")
