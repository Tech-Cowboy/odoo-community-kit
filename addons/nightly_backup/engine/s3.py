"""The few calls to a bucket that a backup needs, signed by hand.

Amazon, Cloudflare R2, Backblaze B2 and servers of your own all speak the same language, called S3. Odoo's official image has no library for
it, and nobody should have to build an image of their own for a backup. How a call is signed, step by step:
https://docs.aws.amazon.com/AmazonS3/latest/API/sig-v4-header-based-auth.html"""
import hmac
import io
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

import requests

from .problems import Problem, words

_logger = logging.getLogger(__name__)
WAITS = [1, 2, 5, 10, 20, 30]  # seconds before each new try when nobody answers: a little more than a minute altogether
PART = 32 * 1024 * 1024  # one part is in memory at a time. All but the last have the same size, because Cloudflare wants it that way.
MOST_PARTS = 10_000  # more than that, no bucket takes for one file
LOST = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError, requests.exceptions.ContentDecodingError)


class Signed(requests.auth.AuthBase):
    """Signs what is really sent. The secret key itself never travels."""

    def __init__(self, key, secret, region):
        self.key, self.secret, self.region = key, secret, region

    def __call__(self, request):
        now, address = datetime.now(timezone.utc), urlsplit(request.url)
        day, moment = f"{now:%Y%m%d}", f"{now:%Y%m%dT%H%M%SZ}"
        content = sha256(request.body.getvalue() if request.body else b"").hexdigest()  # the bucket refuses a part that arrives differently
        signed = {"host": address.netloc, "x-amz-content-sha256": content, "x-amz-date": moment}
        names, scope = ";".join(signed), f"{day}/{self.region}/s3/aws4_request"
        call = "\n".join((request.method, address.path, address.query, *(f"{name}:{value}" for name, value in signed.items()), "", names, content))
        text = "\n".join(("AWS4-HMAC-SHA256", moment, scope, sha256(call.encode()).hexdigest()))
        key = f"AWS4{self.secret}".encode()
        for part in scope.split("/"):
            key = hmac.digest(key, part.encode(), "sha256")
        signature = hmac.digest(key, text.encode(), "sha256").hex()
        request.headers.update(signed)
        request.headers["Authorization"] = f"AWS4-HMAC-SHA256 Credential={self.key}/{scope}, SignedHeaders={names}, Signature={signature}"
        return request


class Door(requests.adapters.HTTPAdapter):
    """Whoever is there opens within ten seconds. Only what comes after that may take its time."""

    def send(self, request, timeout=None, **more):
        return super().send(request, timeout=(10, timeout), **more)


def whole(address, bucket):
    """People copy it with and without https://, with a slash at the end, and with the name of the bucket behind it (Cloudflare) or in front (Amazon)."""
    way, _, host = address.strip().rstrip("/").removesuffix(f"/{bucket}").rpartition("://")
    return f"{way or 'https'}://{re.sub(rf'^{re.escape(bucket)}[.](?=s3[.-])', '', host)}"


def region_of(address):
    """Most addresses say it themselves: s3.eu-central-1.amazonaws.com, s3.us-west-004.backblazeb2.com. Cloudflare calls every place "auto"."""
    host = urlsplit(address).hostname or ""
    found = re.search(r"(?:^|\.)s3[.-]([a-z0-9-]+)\.[a-z0-9-]+\.[a-z.]+$", host)
    return "auto" if host.endswith(".r2.cloudflarestorage.com") else found[1] if found else "us-east-1"


def pieces(blocks, size):
    """The same bytes in pieces of exactly this size. Only the last one is shorter."""
    piece = bytearray()
    for block in blocks:
        piece += block
        while len(piece) >= size:
            yield bytes(piece[:size])
            del piece[:size]
    if piece:
        yield bytes(piece)


class Bucket:
    def __init__(self, address, bucket, key, secret, region=""):
        self.bucket = bucket.strip()
        self.address = whole(address, self.bucket)
        self.host = urlsplit(self.address).hostname
        self.session = requests.Session()
        self.session.mount("https://", Door())
        self.session.mount("http://", Door())
        self.session.auth = Signed(key.strip(), secret.strip(), (region or "").strip() or region_of(self.address))

    # ------------------------------------------------------------ one call
    def _ask(self, method, name="", query=(), body=None, headers=None, stream=False, patient=True):
        """Tried again when nobody answers or the other side is busy. What is wrong with the key or the bucket stays wrong, so that is told at once."""
        words = "&".join(f"{quote(str(key), safe='')}={quote(str(value), safe='')}" for key, value in sorted(query))
        url = f"{self.address}/{quote(f'{self.bucket}/{name}' if name else self.bucket)}{'?' if words else ''}{words}"
        for wait in [*WAITS, None] if patient else [None]:
            try:
                # From a BytesIO it is sent in small blocks. The minute then counts for each of them, and not for a whole part on a slow line.
                answer = self.session.request(method, url, data=io.BytesIO(body) if body else None, headers=headers, stream=stream,
                                              timeout=60, allow_redirects=False)
                if answer.status_code < 300:
                    return answer
                problem = self._problem(answer)
                again = problem.what == "later"
            except LOST:
                problem, again = Problem("away", host=self.host), True
            except requests.RequestException as error:  # an address that is none
                raise Problem("address", address=self.address, said=type(error).__name__) from None
            if wait is None or not again:
                raise problem
            self._wait(problem, wait)

    @staticmethod
    def _wait(problem, seconds):
        """Whoever has given the command by hand reads this, see cli/backup.py. Without a word, it would look as if it hangs."""
        _logger.info("%s. Trying again in %s second%s.", words(problem.note())[0], seconds, "" if seconds == 1 else "s")
        time.sleep(seconds)

    def _problem(self, answer):
        """What the bucket says, in our words. The names of these errors are the same nearly everywhere."""
        text = answer.text[:2000] if answer.content else ""
        code, said = (next(iter(re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.S)), "") for tag in ("Code", "Message"))
        if code == "NoSuchKey":
            return Problem("damaged", part=unquote(urlsplit(answer.url).path).rpartition("/")[2])
        for what, pattern in (
            ("full", r"quota|storage.?full|insufficient.?storage|storage.?cap|EntityTooLarge|no space"),
            ("key", r"InvalidAccessKeyId|SignatureDoesNotMatch|InvalidToken|No such key|Invalid signature|UnauthorizedAccess"),
            ("clock", r"RequestTimeTooSkewed|RequestExpired"),
            ("bucket", r"NoSuchBucket|InvalidBucketName"),
            ("region", r"PermanentRedirect|TemporaryRedirect|AuthorizationHeaderMalformed|IllegalLocationConstraint|InvalidRegion"),
            ("rights", r"AccessDenied|AllAccessDisabled|Forbidden"),
        ):
            if re.search(pattern, f"{code} {said}", re.I):
                return Problem(what, bucket=self.bucket, said=(said.partition(". ")[0] or code)[:300])  # their first sentence, the rest is for programmers
        if not code and answer.status_code in (401, 403):  # the answer to a HEAD has no text
            return Problem("rights", bucket=self.bucket, said=f"HTTP {answer.status_code}")
        what = "later" if answer.status_code in (408, 429) or answer.status_code >= 500 else "refused"
        return Problem(what, host=self.host, said=f"HTTP {answer.status_code} {code} {said}".strip()[:300])

    @staticmethod
    def _read(answer):
        """The XML of an answer, without its namespaces, because each kind of server has other ones."""
        return ElementTree.fromstring(re.sub(rb'\sxmlns(:\w+)?="[^"]*"', b"", answer.content, count=3))

    # ------------------------------------------------------------ files
    def put(self, name, blocks, expected=0):
        """A small file in one go, a big one in parts. When something goes wrong, nothing of it stays: half a file in a bucket can't be seen, but it costs."""
        size = max(PART, int(expected * 1.5 / MOST_PARTS))
        parts = pieces(blocks, size)
        first = next(parts, b"")
        if len(first) < size:
            self._ask("PUT", name, body=first)
            return
        upload, tags = self._read(self._ask("POST", name, [("uploads", "")])).findtext("UploadId"), []
        try:
            for part in (whole for start in ([first], parts) for whole in start):
                answer = self._ask("PUT", name, [("partNumber", len(tags) + 1), ("uploadId", upload)], body=part)
                tags.append(answer.headers["ETag"])
            done = "".join(f"<Part><PartNumber>{number}</PartNumber><ETag>{tag}</ETag></Part>" for number, tag in enumerate(tags, 1))
            answer = self._ask("POST", name, [("uploadId", upload)], body=f"<CompleteMultipartUpload>{done}</CompleteMultipartUpload>".encode())
            if b"<Error>" in answer.content:  # this one call can say "200 OK" and still have failed
                raise self._problem(answer)
        except BaseException:
            self._give_up(name, upload)
            raise

    def _give_up(self, name, upload):
        try:
            self._ask("DELETE", name, [("uploadId", upload)], patient=False)
        except Problem:
            pass  # if the bucket can't be reached now, tidy() does it another day

    def get(self, name):
        """The file, block by block. If the line breaks in the middle, it goes on from there."""
        here, tries = 0, 0
        while True:
            answer = self._ask("GET", name, headers={"Range": f"bytes={here}-"} if here else None, stream=True)
            if here and answer.status_code != 206:
                raise Problem("away", host=self.host)
            try:
                for block in answer.iter_content(1024 * 1024):
                    here, tries = here + len(block), 0
                    yield block
                if here >= int(answer.headers.get("Content-Range", "").rpartition("/")[2] or answer.headers.get("Content-Length") or 0):
                    return
            except LOST:
                pass
            if tries == len(WAITS):
                raise Problem("away", host=self.host)
            self._wait(Problem("away", host=self.host), WAITS[tries])
            tries += 1

    def names(self, folder):
        """{name: size} of everything in this folder."""
        found, more = {}, []
        while True:
            page = self._read(self._ask("GET", query=[("list-type", 2), ("prefix", folder), *more]))
            found.update((item.findtext("Key"), int(item.findtext("Size"))) for item in page.iter("Contents"))
            if page.findtext("IsTruncated") != "true":
                return found
            more = [("continuation-token", page.findtext("NextContinuationToken"))]

    def delete(self, name):
        self._ask("DELETE", name)

    def tidy(self, folder):
        """Parts of uploads that broke off, for example because the power was gone. Nobody sees them, and they cost."""
        page = self._read(self._ask("GET", query=[("uploads", ""), ("prefix", folder)]))
        for one in page.iter("Upload"):
            begun = datetime.fromisoformat(one.findtext("Initiated").replace("Z", "+00:00"))
            if one.findtext("Key").startswith(folder) and begun < datetime.now(timezone.utc) - timedelta(days=1):
                self._give_up(one.findtext("Key"), one.findtext("UploadId"))
