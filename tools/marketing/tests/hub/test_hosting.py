import io
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from common import hosting
from common.http_api import ApiError

ENV = {"MKT_STORAGE_ENDPOINT": "https://acc.r2.cloudflarestorage.com/", "MKT_STORAGE_BUCKET": "bkt", "MKT_STORAGE_REGION": "auto",
       "MKT_STORAGE_ACCESS_KEY": "AKID", "MKT_STORAGE_SECRET_KEY": "SECRETVALUE", "MKT_STORAGE_PUBLIC_BASE": "https://cdn.example.com/"}
AWS = {"access_key": "AKIAIOSFODNN7EXAMPLE", "secret_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "region": "us-east-1"}
EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


class Reply(io.BytesIO):
    def __init__(self, url="", ctype="image/jpeg", body=b""):
        super().__init__(body)
        self.url, self.headers = url, {"Content-Type": ctype}

    def geturl(self):
        return self.url


class SigV4(unittest.TestCase):
    """https://docs.aws.amazon.com/AmazonS3/latest/developerguide/sig-v4-header-based-auth.html 의 예제 값"""

    def test_get_object(self):
        auth = hosting.sigv4("GET", "https://examplebucket.s3.amazonaws.com/test.txt", {
            "Range": "bytes=0-9", "x-amz-content-sha256": EMPTY, "x-amz-date": "20130524T000000Z"}, EMPTY, **AWS)
        self.assertEqual(auth, "AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request,"
                         "SignedHeaders=host;range;x-amz-content-sha256;x-amz-date,"
                         "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")

    def test_put_object(self):
        digest = "44ce7dd67c959e0d3524ffac1771dfbba87d2b6b4b4e99e42034a8b803f8b072"
        auth = hosting.sigv4("PUT", "https://examplebucket.s3.amazonaws.com/test%24file.text", {
            "Date": "Fri, 24 May 2013 00:00:00 GMT", "x-amz-date": "20130524T000000Z",
            "x-amz-storage-class": "REDUCED_REDUNDANCY", "x-amz-content-sha256": digest}, digest, **AWS)
        self.assertTrue(auth.endswith("Signature=98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd"), auth)

    def test_query_order(self):
        """awslabs/aws-c-auth 테스트 모음 get-vanilla-query-order-key-case"""
        auth = hosting.sigv4("GET", "https://example.amazonaws.com/?Param2=value2&Param1=value1", {"X-Amz-Date": "20150830T123600Z"},
                             EMPTY, access_key="AKIDEXAMPLE", secret_key="wJalrXUtnFEMI/K7MDENG+bPxRfiCYEXAMPLEKEY",
                             region="us-east-1", service="service")
        self.assertTrue(auth.endswith("Signature=b97d918cfa904a5beff61c982a1b6f458b799221646efd99d3219ec94cdf2500"), auth)


class S3(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "비밀 이름.jpg"
        self.file.write_bytes(b"jpegdata")
        self.reqs, self.fail = [], {}
        for target, kw in (("urllib.request.urlopen", {"side_effect": self.urlopen}), ("time.sleep", {})):
            p = mock.patch(target, **kw)
            p.start(); self.addCleanup(p.stop)

    def urlopen(self, req, timeout=None):
        self.reqs.append(req)
        if req.get_method() in self.fail:
            code, body = self.fail[req.get_method()]
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(body))
        return Reply(req.full_url)

    def methods(self):
        return [r.get_method() for r in self.reqs]

    def test_upload_verify_delete(self):
        url = hosting.to_public_url(str(self.file), "s3", ENV)
        self.assertRegex(url, r"^https://cdn\.example\.com/mkt-tmp/[A-Za-z0-9_-]{43}\.jpg$")
        put = self.reqs[0]
        self.assertEqual(put.full_url, url.replace("https://cdn.example.com/", "https://acc.r2.cloudflarestorage.com/bkt/"))
        self.assertEqual(put.data, b"jpegdata")
        head = {k.lower(): v for k, v in put.header_items()}
        self.assertEqual(head["content-type"], "image/jpeg")
        self.assertIn("/auto/s3/aws4_request,SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date,", head["authorization"])
        self.assertNotIn("SECRETVALUE", str(head))
        self.assertNotEqual(url, hosting.to_public_url(str(self.file), "s3", ENV))
        self.assertTrue(hosting.delete_public_url(url, ENV))
        self.assertEqual((self.reqs[-1].get_method(), self.reqs[-1].full_url), ("DELETE", put.full_url))

    def test_delete_ignores_foreign(self):
        for url in ("https://uguu.se/a.jpg", "https://cdn.example.com/other.jpg", "https://cdn.example.com/mkt-tmp/../x.jpg"):
            self.assertFalse(hosting.delete_public_url(url, ENV))
        self.assertFalse(hosting.delete_public_url("https://cdn.example.com/mkt-tmp/a", {}))
        self.assertEqual(self.reqs, [])

    def test_error_hides_credentials(self):
        self.fail["PUT"] = (403, b"<Error><Code>SignatureDoesNotMatch</Code><Message>no</Message><AWSAccessKeyId>AKID</AWSAccessKeyId></Error>")
        with self.assertRaises(ApiError) as c:
            hosting.to_public_url(str(self.file), "s3", ENV)
        self.assertIn("SignatureDoesNotMatch", str(c.exception))
        self.assertNotIn("AKID", str(c.exception))
        self.assertEqual(self.methods(), ["PUT"])

    def test_retries_5xx(self):
        self.fail["PUT"] = (503, b"")
        with self.assertRaises(ApiError):
            hosting.to_public_url(str(self.file), "s3", ENV)
        self.assertEqual(self.methods(), ["PUT"] * 3)

    def test_unreadable_public_url_is_removed(self):
        self.fail["GET"] = (404, b"")
        with self.assertRaisesRegex(RuntimeError, "MKT_STORAGE_PUBLIC_BASE"):
            hosting.to_public_url(str(self.file), "s3", ENV)
        self.assertEqual(self.methods(), ["PUT", "GET", "DELETE"])

    def test_missing_or_insecure_settings(self):
        with self.assertRaisesRegex(RuntimeError, "MKT_STORAGE_BUCKET"):
            hosting.to_public_url(str(self.file), "s3", {**ENV, "MKT_STORAGE_BUCKET": ""})
        with self.assertRaisesRegex(RuntimeError, "https"):
            hosting.to_public_url(str(self.file), "s3", {**ENV, "MKT_STORAGE_ENDPOINT": "http://x"})

    def test_env_defaults_to_process(self):
        with mock.patch.object(hosting, "ENV_FILE", Path("/nonexistent/.env")), mock.patch.dict(os.environ, ENV):
            self.assertTrue(hosting.to_public_url(str(self.file), "s3").startswith("https://cdn.example.com/mkt-tmp/"))

    def test_old_behavior(self):
        with mock.patch.dict(hosting.UPLOADERS, {"uguu": lambda path, env=None: "https://n.uguu.se/a.jpg"}):
            self.assertEqual(hosting.to_public_url(str(self.file), "uguu"), "https://n.uguu.se/a.jpg")
        self.assertEqual(hosting.to_public_url("https://a.com/x.jpg", "none"), "https://a.com/x.jpg")
        with self.assertRaisesRegex(RuntimeError, "none"):
            hosting.to_public_url(str(self.file), "none")
        with self.assertRaises(FileNotFoundError):
            hosting.to_public_url("/no/file.jpg", "uguu")

    def test_common_does_not_import_hub(self):
        self.assertNotRegex(Path(hosting.__file__).read_text(encoding="utf-8"), r"(?m)^\s*(from|import) hub")

    def test_signed_time(self):
        req = hosting.storage_request(ENV, "DELETE", "k", b"", "", datetime(2027, 1, 1, 2, 3, 4, tzinfo=timezone.utc))
        self.assertEqual(dict(req.header_items())["X-amz-date"], "20270101T020304Z")
        self.assertIsNone(req.data)


if __name__ == "__main__":
    unittest.main()
