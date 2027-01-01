"""What is in a database, and how it comes out: PostgreSQL's own copy of it, and the files that Odoo keeps on the disk.

Nothing in here writes to the disk of the server, so a big backup can't fill it up."""
import contextlib
import os
import re
import secrets
import subprocess
import tempfile

from psycopg2 import sql

import odoo.release
from odoo.modules.db import FunctionStatus, has_unaccent
from odoo.sql_db import db_connect
from odoo.tools import config
from odoo.tools.misc import exec_pg_environ, find_pg_tool

from .problems import Problem

SERVER = "nightly-backup-server"  # a file with the number of this server, see server()
BLOCK = 1024 * 1024
NOT_KEPT = ("./checklist", "./upload", "*.__gc")  # what Odoo is about to delete, and what is only half there


@contextlib.contextmanager
def snapshot(db):
    """One moment of the database: (cursor, its name for pg_dump). The dump, the numbers and the list of files all look at this same moment, so
    later they have to fit exactly, whatever people do in Odoo while the backup runs."""
    with contextlib.closing(db_connect(db).cursor()) as cr:  # Odoo's cursors see one and the same moment from their first question to their last
        cr.execute("SET LOCAL idle_in_transaction_session_timeout = 0")  # it only waits while pg_dump works, and some servers don't like that
        cr.execute("SELECT pg_export_snapshot()")
        yield cr, cr.fetchone()[0]


def tools_version(cr):
    """PostgreSQL's tools on this server refuse databases that are newer than they are. Say that in better words, and before the work."""
    server = cr._cnx.server_version // 10000
    try:
        said = subprocess.run([find_pg_tool("pg_dump"), "--version"], capture_output=True, text=True, check=True).stdout
    except Exception:  # noqa: BLE001 Odoo raises a plain Exception when there is none
        raise Problem("no_tools") from None
    tools = int(re.search(r"\d+", said)[0])
    if tools < server:
        raise Problem("tools", server=server, tools=tools)
    return tools


def server():
    """A number of its own for each server. It lies next to Odoo's files and not in the database, because after an emergency, or when somebody
    practises one, the same database is on another server."""
    path = os.path.join(config["data_dir"], SERVER)
    with contextlib.suppress(FileExistsError), open(path, "x") as file:
        file.write(secrets.token_hex(8))
    with open(path) as file:
        return file.read().strip()


# ------------------------------------------------------------ what is in it
def count_rows(cr):
    """{table: how many records}. Tables that belong to an extension of PostgreSQL come with that extension, and are not in the dump."""
    cr.execute("""SELECT space.nspname, one.relname FROM pg_class one JOIN pg_namespace space ON space.oid = one.relnamespace
                   WHERE one.relkind = 'r' AND one.relpersistence != 't' AND space.nspname !~ '^(pg_|information_schema$)'
                     AND NOT EXISTS (SELECT FROM pg_depend WHERE classid = 'pg_class'::regclass AND objid = one.oid AND deptype = 'e')
                   ORDER BY 1, 2""")
    rows = {}
    for space, table in cr.fetchall():
        cr.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(space, table)))
        rows[table if space == "public" else f"{space}.{table}"] = cr.fetchone()[0]
    return rows


def files_known(cr):
    """The files that the database expects on the disk."""
    cr.execute("SELECT DISTINCT store_fname FROM ir_attachment WHERE store_fname IS NOT NULL")
    return {name for name, in cr.fetchall()}


def files_there(cr, folder=None):
    """Those of them that are really there."""
    folder = folder or config.filestore(cr.dbname)
    return {name for name in files_known(cr) if os.path.isfile(os.path.join(folder, name))}


def look(cr):
    """What a backup of this moment has to have in it. After bringing it back, exactly the same has to be there again."""
    known, folder = files_known(cr), config.filestore(cr.dbname)
    if known and not os.path.isdir(folder):
        raise Problem("files", folder=folder)  # one without the other is no backup
    there = files_there(cr)
    cr.execute("SELECT name, latest_version FROM ir_module_module WHERE state = 'installed'")
    modules = dict(cr.fetchall())
    cr.execute("SELECT pg_database_size(current_database())")  # how much room it needs when it comes back
    return {"room": cr.fetchone()[0], "tables": count_rows(cr), "files": len(there), "missing": len(known) - len(there), "modules": modules, "odoo": odoo.release.version,
            "postgresql": cr._cnx.server_version // 10000, "tools": tools_version(cr), "accents": has_unaccent(cr) == FunctionStatus.INDEXABLE}, there


def weigh(cr):
    """(bytes of the database, bytes of the files) as they are on the disk now. In a backup, the database gets a lot smaller."""
    cr.execute("SELECT pg_database_size(current_database())")
    folder = config.filestore(cr.dbname)
    return cr.fetchone()[0], sum(os.path.getsize(os.path.join(folder, name)) for name in files_there(cr))


# ------------------------------------------------------------ how it comes out
def dump(db, moment):
    command = [find_pg_tool("pg_dump"), "--format=custom", "--no-owner", "--no-acl", "--lock-wait-timeout=300000", f"--snapshot={moment}", db]
    return output_of(command, "dump", fine=(0,), env=surroundings())


def pack(db):
    """All files in one long row. They are not made smaller: photos and PDFs don't get any smaller, it only takes longer."""
    folder = config.filestore(db)
    if not os.path.isdir(folder):  # a database that keeps its files inside itself
        return iter([bytes(10240)])  # the pack of nothing
    command = ["tar", "--create", "--file=-", f"--directory={folder}", *(f"--exclude={name}" for name in NOT_KEPT), "--ignore-failed-read", "."]
    return output_of(command, "tar", fine=(0, 1))  # 1: a file came or went while tar was reading. What has to be there is counted later.


def surroundings():
    """What PostgreSQL's programs need to find the database. And they should speak plain English: in Odoo's official image, eight lines about a missing
    language would stand in front of every error otherwise."""
    return {**exec_pg_environ(), "LC_ALL": "C"}


def output_of(command, what, fine, env=None):
    """What a program writes, block by block. If the program fails, that shows here at the end, before anything counts as a backup."""
    with tempfile.TemporaryFile() as errors, subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, env=env) as program:
        try:
            while block := program.stdout.read(BLOCK):
                yield block
            ended = program.wait()
        finally:
            program.kill()  # when the place has a problem, nobody reads on
        if ended not in fine:
            raise Problem(what, said=last_words(errors))


def last_words(errors):
    errors.seek(0)
    return errors.read()[-600:].decode(errors="replace").strip()
