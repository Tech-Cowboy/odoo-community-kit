import secrets

from odoo import _, api, fields, models
from odoo.addons.base.models.res_partner import _tz_get
from odoo.exceptions import UserError

from ..engine import notes

LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # without those that look like others, for whoever has to type it from paper
WHERE = ("place", "address", "bucket", "region", "key", "secret", "folder", "encrypt", "passphrase")  # when one of these changes, a new backup is made


def hours(_model):
    return [(str(hour), f"{hour % 12 or 12}:00 {'AM' if hour < 12 else 'PM'}") for hour in range(24)]


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    nightly_backup_place = fields.Selection(
        [("bucket", "A bucket in the cloud"), ("folder", "A folder on another disk")], "Where the backups go", config_parameter="nightly_backup.place")
    nightly_backup_address = fields.Char("Address of the bucket's server", config_parameter="nightly_backup.address")
    nightly_backup_bucket = fields.Char("Name of the bucket", config_parameter="nightly_backup.bucket")
    nightly_backup_region = fields.Char("Region", config_parameter="nightly_backup.region")
    nightly_backup_key = fields.Char("Key", config_parameter="nightly_backup.key")
    nightly_backup_folder = fields.Char("Folder", config_parameter="nightly_backup.folder")
    nightly_backup_hour = fields.Selection(hours, "Hour", config_parameter="nightly_backup.hour", default="2")
    nightly_backup_zone = fields.Selection(_tz_get, "Time zone", config_parameter="nightly_backup.zone", default=lambda self: self._nightly_backup_zone())
    nightly_backup_days = fields.Integer("Days", config_parameter="nightly_backup.days", default=30)
    nightly_backup_months = fields.Integer("Months", config_parameter="nightly_backup.months", default=12)
    nightly_backup_sunday = fields.Boolean("Try it every Sunday", config_parameter="nightly_backup.sunday")
    nightly_backup_encrypt = fields.Boolean("Encrypt the backups", config_parameter="nightly_backup.encrypt", default=True)
    nightly_backup_bell = fields.Char("Address to call after each good backup", config_parameter="nightly_backup.bell")
    # These two only go in. The page shows whether they are there, and the emergency sheet has them.
    nightly_backup_secret = fields.Char("Secret key")
    nightly_backup_passphrase = fields.Char("Passphrase")
    nightly_backup_has_secret = fields.Boolean(compute="_compute_nightly_backup_has")
    nightly_backup_has_passphrase = fields.Boolean(compute="_compute_nightly_backup_has")

    @api.depends("company_id")
    def _compute_nightly_backup_has(self):
        params = self.env["ir.config_parameter"].sudo()
        for settings in self:
            settings.nightly_backup_has_secret = bool(params.get_str("nightly_backup.secret"))
            settings.nightly_backup_has_passphrase = bool(params.get_str("nightly_backup.passphrase"))

    def _nightly_backup_zone(self):
        """A new Odoo has its company on world time. So the clock of whoever sets this up counts first."""
        return self.env.user.tz or self.env.company.partner_id.tz or "UTC"

    def set_values(self):
        self.env.flush_all()
        before = notes.settings_of(self.env.cr)
        super().set_values()
        self._nightly_backup_check()
        self._nightly_backup_keep_secrets()
        self.env.flush_all()
        after = notes.settings_of(self.env.cr)
        if after.get("place") and any(before.get(name) != after.get(name) for name in WHERE):
            backups = self.env["nightly.backup"].sudo()
            backups._ask(after, notes.lines(self.env.cr))
        elif before != after:
            self.env["nightly.backup"]._wake()

    def _nightly_backup_check(self):
        if self.nightly_backup_place and self.nightly_backup_days < 1:
            raise UserError(_("Keep the backups of at least one day."))
        if self.nightly_backup_months < 0:
            raise UserError(_("The number of months can't be below zero."))
        if self.nightly_backup_passphrase and len(self.nightly_backup_passphrase.strip()) < 12:
            raise UserError(_("Take a passphrase of at least 12 characters, or leave it empty, and a strong one is made for you."))

    def _nightly_backup_keep_secrets(self):
        params = self.env["ir.config_parameter"].sudo()
        if self.nightly_backup_secret:
            params.set_str("nightly_backup.secret", self.nightly_backup_secret.strip())
        earlier = params.get_str("nightly_backup.passphrase").splitlines()
        new = (self.nightly_backup_passphrase or "").strip()
        if not new and not earlier and self.nightly_backup_place and self.nightly_backup_encrypt:
            new = "-".join("".join(secrets.choice(LETTERS) for _letter in range(4)) for _group in range(6))
        if new and new not in earlier[:1]:
            # The earlier ones stay in the lines below it, because the older backups still need them.
            params.set_str("nightly_backup.passphrase", "\n".join([new, *(old for old in earlier if old != new)]))
        # Now that they are kept where they belong, don't leave them typed in this transient row: its row lingers in res_config_settings
        # until Odoo clears it, and a backup made in the meantime would carry the real secret out.
        if self.nightly_backup_secret or self.nightly_backup_passphrase:
            self.write({"nightly_backup_secret": False, "nightly_backup_passphrase": False})
