import io
import pathlib
import sys
import unittest
import urllib.error

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
import smoke  # noqa: E402

PUBLIC = pathlib.Path(__file__).resolve().parents[1] / "public"
GOOD_HEADERS = {"content-security-policy": "default-src 'none'; style-src 'self'", "x-content-type-options": "nosniff"}


def site(overrides=None):
    """A fake fetch that serves public/ the way Pages does: clean URLs, 404.html for the rest."""
    overrides = overrides or {}

    def get(url):
        path = url.split("://", 1)[1].split("/", 1)[1] if "/" in url.split("://", 1)[1] else ""
        path = "/" + path
        if path in overrides:
            return overrides[path]
        candidates = {"/": "index.html"}.get(path) or (path.lstrip("/") if "." in path else path.lstrip("/") + ".html")
        f = PUBLIC / candidates
        if f.is_file():
            return 200, dict(GOOD_HEADERS), f.read_text()
        return 404, dict(GOOD_HEADERS), (PUBLIC / "404.html").read_text()
    return get


class Run(unittest.TestCase):
    def test_the_real_pages_pass(self):
        self.assertEqual(smoke.run("https://apps.example.com/", site()), [])

    def test_a_redirect_fails(self):
        failures = smoke.run("https://x", site({"/coach/privacy": (308, {}, "")}))
        self.assertEqual(failures, ["/coach/privacy: HTTP 308, want 200"])

    def test_missing_text_and_headers_fail(self):
        failures = smoke.run("https://x", site({"/coach": (200, {}, "<h1>Coach</h1>")}))
        self.assertIn("/coach: missing 'href=\"/coach/privacy\"'", failures)
        self.assertTrue(any("content-security-policy" in f for f in failures))

    def test_an_obfuscated_contact_address_fails(self):
        page = (PUBLIC / "coach.html").read_text().replace(
            smoke.CONTACT, 'href="/cdn-cgi/l/email-protection#6b05"')
        failures = smoke.run("https://x", site({"/coach": (200, GOOD_HEADERS, page)}))
        self.assertEqual(failures, [f"/coach: missing {smoke.CONTACT!r}"])

    def test_a_soft_404_fails(self):
        failures = smoke.run("https://x", site({"/no-such-page": (200, GOOD_HEADERS, "<h1>Apps</h1>")}))
        self.assertEqual(failures, ["/no-such-page: HTTP 200, want 404"])


class Main(unittest.TestCase):
    def test_passes_first_time(self):
        out = io.StringIO()
        self.assertEqual(smoke.main(["https://x"], get=site(), out=out), 0)
        self.assertIn("ok", out.getvalue())

    def test_waits_until_the_domain_comes_up(self):
        calls, now, slept = {"n": 0}, [0], []
        good = site()

        def get(url):
            calls["n"] += 1
            return (0, {}, "connection refused") if calls["n"] <= len(smoke.CHECKS) else good(url)

        def sleep(s):
            slept.append(s)
            now[0] += s
        code = smoke.main(["https://x", "--wait", "60"], get=get, sleep=sleep, clock=lambda: now[0], out=io.StringIO())
        self.assertEqual((code, slept), (0, [15]))

    def test_gives_up_after_the_wait(self):
        now, out = [0], io.StringIO()

        def sleep(s):
            now[0] += s
        code = smoke.main(["https://x", "--wait", "30"], get=lambda url: (0, {}, "down"),
                          sleep=sleep, clock=lambda: now[0], out=out)
        self.assertEqual(code, 1)
        self.assertIn("/coach/privacy: no response (down), want HTTP 200", out.getvalue())

    def test_no_response_says_why(self):
        tls = "<urlopen error [SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] sslv3 alert handshake failure>"
        failures = smoke.run("https://x", site({"/": (0, {}, tls), "/coach": (0, {}, "")}))
        self.assertIn(f"/: no response ({tls}), want HTTP 200", failures)
        self.assertIn("/coach: no response (no reason given), want HTTP 200", failures)


class Fetch(unittest.TestCase):
    class Resp:
        status = 200
        headers = {"Content-Security-Policy": "x"}

        def read(self):
            return b"body"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(self, result):
        class Opener:
            def open(self, req, timeout):
                if isinstance(result, Exception):
                    raise result
                return result
        return Opener()

    def test_success_lowercases_headers(self):
        self.assertEqual(smoke.fetch("https://x/", self.opener(self.Resp())), (200, {"content-security-policy": "x"}, "body"))

    def test_http_errors_and_network_errors(self):
        err = urllib.error.HTTPError("https://x/", 404, "nf", {"X-A": "1"}, io.BytesIO(b"gone"))
        self.assertEqual(smoke.fetch("https://x/", self.opener(err)), (404, {"x-a": "1"}, "gone"))
        status, headers, body = smoke.fetch("https://x/", self.opener(urllib.error.URLError("refused")))
        self.assertEqual((status, headers), (0, {}))

    def test_the_default_opener_does_not_follow_redirects(self):
        handler = smoke._NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 301, "moved", {}, "https://elsewhere/"))


if __name__ == "__main__":
    unittest.main()
