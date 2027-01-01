import logging
import os
import subprocess
from hashlib import sha256
from unittest.mock import patch

from odoo.tests import BaseCase, tagged

from ..engine import back, s3, seal
from ..engine.places import place_of
from ..engine.problems import Problem
from .bucket_server import BucketServer

SECRET, PASSPHRASE = "the/secret+half", "Grüne Gießkanne im März"


@tagged("post_install", "-at_install")
class TestBucket(BaseCase):
    def setUp(self):
        super().setUp()
        self.server = BucketServer(SECRET)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.startPatcher(patch.object(s3, "WAITS", [0, 0, 0]))
        self.settings = {"place": "bucket", "address": self.server.address, "bucket": "nursery", "key": "K1", "secret": SECRET, "series": "nursery-1a2b"}

    def place(self, **settings):
        return place_of({**self.settings, **settings})

    def what(self, function, *args):
        with self.assertRaises(Problem) as found:
            function(*args)
        self.assertNotIn(SECRET, str(found.exception))
        return found.exception.what

    def test_there_and_back(self):
        place, content = self.place(), os.urandom(70_000)
        place.try_the_door()
        self.assertFalse(self.server.files, "nothing of the knock is left")
        place.put("2027-01-13_080000Z/a file with spaces, ä & +.txt", [content[:10], content[10:]])
        self.assertEqual(place.names(), {"2027-01-13_080000Z/a file with spaces, ä & +.txt": 70_000})
        self.assertEqual(b"".join(place.get("2027-01-13_080000Z/a file with spaces, ä & +.txt")), content)

    def test_big_files_go_in_parts(self):
        content = os.urandom(1_000_000)
        with patch.object(s3, "PART", 300_000):
            self.place().put("big", (content[start:start + 70_000] for start in range(0, len(content), 70_000)))
        self.assertEqual(self.server.files["nursery-1a2b/big"], content)
        self.assertEqual(sum("partNumber" in words for _method, _name, words in self.server.calls), 4)

    def test_what_is_wrong_is_said(self):
        self.assertEqual(self.what(self.place(secret="wrong").try_the_door), "key")
        self.assertEqual(self.what(self.place(bucket="nursary").try_the_door), "bucket")
        self.assertEqual(self.what(self.place(address="http://127.0.0.1:1").try_the_door), "away")
        self.assertEqual(self.what(self.place(address="https://bucket:port").try_the_door), "address")
        with self.assertRaises(Problem) as missing:
            self.place(secret="")
        self.assertIn("secret", str(missing.exception))

    def test_who_waits_hears_about_it(self):
        """It is tried again for more than a minute, and without a word that looks as if the command hangs."""
        with self.assertLogs(s3.__name__, "INFO") as log:
            self.what(self.place(address="http://127.0.0.1:1").try_the_door)
        self.assertEqual(log.records[0].getMessage(), "127.0.0.1 doesn't answer. Trying again in 0 seconds.")
        self.assertEqual(len(log.records), 3)

    def test_a_part_that_is_gone(self):
        """It didn't come back different, it isn't there. And when the line is gone, that is what has to be said."""
        about = {"name": "2027-01-13_080000Z", "encrypted": seal.HOW, "parts": {"a.enc": {"size": 9, "sha256": ""}}}
        with self.assertRaises(Problem) as found:
            b"".join(back.fetch(self.place(), about, "a", PASSPHRASE))
        self.assertIn("a.enc is gone", str(found.exception))
        away = self.place(address="http://127.0.0.1:1")
        self.assertEqual(self.what(lambda: b"".join(back.fetch(away, about, "a", PASSPHRASE))), "away")

    def test_the_door_test_also_lists(self):
        """A backup that nobody can find is none. The emergency command begins with the list of what is there."""
        self.server.no_list = True
        self.assertEqual(self.what(self.place().try_the_door), "rights")
        self.server.no_list, self.server.blind = False, True
        self.assertEqual(self.what(self.place().try_the_door), "unseen")
        self.assertFalse(self.server.files, "nothing of the knock is left")
        self.assertEqual(self.what(lambda: self.place(bucket="nursery/odoo").try_the_door()), "slash", "it would write there, but never find it again")

    def test_full_in_the_middle(self):
        """Half a file in a bucket can't be seen, but it costs. So nothing of it stays."""
        self.server.full_after = 700_000
        with patch.object(s3, "PART", 300_000):
            self.assertEqual(self.what(self.place().put, "big", [os.urandom(1_000_000)]), "full")
        self.assertEqual((self.server.files, self.server.uploads), ({}, {}))

    def test_the_line_breaks_in_the_middle(self):
        content = os.urandom(3_000_000)
        self.server.files["nursery-1a2b/big"] = content
        self.server.cut = 2
        self.assertEqual(b"".join(self.place().get("big")), content, "it goes on where it was")
        self.server.cut = 99
        self.assertEqual(self.what(lambda: b"".join(self.place().get("big"))), "away", "but not for ever")

    def test_nothing_secret_in_the_log(self):
        with self.assertLogs(level=logging.DEBUG) as log:
            logging.getLogger("odoo.addons.nightly_backup").debug("begin")
            self.place().try_the_door()
            self.what(self.place(bucket="nursary").try_the_door)
        self.assertNotIn(SECRET, "\n".join(log.output))

    def test_only_what_is_ours(self):
        """Somebody keeps other things in the same bucket. Never touch them."""
        others = {"photos/2027-01-13_080000Z/about.json": b"{}", "nursery-1a2b/readme.txt": b"hello", "nursery-1a2bc/2027-01-13_080000Z/about.json": b"{}",
                  "nursery-1a2b/2027-01-13/about.json": b"{}"}
        self.server.files.update(others)
        self.server.files.update({"nursery-1a2b/2027-01-13_080000Z/about.json": b"{}", "nursery-1a2b/2027-01-13_080000Z/database.dump": b"x"})
        self.assertEqual(self.place().whole(), ["2027-01-13_080000Z"])
        self.place().remove("2027-01-13_080000Z")
        self.place().remove("readme.txt")
        self.assertEqual(self.server.files, others)

    def test_regions(self):
        for address, region in {
            "https://0a1b2c.r2.cloudflarestorage.com": "auto", "https://s3.us-west-004.backblazeb2.com": "us-west-004",
            "https://s3.eu-central-1.amazonaws.com": "eu-central-1", "https://s3.amazonaws.com": "us-east-1", "http://bucket:9000": "us-east-1",
        }.items():
            self.assertEqual(s3.region_of(address), region, address)

    def test_the_address_in_every_form(self):
        """Clouds show it with the name of the bucket in front or behind, and people copy what they see."""
        for typed, meant in {
            "0a1b2c.r2.cloudflarestorage.com/plants/": "https://0a1b2c.r2.cloudflarestorage.com",
            "https://plants.s3.us-east-1.amazonaws.com": "https://s3.us-east-1.amazonaws.com",
            " s3.us-west-004.backblazeb2.com ": "https://s3.us-west-004.backblazeb2.com", "http://bucket:9000/": "http://bucket:9000",
            "https://plants.example": "https://plants.example",
        }.items():
            self.assertEqual(s3.whole(typed, "plants"), meant)

    # ------------------------------------------------------------ encryption
    def test_everybody_can_open_it_with_openssl(self):
        for length in (0, 1, 15, 16, 17, 100_000):
            content = os.urandom(length)
            closed = b"".join(seal.close([content[:7], content[7:]], PASSPHRASE))
            command = [*seal.HOW.split(), "-pass", "env:PHRASE"]
            opened = subprocess.run(command, input=closed, capture_output=True, env={**os.environ, "PHRASE": PASSPHRASE}, check=True).stdout
            self.assertEqual(opened, content, f"{length} bytes")
            self.assertEqual(b"".join(seal.open_again([closed[:5], closed[5:]], PASSPHRASE)), content)

    def test_one_changed_byte_shows(self):
        place, content = self.place(), os.urandom(5000)
        closed = b"".join(seal.close([content], PASSPHRASE))
        about = {"name": "2027-01-13_080000Z", "encrypted": seal.HOW, "parts": {"a.enc": {"size": len(closed), "sha256": sha256(closed).hexdigest()}}}
        about["mark"] = seal.mark(about, PASSPHRASE)
        self.server.files["nursery-1a2b/2027-01-13_080000Z/a.enc"] = closed
        self.assertEqual(b"".join(back.fetch(place, about, "a", PASSPHRASE)), content)
        self.assertEqual(back.passphrase_for(about, f"a newer one\n{PASSPHRASE}"), PASSPHRASE)
        self.assertEqual(self.what(back.passphrase_for, about, "wrong"), "passphrase")
        self.assertEqual(self.what(back.passphrase_for, {**about, "parts": {}}, PASSPHRASE), "passphrase", "somebody has changed what is written about it")
        self.server.files["nursery-1a2b/2027-01-13_080000Z/a.enc"] = closed[:300] + bytes([closed[300] ^ 1]) + closed[301:]
        self.assertEqual(self.what(lambda: b"".join(back.fetch(place, about, "a", PASSPHRASE))), "different")
        self.server.files["nursery-1a2b/2027-01-13_080000Z/a.enc"] = closed[:-16]
        self.assertEqual(self.what(lambda: b"".join(back.fetch(place, about, "a", PASSPHRASE))), "different")
