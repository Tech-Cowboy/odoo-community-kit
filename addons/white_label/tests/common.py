import io

from PIL import Image

from odoo.tools import BinaryBytes


def picture(color=(47, 107, 79, 255), size=(400, 400)):
    out = io.BytesIO()
    Image.new("RGBA", size, color).save(out, "PNG")
    return BinaryBytes(out.getvalue())


BRAND = {
    "in_use": True, "name": "Juniper Desk", "assistant": "Juniper", "main_color": "#2f6b4f", "accent_color": "#a94a22", "panel_color": "#24523d",
    "login_text": "Good morning", "footer": "Juniper Lane Nursery, 12 Orchard Road", "support": "help@juniperlane.example",
}
