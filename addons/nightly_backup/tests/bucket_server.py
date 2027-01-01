"""A tiny bucket for the tests, on this computer only. It checks every signature by itself, and it can be told to be difficult."""
import hmac
import re
import threading
from hashlib import md5, sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlsplit
from xml.sax.saxutils import escape


class BucketServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, secret):
        super().__init__(("127.0.0.1", 0), Answer)
        self.secret, self.files, self.uploads, self.calls = secret, {}, {}, []
        self.full_after = None  # bytes that fit in
        self.cut = 0  # so many times, the line breaks in the middle of a file
        self.no_list = self.blind = False  # the key may not list what is there, or the list doesn't show it
        self.address = f"http://127.0.0.1:{self.server_port}"
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def used(self):
        return sum(map(len, self.files.values())) + sum(len(part) for upload in self.uploads.values() for part in upload.values())


class Answer(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def say(self, status, body=b"", **headers):
        self.send_response(status)
        for name, value in {"Content-Length": len(body), **headers}.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(body)

    def refuse(self, status, code):
        self.say(status, f"<Error><Code>{code}</Code><Message>In other words: {code}</Message></Error>".encode())

    def is_signed(self, body):
        """Written down once more, on purpose not shared with the code that is being tested."""
        pattern = r"AWS4-HMAC-SHA256 Credential=(\w+)/(\d{8})/([\w-]+)/s3/aws4_request, SignedHeaders=([\w;-]+), Signature=(\w{64})"
        found = re.fullmatch(pattern, self.headers["Authorization"] or "")
        if not found or self.headers["x-amz-content-sha256"] != sha256(body).hexdigest():
            return False
        _key, day, region, names, signature = found.groups()
        address = urlsplit(self.path)
        lines = "".join(f"{name}:{self.headers[name].strip()}\n" for name in names.split(";"))
        call = f"{self.command}\n{address.path}\n{address.query}\n{lines}\n{names}\n{sha256(body).hexdigest()}"
        text = f"AWS4-HMAC-SHA256\n{self.headers['x-amz-date']}\n{day}/{region}/s3/aws4_request\n{sha256(call.encode()).hexdigest()}"
        key = ("AWS4" + self.server.secret).encode()
        for word in (day, region, "s3", "aws4_request"):
            key = hmac.new(key, word.encode(), sha256).digest()
        return hmac.new(key, text.encode(), sha256).hexdigest() == signature

    def do(self):
        body = self.rfile.read(int(self.headers["Content-Length"] or 0))
        address, server = urlsplit(self.path), self.server
        bucket, _slash, name = unquote(address.path).lstrip("/").partition("/")
        words = dict(parse_qsl(address.query, keep_blank_values=True))
        server.calls.append((self.command, name, words))
        if not self.is_signed(body):
            return self.refuse(403, "SignatureDoesNotMatch")
        if bucket != "nursery":
            return self.refuse(404, "NoSuchBucket")
        if self.command == "PUT" and server.full_after is not None and server.used() + len(body) > server.full_after:
            return self.refuse(507, "XMinioStorageFull")
        return getattr(self, f"{self.command.lower()}_{'upload' if 'uploadId' in words or 'uploads' in words else 'file'}")(name, words, body)

    do_GET = do_PUT = do_POST = do_DELETE = do

    # ------------------------------------------------------------ files
    def put_file(self, name, _words, body):
        self.server.files[name] = body
        self.say(200, ETag=f'"{md5(body).hexdigest()}"')

    def get_file(self, name, words, _body):
        if not name:
            if self.server.no_list:
                return self.refuse(403, "AccessDenied")
            there = [one for one in sorted(self.server.files) if one.startswith(words["prefix"]) and not self.server.blind]
            found = "".join(f"<Contents><Key>{escape(one)}</Key><Size>{len(self.server.files[one])}</Size></Contents>" for one in there)
            kind = 'ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"'
            return self.say(200, f"<{kind}>{found}<IsTruncated>false</IsTruncated></ListBucketResult>".encode())
        if name not in self.server.files:
            return self.refuse(404, "NoSuchKey")
        content = self.server.files[name]
        start = int(re.search(r"\d+", self.headers["Range"] or "0")[0])
        if self.server.cut and len(content) - start > 1000:
            self.server.cut -= 1
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(content) - start))
            self.end_headers()
            self.wfile.write(content[start:start + (len(content) - start) // 2])
            self.close_connection = True
            return None
        more = {"Content_Range": f"bytes {start}-{len(content) - 1}/{len(content)}"} if start else {}
        return self.say(206 if start else 200, content[start:], **more)

    def delete_file(self, name, _words, _body):
        self.server.files.pop(name, None)
        self.say(204)

    # ------------------------------------------------------------ big files in parts
    def get_upload(self, _name, _words, _body):
        self.say(200, b"<ListMultipartUploadsResult></ListMultipartUploadsResult>")

    def post_upload(self, name, words, body):
        if "uploads" in words:
            self.server.uploads[f"up-{len(self.server.calls)}"] = {}
            return self.say(200, f"<R><UploadId>up-{len(self.server.calls)}</UploadId></R>".encode())
        parts = self.server.uploads.pop(words["uploadId"])
        self.server.files[name] = b"".join(parts[int(number)] for number in re.findall(rb"<PartNumber>(\d+)<", body))
        return self.say(200, b"<CompleteMultipartUploadResult></CompleteMultipartUploadResult>")

    def put_upload(self, _name, words, body):
        self.server.uploads[words["uploadId"]][int(words["partNumber"])] = body
        self.say(200, ETag=f'"{md5(body).hexdigest()}"')

    def delete_upload(self, _name, words, _body):
        self.server.uploads.pop(words["uploadId"], None)
        self.say(204)
