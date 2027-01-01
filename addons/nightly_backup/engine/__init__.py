"""Everything that makes a backup and brings it back. It works without Odoo's models, on purpose: a backup still has to be made when Odoo
itself can't start any more, for example because an update went wrong. That is exactly when somebody needs one."""
