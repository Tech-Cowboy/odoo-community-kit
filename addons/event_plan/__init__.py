from . import controllers, models


def post_init_hook(env):
    """The examples are put in once, here, and not as a data file: an update of a data file would write over what you changed in them."""
    env["event.plan.checklist"]._add_examples()
