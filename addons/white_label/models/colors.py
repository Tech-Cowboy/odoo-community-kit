"""Colors that stay readable.

People pick any color they like. Here it's decided which text goes on it, and how dark it has to be where it is the text itself. The
measure is the contrast of the web guidelines (WCAG): 4.5 to 1 is what small text needs."""
import colorsys
import re

READABLE = 4.5
WHITE, INK = "#ffffff", "#1b1f24"
PAPER = "#f1f3f5"  # the darkest of the light greys that colored text stands on
STOCK = "#875A7B"  # the purple that Odoo puts into emails


def clean(color):
    """ "#abc" or "2F6B4F" as "#aabbcc", or nothing if it isn't a color."""
    digits = (color or "").strip().lstrip("#").lower()
    if len(digits) == 3:
        digits = "".join(digit * 2 for digit in digits)
    return f"#{digits}" if re.fullmatch(r"[0-9a-f]{6}", digits) else None


def _rgb(color):
    return [int(color[place:place + 2], 16) / 255 for place in (1, 3, 5)]


def brightness(color):
    red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in _rgb(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one, other):
    dark, light = sorted((brightness(one), brightness(other)))
    return (light + 0.05) / (dark + 0.05)


def mix(color, other, share):
    """This much of the other color in it: 0 is none, 1 is all."""
    return "#" + "".join(f"{round((own + (new - own) * share) * 255):02x}" for own, new in zip(_rgb(color), _rgb(other)))


def darken(color, behind):
    """The same color, just dark enough to be read on what is behind it. Only its lightness changes, so blue stays blue."""
    hue, light, full = colorsys.rgb_to_hls(*_rgb(color))
    while contrast(color, behind) < READABLE and light > 0:
        light = max(light - 0.01, 0)
        color = "#" + "".join(f"{round(part * 255):02x}" for part in colorsys.hls_to_rgb(hue, light, full))
    return color


def surface(color):
    """A color to put text on, and the text for it. White text if it can be read, or nearly: then the color gets a little darker."""
    if contrast(color, WHITE) >= 3:
        return darken(color, WHITE), WHITE
    return color, INK


def palette(main, accent, panel):
    """Everything the screens need, from the three colors that people pick."""
    bar, on_bar = surface(main)
    side, on_side = surface(panel)
    soft = mix(accent, WHITE, 0.86)
    return {
        "bar": bar, "on_bar": on_bar,  # top bar and buttons
        "bar_over": mix(bar, INK if on_bar == WHITE else WHITE, 0.18),  # with the mouse on them
        "strong": darken(main, PAPER),  # the main color as text, line or check mark on white
        "link": darken(accent, min(PAPER, soft, key=brightness)), "soft": soft,  # links, and the back of what is selected
        "accent": accent,
        "panel": side, "on_panel": on_side,  # the colored part of the login page
        "panel_deep": mix(side, INK if on_side == WHITE else WHITE, 0.35),
    }


def stylesheet(colors):
    """The variables that Odoo's own stylesheets are built with. Odoo builds them once after a change, not for each page."""
    names = {
        "o-community-color": "bar", "o-brand-odoo": "bar", "o-enterprise-color": "strong", "o-brand-primary": "strong",
        "o-enterprise-action-color": "link", "o-main-link-color": "link", "o-component-active-border": "link", "o-component-active-bg": "soft",
        "o-navbar-background": "bar", "o-navbar-entry-color": "on_bar", "o-navbar-entry-color--hover": "on_bar",
        "o-navbar-entry-color--active": "on_bar", "o-navbar-brand-color": "on_bar", "o-navbar-entry-bg--hover": "bar_over",
        "o-navbar-entry-bg--active": "bar_over",
    }
    button = {
        "background": "bar", "border": "bar", "color": "on_bar", "hover-background": "bar_over", "hover-border": "bar_over", "hover-color": "on_bar",
        "active-background": "bar_over", "active-border": "bar_over", "active-color": "on_bar",
        "disabled-background": "bar", "disabled-border": "bar", "disabled-color": "on_bar",
    }
    return "\n".join([
        "// Made from the colors under Settings > Your brand. Change them there: this text is written again each time.",
        *(f"${name}: {colors[color]};" for name, color in names.items()),
        f"$o-frontend-min-contrast-ratio: {READABLE};",
        '$o-btns-bs-override: ("primary": (' + ", ".join(f"{part}: {colors[color]}" for part, color in button.items()) + "));",
        "",
    ])
