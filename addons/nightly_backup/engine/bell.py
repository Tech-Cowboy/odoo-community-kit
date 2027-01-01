"""An address that is called after each good backup.

A server that is switched off can't warn anybody. So somebody else has to notice that it has become quiet. Services like Healthchecks.io give you
an address, expect a call every day, and write to you when none comes."""
import logging
from urllib.parse import urlsplit

import requests

_logger = logging.getLogger(__name__)


def ring(settings):
    """If nobody answers, the backup is good all the same. The address is like a password for that service, so only its host goes into the log."""
    if address := settings.get("bell"):
        try:
            requests.get(address, timeout=20).raise_for_status()
        except requests.RequestException as error:
            _logger.warning("%s: nobody answered at %s: %s", settings["database"], urlsplit(address).hostname, type(error).__name__)
