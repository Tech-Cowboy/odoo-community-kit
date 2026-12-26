"""Every icon that browsers and phones ask for, made from the one square picture. Without a picture, the first letter of the name does it."""
import io

from PIL import Image, ImageDraw, ImageFont

from odoo.tools import file_path

from .colors import surface

LARGEST = 512
SIZES = {16, 32, 48, 96, 128, 180, 192, 256, LARGEST}  # the ones that are ever asked for
FONT = "web/static/fonts/lato/Lato-Bol-webfont.ttf"


def _open(data):
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture.convert("RGBA")


def _bytes(picture, kind="PNG"):
    out = io.BytesIO()
    picture.save(out, kind, optimize=True)
    return out.getvalue()


def readable(data):
    """True for a picture that icons can be made from. Drawings (SVG) can't: they have no pixels."""
    try:
        return bool(_open(data).size)
    except Exception:  # noqa: BLE001 - whatever is wrong with it, it's no picture
        return False


def _letter(name, color):
    """A round-cornered square in the main color with the first letter of the name."""
    back, text = surface(color)
    side = LARGEST
    picture = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle((0, 0, side - 1, side - 1), radius=side // 5, fill=back)
    font = ImageFont.truetype(file_path(FONT), int(side * 0.62))
    draw.text((side / 2, side / 2), (name.strip() or "?")[0].upper(), font=font, fill=text, anchor="mm")
    return picture


def _square(picture):
    """In the middle of a transparent square, so that nothing is stretched."""
    side = max(picture.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(picture, ((side - picture.width) // 2, (side - picture.height) // 2))
    return square


def _edge(picture):
    """The color along the edge if it's the same all around: then the picture can be made larger with it."""
    last = picture.width - 1
    middle = picture.width // 2
    corners = [picture.getpixel(place) for place in ((middle, 1), (1, middle), (last - 1, middle), (middle, last - 1))]
    first = corners[0]
    return first if first[3] > 250 and all(max(abs(a - b) for a, b in zip(first, other)) < 12 for other in corners) else None


def icon(data, name, color, size, whole=False):
    """One icon as PNG.

    :param whole: without transparent corners. Phones cut icons into their own shape, some a circle: so the picture gets smaller and stands on
        a full square, in the picture's own color where it has one all around, else on white.
    """
    source = _square(_open(data)) if data else _letter(name, color)
    if whole:
        back = _edge(source) or (255, 255, 255, 255)
        inside = int(size * (0.8 if back[:3] != (255, 255, 255) else 0.66))
        small = source.resize((inside, inside), Image.LANCZOS)
        full = Image.new("RGBA", (size, size), back)
        place = (size - inside) // 2
        full.alpha_composite(small, (place, place))
        return _bytes(full.convert("RGB"))
    return _bytes(source.resize((size, size), Image.LANCZOS))


def favicon(data, name, color):
    """The small icon of the browser tab, in the three sizes that browsers pick from."""
    source = _square(_open(data)) if data else _letter(name, color)
    out = io.BytesIO()
    source.resize((48, 48), Image.LANCZOS).save(out, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    return out.getvalue()


def is_light(data):
    """True for a logo that can't be seen on white paper."""
    if not data or not readable(data):
        return False
    small = _open(data).resize((40, 40))
    seen = [(red, green, blue) for red, green, blue, there in small.getdata() if there > 100]
    if len(seen) > 1500:  # it has its own background
        return False
    return bool(seen) and sum(0.2126 * red + 0.7152 * green + 0.0722 * blue for red, green, blue in seen) / len(seen) > 185

