"""What comes back from the place, opened and compared with what was sent. Used right after each backup, and when one is brought back."""
import contextlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
from hashlib import sha256

from odoo.tools.misc import find_pg_tool

from . import seal
from .inside import last_words, surroundings
from .problems import Problem


def passphrase_for(about, passphrases):
    """The one that fits. It fits only if this is still what was written down when the backup was made."""
    if not about["encrypted"]:
        return ""
    for passphrase in passphrases.splitlines():
        if seal.mark(about, passphrase) == about.get("mark"):
            return passphrase
    raise Problem("passphrase")


def fetch(place, about, part, passphrase, seen=lambda length: None):
    """One part of a backup, opened. At the end it is compared with what was sent, so only somebody who has read all of it can trust it."""
    file, passphrase = (f"{part}.enc", passphrase) if about["encrypted"] else (part, "")
    length, fingerprint, lost = 0, sha256(), None

    def raw():
        nonlocal length, lost
        try:
            for block in place.get(f"{about['name']}/{file}"):
                length += len(block)
                fingerprint.update(block)
                seen(len(block))
                yield block
        except Problem as problem:
            lost = problem  # it never came. That is something else than a part that came back different.
            raise

    blocks, trouble = raw(), None
    try:
        yield from seal.open_again(blocks, passphrase)
    except Problem as problem:
        trouble = problem
    for _block in blocks:
        pass  # the rest, if it could not be opened
    if lost:
        raise lost
    if {"size": length, "sha256": fingerprint.hexdigest()} != about["parts"][file]:
        raise Problem("different", part=part)
    if trouble:
        raise trouble


def contents(place, about, passphrase):
    return json.loads(b"".join(fetch(place, about, "contents.json", passphrase)))


def feed(command, blocks, env=None):
    """Gives all of it to a program: (how it ended, what it said, what it complained about). It is read to the end, also when the program has had
    enough, because only then it is sure that everything was right."""
    with tempfile.TemporaryFile() as said, tempfile.TemporaryFile() as errors, \
            subprocess.Popen(command, stdin=subprocess.PIPE, stdout=said, stderr=errors, env=env) as program:
        try:
            for block in blocks:
                with contextlib.suppress(BrokenPipeError):
                    program.stdin.write(block)
            with contextlib.suppress(BrokenPipeError):
                program.stdin.close()
            ended = program.wait()
        finally:
            program.kill()
        said.seek(0)
        return ended, said.read().decode(errors="replace"), last_words(errors)


def tables_in(blocks):
    """The tables that PostgreSQL finds in its copy, by its own table of contents."""
    ended, said, errors = feed([find_pg_tool("pg_restore"), "--list"], blocks, env=surroundings())
    if ended:
        raise Problem("different", part="database.dump", said=errors)
    found = re.findall(r"^\d+; \d+ \d+ TABLE DATA (\S+) (.+) \S+$", said, re.M)
    return {table if space == "public" else f"{space}.{table}" for space, table in found}


class Stream:
    """Blocks that can be read like a file."""

    def __init__(self, blocks):
        self.blocks, self.rest = iter(blocks), b""

    def read(self, length):
        while len(self.rest) < length and (block := next(self.blocks, None)) is not None:
            self.rest += block
        found, self.rest = self.rest[:length], self.rest[length:]
        return found


def files_in(blocks, folder=None):
    """The names of all files in the pack. With a folder, they are put there as well."""
    stream, names = Stream(blocks), set()
    try:
        with tarfile.open(fileobj=stream, mode="r|", bufsize=64 * 1024) as pack:
            for one in pack:
                if folder:
                    pack.extract(one, folder, filter="data")  # nothing gets out of the folder, whatever the pack says
                if one.isfile():
                    names.add(os.path.normpath(one.name))
    except tarfile.TarError as error:
        for _block in stream.blocks:
            pass  # if it was damaged on the way, that is said at the end, and it is the better answer
        raise Problem("different", part="files.tar", said=str(error)) from None
    for _block in stream.blocks:
        pass
    return names
