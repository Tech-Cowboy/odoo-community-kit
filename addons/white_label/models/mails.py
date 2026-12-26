"""Emails: Odoo's own templates speak of your system, and nothing is purple."""
import re

from odoo import api, fields, models

from .colors import STOCK
from .words import rename, rename_html

PURPLE = re.compile(rf"{STOCK}(?=[^<>]*>)", re.IGNORECASE)  # inside of a tag, so never in what somebody wrote


def recolor(body, brand):
    return type(body)(PURPLE.sub(brand["colors"]["strong"], body)) if body and brand else body


class Render(models.AbstractModel):
    _inherit = "mail.render.mixin"

    def _render_template(self, template_src, model, res_ids, engine="inline_template", add_context=None, options=None):
        brand = self.env["white.label"]._current()
        if brand and engine != "qweb_view" and (self._is_untouched_template() or model == "digest.tip"):  # tips are a part of the regular summary
            template_src = rename_html(template_src, brand) if engine == "qweb" else rename(template_src, brand)
        found = super()._render_template(template_src, model, res_ids, engine=engine, add_context=add_context, options=options)
        return {res_id: recolor(text, brand) for res_id, text in found.items()}

    def _is_untouched_template(self):
        """A template that came with a module and that nobody has changed since."""
        return self._name == "mail.template" and len(self) == 1 and bool(self.sudo().template_fs) and self.sudo().write_uid.id == api.SUPERUSER_ID


class Mail(models.Model):
    _inherit = "mail.mail"

    def _prepare_outgoing_body(self):
        return recolor(super()._prepare_outgoing_body(), self.env["white.label"]._current())


class Thread(models.AbstractModel):
    _inherit = "mail.thread"

    def _notify_by_web_push_prepare_payload(self, message, force_record_name=False):
        """The picture in a notification on the phone."""
        payload = super()._notify_by_web_push_prepare_payload(message, force_record_name=force_record_name)
        brand = self.env["white.label"]._current()
        if brand and "odoo-icon" in payload.get("options", {}).get("icon", ""):
            payload["options"]["icon"] = f"/white_label/icon/192?v={brand['version']}"
        return payload


class Company(models.Model):
    _inherit = "res.company"

    email_secondary_color = fields.Char(default=lambda self: self.env["white.label"].sudo().search([("in_use", "=", True)]).mail_color or STOCK)
    email_color_before = fields.Char(readonly=True, copy=False)  # what the brand has replaced, see _apply_companies

    @api.model_create_multi
    def create(self, vals_list):
        """A new company starts with the color of the brand. Without the brand, it would have started with Odoo's."""
        companies = super().create(vals_list)
        color = self.env["white.label"].sudo().search([("in_use", "=", True)], limit=1).mail_color
        if color:
            companies.sudo().filtered(lambda company: (company.email_secondary_color or "").lower() == color.lower()).email_color_before = STOCK
        return companies
