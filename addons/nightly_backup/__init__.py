from . import models


def uninstall_hook(env):
    """The keys and the passphrase don't stay behind. The backups do, and the emergency sheet still opens them."""
    env["ir.config_parameter"].search([("key", "=like", "nightly_backup.%")]).unlink()
