"""The brand: one record, kept in memory, because every screen asks for it."""
import re

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import BinaryBytes
from odoo.tools.translate import code_translations

from . import colors, pictures

SHEET = "/_custom/white_label.colors.scss"  # not a file: Odoo's stylesheets read it from an attachment with this address
COLORS = ["main_color", "accent_color", "panel_color"]


def help_word(lang):
    """ "Help" in the reader's language. Odoo has it in all of them already, for the menu of the user."""
    words = code_translations.get_web_translations("web", lang or "en_US")["messages"]
    return next((word["string"] for word in words if word["id"] == "Help"), "Help")


class WhiteLabel(models.Model):
    _name = "white.label"
    _description = "Your brand"

    in_use = fields.Boolean("Use your own brand")
    name = fields.Char("Name of the system", required=True)
    logo = fields.Image(max_width=1024, max_height=1024)
    icon = fields.Image(max_width=1024, max_height=1024)
    logo_is_light = fields.Boolean(compute="_compute_logo_is_light", store=True)
    main_color = fields.Char("Main color", required=True, default="#2f6b4f")
    accent_color = fields.Char("Accent color", required=True, default="#a94a22")
    panel_color = fields.Char("Login page color", required=True, default="#24523d")
    panel_image = fields.Image("Login page picture", max_width=1920, max_height=1920)
    login_text = fields.Char("Line on the login page", translate=True)
    footer = fields.Char("Footer line", translate=True)
    support = fields.Char("Help address or link")
    assistant = fields.Char("Name of the assistant")

    # To bring back what was there: how the assistant was called and looked, and the color that was written into the companies
    old_assistant = fields.Char(readonly=True)
    old_assistant_image = fields.Binary(readonly=True)
    mail_color = fields.Char(readonly=True)

    @api.depends("logo")
    def _compute_logo_is_light(self):
        for brand in self:
            brand.logo_is_light = pictures.is_light(brand.logo.content)

    @api.constrains("name", "assistant")
    def _check_name(self):
        for brand in self:
            if re.search(r"[<>\n]", brand.name + (brand.assistant or "")):
                raise ValidationError(self.env._("Please write names without < and >."))

    @api.constrains("icon")
    def _check_icon(self):
        for brand in self:
            if brand.icon and not pictures.readable(brand.icon.content):
                raise ValidationError(self.env._("Please choose a PNG or JPG picture as the icon. The small icons of browsers and phones are made from it."))

    @api.constrains(*COLORS)
    def _check_colors(self):
        for brand in self:
            if not all(colors.clean(brand[name]) for name in COLORS):
                raise ValidationError(self.env._("Please give each color as # and six digits, like #2f6b4f."))

    @api.model
    def _get(self):
        """The one brand of this database."""
        return self.sudo().search([], limit=1) or self.sudo().create({"name": self.env.company.name})

    @api.model
    def _current(self):
        """What the screens need to know, or False while it's off. Odoo asks for texts and pages while it's still starting: then it's off too."""
        return self._read_current() if self.pool.ready else False

    @api.model
    @api.ormcache("self.env.lang", cache="stable")
    def _read_current(self):
        brand = self.sudo().search([("in_use", "=", True)], limit=1)
        if not brand:
            return False
        return {
            "name": brand.name,
            "assistant": brand.assistant or self.env._("%s Assistant", brand.name),
            "login_text": brand.login_text or "",
            "footer": brand.footer or "",
            "support": brand.support or "",
            "support_url": brand._support_url(),
            "help": help_word(self.env.lang),
            "colors": colors.palette(*(colors.clean(brand[name]) for name in COLORS)),
            "has_logo": bool(brand.logo),
            "logo_in_mails": bool(brand.logo) and pictures.readable(brand.logo.content),  # drawings (SVG) don't show in most mail programs
            "logo_is_light": brand.logo_is_light,
            "has_panel_image": bool(brand.panel_image),
            "version": int(brand.write_date.timestamp() * 1000),
        }

    def _support_url(self):
        address = (self.support or "").strip()
        if not address:
            return ""
        if re.match(r"https?://", address):
            return address
        if re.fullmatch(r"[^@\s/]+@[^@\s/]+", address):
            return f"mailto:{address}"
        if re.fullmatch(r"[-+() \d.]{5,}", address):
            return "tel:" + re.sub(r"[^+\d]", "", address)
        return f"https://{address}"

    def write(self, vals):
        for name in set(COLORS) & set(vals):
            vals = {**vals, name: colors.clean(vals[name]) or vals[name]}
        # Saving the settings writes everything, changed or not. Only a real change is worth new stylesheets and empty caches.
        vals = {name: value for name, value in vals.items() if any(not brand._is_same(name, value) for brand in self)}
        if not vals:
            return True
        result = super().write(vals)
        self._apply()
        return result

    def _is_same(self, name, value):
        field = self._fields[name]
        if field.type == "binary":
            new = field.convert_to_cache(value, self)
            return bytes(new.content if new else b"") == bytes(self[name].content)
        return field.convert_to_cache(value, self) == field.convert_to_cache(self[name], self)

    def _apply(self):
        """Bring the few things that are stored elsewhere in line with the brand. All the rest reads the brand itself."""
        self.ensure_one()
        self._apply_colors()
        self._apply_companies()
        self._apply_assistant()
        for cache in ("stable", "templates", "assets"):
            self.env.transaction.invalidate_ormcache(cache)
        self.env["ir.ui.view"].invalidate_model(["arch"])

    def _apply_colors(self):
        files, assets = self.env["ir.attachment"].sudo(), self.env["ir.asset"].sudo()
        file = files.search([("url", "=", SHEET)])
        if not self.in_use:
            assets.with_context(active_test=False).search([("path", "=", SHEET)]).unlink()
            file.unlink()
            return
        text = colors.stylesheet(colors.palette(*(self[name] for name in COLORS)))
        if not file:
            files.create({"name": "white_label.colors.scss", "type": "binary", "mimetype": "text/scss", "url": SHEET, "raw": BinaryBytes(text.encode())})
            assets.create({"name": "Your brand: colors", "bundle": "web._assets_primary_variables", "directive": "prepend", "path": SHEET})
        elif file.raw.content != text.encode():
            file.raw = BinaryBytes(text.encode())

    def _apply_companies(self):
        """The buttons in emails and the pages for customers have the color that's set for each company. Only Odoo's purple is replaced. What a
        company had before is kept with it: that comes back, and a company that chose its own color never loses it, even if it's the same one."""
        new = colors.palette(*(self[name] for name in COLORS))["strong"] if self.in_use else False
        for company in self.env["res.company"].sudo().with_context(active_test=False).search([]):
            color, before = (company.email_secondary_color or "").lower(), company.email_color_before
            if before and color != (self.mail_color or "").lower():
                before = False  # somebody has chosen another one since
            if new and color == colors.STOCK.lower():
                before = company.email_secondary_color
            if before:
                company.email_secondary_color = new or before
            company.email_color_before = new and before
        super().write({"mail_color": new})

    def unlink(self):
        """Switched off first, or the colors and the name of the assistant would stay without a way to change them."""
        for brand in self.filtered("in_use"):
            brand.in_use = False
        return super().unlink()

    def _apply_assistant(self):
        robot = self.env.ref("base.partner_root").sudo()
        name = self.assistant or self.env._("%s Assistant", self.name)
        if self.in_use:
            if not self.old_assistant:
                super().write({"old_assistant": robot.name, "old_assistant_image": BinaryBytes(robot.image_1920.content)})
            robot.write({"name": name, "image_1920": BinaryBytes(pictures.icon(self.icon.content, self.name, self.main_color, 512))})
        elif self.old_assistant:
            robot.write({"name": self.old_assistant, "image_1920": BinaryBytes(self.old_assistant_image.content)})
            super().write({"old_assistant": False, "old_assistant_image": False})

    @api.model
    def preview(self, main, accent, panel):
        """The colors as they'll be used, for the preview, and in words what was changed about them."""
        main, accent, panel = (colors.clean(color) or colors.INK for color in (main, accent, panel))
        found = colors.palette(main, accent, panel)
        notes = []
        if found["on_bar"] == colors.INK:
            notes.append(self.env._("The main color is light, so its buttons get dark text."))
        elif found["bar"] != main:
            notes.append(self.env._("The main color is used a little darker, so that white text on it can be read."))
        if found["link"] != accent:
            notes.append(self.env._("Links use a darker tone of the accent color, so that they can be read on white."))
        if found["panel"] != panel:
            notes.append(self.env._("The login page color is used a little darker, so that the text on it can be read."))
        return {"colors": found, "notes": notes}
