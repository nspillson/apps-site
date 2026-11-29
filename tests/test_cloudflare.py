import io
import json
import pathlib
import sys
import unittest
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from cloudflare import ApiError, Cloudflare  # noqa: E402


class Resp:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Client(unittest.TestCase):
    def test_needs_a_token(self):
        with self.assertRaises(ValueError):
            Cloudflare("")

    def test_sends_bearer_json_and_returns_result(self):
        seen = {}

        def opener(req):
            seen.update(url=req.full_url, method=req.get_method(), auth=req.get_header("Authorization"), data=req.data)
            return Resp({"success": True, "result": {"id": 1}})
        result = Cloudflare("tok", opener).request("POST", "/zones/z/dns_records", query={"name": "a b"}, body={"x": 1})
        self.assertEqual(result, {"id": 1})
        self.assertEqual(seen["url"], "https://api.cloudflare.com/client/v4/zones/z/dns_records?name=a+b")
        self.assertEqual((seen["method"], seen["auth"], json.loads(seen["data"])), ("POST", "Bearer tok", {"x": 1}))

    def test_http_errors_carry_the_status(self):
        def opener(req):
            raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO(b'{"errors":[{"code":8000007}]}'))
        with self.assertRaises(ApiError) as ctx:
            Cloudflare("tok", opener).request("GET", "/x")
        self.assertEqual(ctx.exception.status, 404)
        self.assertIn("8000007", str(ctx.exception))

    def test_unparseable_error_bodies_and_unsuccessful_envelopes(self):
        def bad_body(req):
            raise urllib.error.HTTPError(req.full_url, 502, "bad", {}, io.BytesIO(b"<html>"))
        with self.assertRaises(ApiError) as ctx:
            Cloudflare("tok", bad_body).request("GET", "/x")
        self.assertEqual(ctx.exception.status, 502)
        with self.assertRaises(ApiError):
            Cloudflare("tok", lambda req: Resp({"success": False, "errors": ["nope"]})).request("GET", "/x")


if __name__ == "__main__":
    unittest.main()
