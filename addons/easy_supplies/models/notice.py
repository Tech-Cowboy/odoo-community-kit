"""Who hears what.

Whoever orders hears about a supply once: when the first person says that it runs low, or in the morning when the page works that out by
itself. Whoever said so hears when it is ordered, when it is here, or what the answer is. Nobody hears about what they did themselves.
Messages go the way each person chose in their profile, by email or in Odoo."""
import logging
from datetime import timedelta

from markupsafe import Markup

from odoo import api, fields, models
from odoo.tools import format_date

_logger = logging.getLogger(__name__)

MORNING = 7  # o'clock, by the clock on the wall


class EasySupplyReport(models.Model):
    _inherit = "easy.supply.report"

    def _tell(self, people, title, text=""):
        """One message to each of these people. What it is about stands above it, and a phone shows only the first words, so they say what happened."""
        self.ensure_one()
        people = people.sudo().filtered(lambda user: user.active and not user.share) - self.env.user
        if people:
            self.sudo().message_notify(
                partner_ids=people.partner_id.ids, subject=f"{title}: {self.name}",
                body=Markup("<p><b>%s.</b> %s</p>") % (title, text),
                email_layout_xmlid="mail.mail_notification_layout", model_description=self.env._("supply"),  # the button in the email: "View supply"
            )

    def _tell_buyers(self):
        """Somebody says that it runs low."""
        _ = self.env._
        left = _("%s left.", self.left)  # "2 bags left." or "None left."
        said = [left[:1].upper() + left[1:]] if self.left else []
        said += [f"“{self.note}”"] if self.note else []
        self._tell(self.env["easy.supplies"]._buyers(), _("Runs low") if self.product_id else _("Please get"), " ".join(said))

    def _day_in_words(self, day):
        """Tuesday, January 5"""
        return format_date(self.env, day, date_format="EEEE, MMMM d")

    def _get_access_action(self, access_uid=None, force_website=False):
        """Where the button in an email leads: to the page, not to a form of Odoo."""
        self.ensure_one()
        user = self.env["res.users"].browse(access_uid) if access_uid else self.env.user
        if user.share or force_website:
            return super()._get_access_action(access_uid=access_uid, force_website=force_website)
        page = f"/odoo/supplies/{self.product_id.id}" if self.product_id else "/odoo/supplies"
        return {"type": "ir.actions.act_url", "url": page, "target": "self", "res_id": self.id}


class EasySupplies(models.AbstractModel):
    _inherit = "easy.supplies"

    @api.model
    def _buyers(self):
        """Whoever has the tick, in this company. If nobody has it, the administrators, or nobody would hear about it."""
        users = self.env["res.users"].sudo()
        here = [("share", "=", False), ("company_ids", "in", self.env.company.id)]
        return (users.search([("all_group_ids", "in", self.env.ref("easy_supplies.group_buyer").id), *here])
                or users.search([("all_group_ids", "in", self.env.ref("base.group_system").id), *here]))

    @api.model
    def _changed(self):
        """Pages that are open anywhere load again."""
        self.env.ref("base.group_user").sudo()._bus_send("easy_supplies.changed", {})

    # ---- in the morning --------------------------------------------------------------------------------------------------------------------------

    @api.model
    def _cron_morning(self):
        """Every hour: is it seven in the morning somewhere? A company where something is wrong must not keep the others from hearing, and Odoo
        switches a job off when it fails again and again. So a problem goes into the log and the next hour tries again."""
        for company in self.env["res.company"].sudo().search([]):
            try:
                with self.env.cr.savepoint():
                    self.with_company(company)._morning()
            except Exception:  # whatever it is
                _logger.exception("Supplies: the morning message of %s did not go out", company.name)

    @api.model
    def _runs_low(self, product, one):
        """As if nothing were on its way, when all of it should have been here already."""
        return all(order["late"] for order in one["coming"]) and self._state(product, {**one, "coming": []}) in ("out", "low")

    @api.model
    def _morning_words(self, product, one):
        """none left. Or: none left, ordered at Corner Hardware and should have been here on Friday, January 8"""
        words = self._in_words(product, one)
        if not one["coming"]:
            return words
        order = one["coming"][0]
        return self.env._(
            "%(amount)s, ordered at %(store)s and should have been here on %(day)s", amount=words, store=order["store"],
            day=format_date(self.env, order["day"], date_format="EEEE, MMMM d"))

    @api.model
    def _morning(self):
        """What has begun to run low without anybody saying so, in one message for each morning. Each supply is mentioned once, until there is enough
        again. What is ordered is not in it, unless that order is late: otherwise an order that was forgotten would keep it quiet for good."""
        buyers = self._buyers()
        settings = self.env["ir.config_parameter"].sudo()
        if not buyers or not settings.get_bool("easy_supplies.morning", True):
            return
        page = self.with_user(buyers[0]).sudo()  # the clock on the wall of whoever orders, when the company has none
        now = fields.Datetime.now()
        today = page._today()
        if self.env.company.supply_morning == today or page._day_of(now - timedelta(hours=MORNING)) != today:  # done already, or it is before seven
            return
        self.env.company.sudo().supply_morning = today
        products = page._supplies()
        stock, reports = page._stock(products), page.env["easy.supply.report"]._waiting(products)
        told = reports.filtered(lambda report: report.state == "open").product_id
        low = products.filtered(lambda product: page._runs_low(product, stock[product.id]))
        (products - low).filtered("supply_told_on").supply_told_on = False
        new = low.filtered(lambda product: not product.supply_told_on)
        new.supply_told_on = today
        new -= told  # somebody said so already, and that was a message of its own
        if new:
            # A new line between two parts, because Odoo's list of messages shows the text without the tags, all in one line.
            lines = Markup("\n").join(Markup("<li><b>%s</b>, %s</li>") % (product.display_name, page._morning_words(product, stock[product.id])) for product in new)
            self.env["mail.thread"].sudo().message_notify(
                partner_ids=buyers.partner_id.ids, subject=self.env._("Runs low: %s", ", ".join(new.mapped("display_name"))),
                body=Markup("<p>%s</p>\n<ul>%s</ul>\n<p><a href='/odoo/supplies'>%s</a></p>") % (
                    self.env._("Good morning. This runs low:"), lines, self.env._("Open the list")),
                email_layout_xmlid="mail.mail_notification_layout",
            )
