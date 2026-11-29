#!/usr/bin/env python3
"""Smoke-test the live site the way a reader would see it (engineering standard DEL-3).

    smoke.py BASE_URL [--wait SECONDS]

Fetches each page without following redirects and checks its status, its heading and the security
headers. With --wait it retries every 15 seconds until everything passes or the time runs out, for
a new deployment or custom domain whose certificate is still being issued. A page that doesn't
answer at all is reported with the reason (TLS, DNS, timeout). Exit 0 when every check passes.
"""
import argparse
import sys
import time
import urllib.error
import urllib.request

# The contact link as served. Cloudflare's email obfuscation would replace it with a placeholder
# that needs a script the CSP blocks, so a page without it fails.
CONTACT = 'href="mailto:nate@spillson.com"'
CHECKS = [
    ("/", 200, ["<h1>Apps</h1>"]),
    ("/coach", 200, ["<h1>Coach</h1>", 'href="/coach/privacy"', CONTACT]),
    ("/coach/privacy", 200, ["<h1>Coach privacy policy</h1>", "Limited Use requirements", CONTACT]),
    ("/style.css", 200, ["--accent"]),
    ("/no-such-page", 404, ["Page not found"]),
]
HEADERS = {"content-security-policy": "default-src 'none'", "x-content-type-options": "nosniff"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, opener=None):
    """(status, lowercased headers, body). A redirect comes back as its own 3xx status."""
    opener = opener or urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "apps-site-smoke"})
    try:
        with opener.open(req, timeout=20) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as e:
        return 0, {}, str(e)


def run(base, get=fetch):
    """Every failed check as one line. Empty means the site is good."""
    base = base.rstrip("/")
    failures = []
    for path, status, needles in CHECKS:
        got, headers, body = get(base + path)
        if got == 0:
            failures.append(f"{path}: no response ({body.strip()[:200] or 'no reason given'}), want HTTP {status}")
            continue
        if got != status:
            failures.append(f"{path}: HTTP {got}, want {status}")
            continue
        failures += [f"{path}: missing {n!r}" for n in needles if n not in body]
        if status == 200 and path != "/style.css":
            failures += [f"{path}: header {h} lacks {v!r}" for h, v in HEADERS.items() if v not in headers.get(h, "")]
    return failures


def main(argv=None, get=fetch, sleep=time.sleep, clock=time.monotonic, out=sys.stdout):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("base")
    ap.add_argument("--wait", type=int, default=0)
    args = ap.parse_args(argv)
    deadline = clock() + args.wait
    while True:
        failures = run(args.base, get)
        if not failures:
            print(f"smoke: {args.base} ok ({len(CHECKS)} pages)", file=out)
            return 0
        if clock() >= deadline:
            for f in failures:
                print(f"smoke: {f}", file=out)
            return 1
        sleep(15)


if __name__ == "__main__":
    sys.exit(main())
