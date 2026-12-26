from . import models


def uninstall_hook(env):
    """The pages of the week schedule show its own shifts again. Those of the bridge may be gone in a moment."""
    for name in ("action_schedule", "action_coming"):
        if page := env.ref(f"week_schedule.{name}", raise_if_not_found=False):
            page.res_model = "week.shift"
