"""Where the brand meets the screens: views and pages, labels and help texts, actions, and what the browser is told."""
from odoo import api, models
from odoo.tools import frozendict

from .words import WORD, mentions, rename, rename_html, rename_view


class View(models.Model):
    _inherit = "ir.ui.view"

    def _get_combined_archs(self):
        """Every screen and every page is put together here, once, and then kept in memory by Odoo."""
        context = self.env.context
        # Somebody who edits a page gets the text as it is stored. Else your name would be saved into it.
        edits = context.get("inherit_branding") or context.get("edit_translations") or self.env.protected(self._fields["arch"])
        if edits or not self.env["white.label"]._current():
            return super()._get_combined_archs()
        return super(View, self.with_context(white_label=True))._get_combined_archs()

    @api.depends_context("white_label")
    def _compute_arch(self):
        super()._compute_arch()
        brand = self.env.context.get("white_label") and self.env["white.label"]._current()
        if brand:
            for view in self:
                if mentions(view.arch) and view._is_from_a_module():
                    view.arch = rename_view(view.arch, brand)

    def _is_from_a_module(self):
        """Not made or changed by people. Website pages stay out of it too: there it's content, with claims that are only true for Odoo."""
        return bool(self.arch_fs) and not self.arch_updated and not (self.key or self.xml_id or "").startswith("website")


class Fields(models.Model):
    _inherit = "ir.model.fields"

    @api.model
    @api.ormcache("model_name", "self.env.lang", cache="stable")
    def _get_fields_cached(self, model_name):
        """Labels, help texts and choices of the fields."""
        fields = super()._get_fields_cached(model_name)
        brand = self.env["white.label"]._current()
        if not brand or "Odoo" not in str(fields):
            return fields
        own = set(self.sudo().search([("model", "=", model_name), ("state", "=", "manual")]).mapped("name"))  # made by people
        return frozendict({name: values if name in own else {
            **values,
            "help": rename(values["help"], brand),
            "field_description": rename(values["field_description"], brand),
            **({"selection": [(key, rename(label, brand)) for key, label in values["selection"]]} if "selection" in values else {}),
        } for name, values in fields.items()})


class Actions(models.Model):
    _inherit = "ir.actions.actions"

    def _get_action_dict(self):
        """The title of a screen, and what it says while it's empty."""
        action = super()._get_action_dict()
        brand = self.env["white.label"]._current()
        if brand and action.get("xml_id") and self.sudo().write_uid.id == api.SUPERUSER_ID:
            action.update({name: rename(action[name], brand) for name in ("name", "display_name") if name in action})
            action["help"] = rename_html(action.get("help"), brand)
        return action


class Pages(models.AbstractModel):
    _inherit = "ir.qweb"

    def _prepare_environment(self, values):
        """Every page and every email frame can ask for `white_label`."""
        brand = self.env["white.label"]._current()
        values["white_label"] = brand
        if brand:
            values["display_mobile_banner"] = False  # the regular summary by email advertises Odoo's own phone app
        return super()._prepare_environment(values)


class Http(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        return self._add_brand(super().session_info())

    def get_frontend_session_info(self):
        return self._add_brand(super().get_frontend_session_info())

    def _add_brand(self, info):
        brand = self.env["white.label"]._current()
        if brand:
            info["white_label"] = {**{key: brand[key] for key in ("name", "assistant", "support_url", "version")}, "word": WORD}
            # Browsers keep screens and texts for as long as this doesn't change. A changed brand makes them ask again.
            info["registry_hash"] = f"{info.get('registry_hash', '')}-{brand['version']}"
        return info
