"""Encrypts what leaves the server, in exactly the way of the everyday tool openssl. So every computer that has openssl can open it again,
without Odoo and without this package:

    openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in database.dump.enc -out database.dump

openssl then asks for the passphrase."""
import hashlib
import hmac
import json
import secrets

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .problems import Problem

ROUNDS = 600_000  # how much work each guess of the passphrase is
HOW = f"openssl enc -d -aes-256-cbc -pbkdf2 -iter {ROUNDS}"
START = b"Salted__"  # how openssl begins such a file


def _cipher(passphrase, salt):
    both = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, ROUNDS, 48)
    return Cipher(algorithms.AES(both[:32]), modes.CBC(both[32:]))


def close(blocks, passphrase):
    """Encrypts block by block. Without a passphrase, everything stays as it is."""
    if not passphrase:
        yield from blocks
        return
    salt = secrets.token_bytes(8)
    lock, fill = _cipher(passphrase, salt).encryptor(), padding.PKCS7(128).padder()
    yield START + salt
    for block in blocks:
        yield lock.update(fill.update(block))
    yield lock.update(fill.finalize()) + lock.finalize()


def open_again(blocks, passphrase):
    """The other way round. Every byte is read to the end, also when it was wrong, so that whoever calls can compare all of it first."""
    if not passphrase:
        yield from blocks
        return
    blocks, start = iter(blocks), b""
    while len(start) < 16 and (block := next(blocks, None)) is not None:
        start += block
    if start[:8] != START:
        raise Problem("passphrase")
    lock, fill = _cipher(passphrase, start[8:16]).decryptor(), padding.PKCS7(128).unpadder()
    try:
        yield fill.update(lock.update(start[16:]))
        for block in blocks:
            yield fill.update(lock.update(block))
        yield fill.update(lock.finalize()) + fill.finalize()
    except ValueError:  # the end doesn't fit
        raise Problem("passphrase") from None


def mark(about, passphrase):
    """A mark that only somebody with the passphrase can make, over everything that is written about a backup. If it doesn't fit, the passphrase
    is another one, or somebody has exchanged a file in the bucket. Both show before anything of it touches your database server."""
    text = json.dumps({name: value for name, value in about.items() if name != "mark"}, sort_keys=True)
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode(), f"mark {about['name']}".encode(), ROUNDS)
    return hmac.digest(key, text.encode(), "sha256").hex()
