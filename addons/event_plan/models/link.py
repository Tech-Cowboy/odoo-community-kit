"""The link to the page for the day. It has a record of its own, so that nobody can slip in an easy key together with an event."""

import base64
import io
import re
import secrets
from datetime import timedelta
from ipaddress import ip_address
from urllib.parse import urlsplit

import qrcode
import qrcode.image.svg

from odoo import api, fields, models
from odoo.http import request

from ..clock import DAYS_AFTER, now


def only_here(address):
    """Is this an address like "localhost"? Every computer and every phone calls itself that, so it leads nobody anywhere else."""
    host = urlsplit(address).hostname or ""
    try:
        return ip_address(host).is_loopback or ip_address(host).is_unspecified
    except ValueError:
        return host == "localhost" or host.endswith(".localhost")


class EventPlanLink(models.Model):
    _name = "event.plan.link"
    _description = "Link to the page for the day of an event"

    event_id = fields.Many2one("event.event", "Event", required=True, ondelete="cascade")
    key = fields.Char("Key", required=True, default=lambda self: secrets.token_urlsafe(18))

    _one_for_an_event = models.UniqueIndex("(event_id)", "This event already has a link.")
    _key_once = models.UniqueIndex("(key)", "This key is taken.")

    @api.model
    def _find_event(self, key):
        """The event that belongs to a key, as long as the page is open. Everything else is "not found", without saying why.

        A key is only ever letters, digits, "-" and "_" (secrets.token_urlsafe). Anything else — a stray character, a null byte — is not a key:
        turned away here, so it never reaches the database as a search and never becomes a 500 with a traceback in the log."""
        looks_right = key and len(key) >= 20 and re.fullmatch(r"[A-Za-z0-9_-]+", key)
        event = self.sudo().search([("key", "=", key)], limit=1).event_id if looks_right else self.env["event.event"].sudo()
        return event if event.active and event.date_end + timedelta(days=DAYS_AFTER) >= now() else event.browse()

    def _address(self):
        """Where this Odoo is, and how we know: "set" by an administrator, or "guessed", or only "here", on this computer.

        After the installation Odoo says "localhost", until an administrator has logged in once from somewhere else. Until then the best answer is the
        address at which the person who looks at the link has opened Odoo. A browser may claim anything there, so it only counts for this one answer,
        is never kept, and the page says that it was guessed. What somebody has set always comes first.
        """
        address = self.event_id.get_base_url().rstrip("/")
        if not only_here(address):
            return address, "set"
        if request:
            address = request.httprequest.url_root.rstrip("/")
        return address, "here" if only_here(address) else "guessed"

    def _url(self):
        self.ensure_one()
        return "%s/event-day/%s" % (self._address()[0], self.key)

    def _picture(self):
        """The link as a QR code. Drawn here, not by a service somewhere: nobody else gets to know the link."""
        code = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=0)
        code.add_data(self._url())
        file = io.BytesIO()
        code.make_image(image_factory=qrcode.image.svg.SvgPathImage).save(file)
        return "data:image/svg+xml;base64," + base64.b64encode(file.getvalue()).decode()
