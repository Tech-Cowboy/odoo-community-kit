"""Where the backups go: a bucket or a folder. Both can do the same few things, and everything else in this package doesn't ask which one it is.

Every database has a folder of its own in there, with a piece of its number in the name, and each backup a folder in that:

    nursery-1a2b3c4d/server.json
    nursery-1a2b3c4d/2026-12-27_080000Z/about.json, contents.json.enc, database.dump.enc, files.tar.enc

Whatever else lies in the bucket or the folder is never touched."""
import contextlib
import errno
import json
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from odoo.tools import config

from . import plan
from .problems import Problem, size
from .s3 import Bucket, whole

NAME = re.compile(r"\d{4}-\d\d-\d\d_\d{6}Z")  # a folder of ours. The time is world time, so it is clear also in the night when the clocks change.
ABOUT = "about.json"  # written last. A folder without it is half a backup, and doesn't count.
PARTS = {"database", "files", "contents"}  # what every backup has, with .dump, .tar and .json behind it, and .enc if it is encrypted
OWNER = "server.json"  # which server makes its backups here, see Making.is_ours()


def place_of(settings):
    """The place from the settings, or what is missing in them."""
    kind = settings.get("place")
    needed = {"bucket": ("address", "bucket", "key", "secret"), "folder": ("folder",)}.get(kind, ("place",))
    if missing := [name for name in needed if not settings.get(name)]:
        raise Problem("missing", names=", ".join(missing))
    if kind == "bucket" and "/" in settings["bucket"]:  # it could write there, but would never find it again
        raise Problem("slash", bucket=settings["bucket"])
    series = settings["series"]
    return FolderPlace(settings["folder"], series) if kind == "folder" else BucketPlace(settings, series)


def name_of(settings):
    """What the place is called. Every line of the list keeps it: in another place, those from before are not there, and the list begins anew."""
    if settings.get("place") == "folder":
        return os.path.normpath(settings.get("folder", "").strip())
    bucket = settings.get("bucket", "").strip()
    return f"{urlsplit(whole(settings.get('address', ''), bucket)).hostname or ''}/{bucket}"


def is_ours(name):
    """A folder that is called like a backup, and this moment really exists. Somebody can have made any other one next to ours."""
    with contextlib.suppress(ValueError):
        return bool(NAME.fullmatch(name) and plan.moment(name))
    return False


def broken(parts, there):
    """The first part of a backup that is gone, or that has another size than when it was sent. Or nothing."""
    return next((part for part, sent in parts.items() if there.get(part) != sent["size"]), None)


class Place:
    def backups(self):
        """{name: {file: size}} of everything of this database, whole ones and half ones."""
        found = {}
        for name, length in self.names().items():
            backup, _slash, part = name.partition("/")
            if is_ours(backup) and part:
                found.setdefault(backup, {})[part] = length
        return found

    def whole(self):
        """The names of those that are complete, the newest first."""
        return plan.newest_first([name for name, parts in self.backups().items() if ABOUT in parts], datetime.now(timezone.utc))

    def about(self, backup):
        """What is written about it. If nobody can read that, only this one is broken, and all others go on."""
        with contextlib.suppress(ValueError, TypeError, AttributeError, KeyError):
            about = json.loads(b"".join(self.get(f"{backup}/{ABOUT}")))
            datetime.fromisoformat(about["finished"].replace("Z", "+00:00"))
            if {"name", "encrypted"} <= about.keys() and {part.split(".")[0] for part, sent in about["parts"].items() if sent["size"] and sent["sha256"]} >= PARTS:
                return about
        raise Problem("damaged", part=ABOUT)

    def remove(self, backup):
        """about.json goes first: if the rest doesn't, it is half a backup and gets cleared away another day."""
        if NAME.fullmatch(backup):
            for part in sorted(self.backups().get(backup, ()), key=lambda part: part != ABOUT):
                self.delete(f"{backup}/{part}")

    def owner(self):
        """The number of the server that makes its backups here, if there is one yet. If nobody can read it, the next one to come puts its own there:
        one broken small file is no reason to make no more backups."""
        if OWNER in self.names():
            with contextlib.suppress(ValueError, TypeError, KeyError):
                return json.loads(b"".join(self.get(OWNER)))["server"]
        return ""

    def belongs_to(self, server):
        self.put(OWNER, [json.dumps({"server": server, "what": "The server that makes these backups. No other one writes in here."}).encode()])

    def try_the_door(self, expected=False):
        """Write, read, find and delete something small first. A wrong key shows after a second that way, and not after an hour of work, or after the
        emergency: that begins with the list of what is there. "expected" says that there should be older backups of ours already."""
        name, text = f"door-{secrets.token_hex(4)}.txt", b"Nightly Backup looks if it can write here."
        self.put(name, [text])
        try:
            if b"".join(self.get(name)) != text:
                raise Problem("different", part=name)
            if name not in self.names():
                raise Problem("unseen")
        finally:
            self.delete(name)

    def check_room(self, needed):
        """A folder can be full. A bucket says so itself, and nobody knows before."""

    def is_beside_odoo(self):
        """On the same disk as Odoo itself? Then both would be gone together."""
        return False


class BucketPlace(Place):
    def __init__(self, settings, series):
        self.bucket = Bucket(settings["address"], settings["bucket"], settings["key"], settings["secret"], settings.get("region"))
        self.series = series

    def put(self, name, blocks, expected=0):
        self.bucket.put(f"{self.series}/{name}", blocks, expected)

    def get(self, name):
        return self.bucket.get(f"{self.series}/{name}")

    def names(self):
        return {name.removeprefix(f"{self.series}/"): length for name, length in self.bucket.names(f"{self.series}/").items()}

    def delete(self, name):
        self.bucket.delete(f"{self.series}/{name}")

    def tidy(self):
        self.bucket.tidy(f"{self.series}/")


class FolderPlace(Place):
    def __init__(self, folder, series):
        self.folder, self.series = Path(folder.strip()), series
        self.home = self.folder / series

    def _problem(self, error):
        what = {errno.ENOSPC: "full", errno.EDQUOT: "full", errno.EFBIG: "full", errno.EACCES: "closed", errno.EPERM: "closed", errno.EROFS: "closed"}
        return Problem(what.get(error.errno, "folder"), folder=str(self.folder), said=error.strerror or "")

    def try_the_door(self, expected=False):
        """The folder itself is never made here. If a disk isn't connected, there is an empty folder in its place, or none. Then everything would
        land on the disk of the server and fill it up."""
        if not self.folder.is_dir():
            raise Problem("folder", folder=str(self.folder))
        if expected and not self.home.is_dir():
            raise Problem("unplugged", folder=str(self.folder))
        super().try_the_door()

    def put(self, name, blocks, expected=0):
        """Under another name until everything is on the disk, so that half a file never looks like a whole one."""
        path = self.home / name
        half = path.with_name(path.name + ".half")
        try:
            self.home.mkdir(mode=0o700, exist_ok=True)  # nobody else on this server has to look into it
            path.parent.mkdir(exist_ok=True)
            with open(half, "wb") as file:
                for block in blocks:
                    file.write(block)
                file.flush()
                os.fsync(file.fileno())
            os.replace(half, path)
        except OSError as error:
            raise self._problem(error) from None
        finally:
            with contextlib.suppress(OSError):
                half.unlink()

    def get(self, name):
        try:
            with open(self.home / name, "rb") as file:
                while block := file.read(1024 * 1024):
                    yield block
        except OSError as error:
            if error.errno == errno.ENOENT and self.home.is_dir():  # the disk is connected, only this file isn't there
                raise Problem("damaged", part=name.rpartition("/")[2]) from None
            raise self._problem(error) from None

    def names(self):
        found = {}
        for path in self.home.rglob("*") if self.home.is_dir() else ():
            with contextlib.suppress(OSError):  # gone since a moment ago: another program is at work there
                if path.is_file():
                    found[str(path.relative_to(self.home))] = path.stat().st_size
        return found

    def delete(self, name):
        path = self.home / name
        try:
            path.unlink(missing_ok=True)
            if path.parent != self.home and not any(path.parent.iterdir()):
                path.parent.rmdir()
        except OSError as error:
            raise self._problem(error) from None

    def tidy(self):
        """Nothing to do. A file that broke off lies in a half backup, and those are cleared away anyway."""

    def is_beside_odoo(self):
        return os.stat(self.folder).st_dev == os.stat(config["data_dir"]).st_dev

    def check_room(self, needed):
        """Leave some room, because a full disk stops everything else that lives on it."""
        free = shutil.disk_usage(self.folder).free
        needed = int(needed * 1.1) + 200_000_000
        if free < needed:
            raise Problem("room", needed=size(needed), free=size(free))
