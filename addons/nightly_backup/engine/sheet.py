"""The emergency sheet: everything that is needed to bring the database back when the server is gone, on one page of text.

People can read it, print it and put it into a drawer. The command reads it as well, so nobody has to type a key in an emergency."""
import re
from hashlib import sha256

from .problems import Problem

LINES = ("place", "address", "bucket", "region", "key", "secret", "folder", "series", "zone", "passphrase")
LINE = re.compile(r"^\s*(\w+)\s*=[ \t]*(.*?)\s*$", re.M)


def lines(settings):
    """One line for each, and one for each passphrase, the newest first."""
    return "\n".join(f"{name} = {value}" for name in LINES for value in settings.get(name, "").splitlines())


def mark(settings):
    """A short number for what is on it. When it is another one, the sheet has to be saved again."""
    return sha256(lines(settings).encode()).hexdigest()[:16]


def read(text):
    found = {"zone": "UTC"}
    for name, value in LINE.findall(text.replace("\ufeff", "")):
        if name == "passphrase" and "passphrase" in found:
            found["passphrase"] += "\n" + value
        elif name in LINES and value:
            found[name] = value
    if missing := [name for name in ("place", "series") if name not in found]:
        raise Problem("sheet", names=", ".join(missing))
    return found
