from . import controllers, models


def uninstall_hook(env):
    """The links stop working when this is taken off. So emails and texts about notices that still wait in Odoo's own lists don't go out any more."""
    messages = env["staff.notice.message"].search([])
    messages.mail_id.filtered(lambda mail: mail.state in ("outgoing", "exception")).cancel()
    messages.sms_id.filtered(lambda text: text.state in ("outgoing", "error")).action_set_canceled()
