"""The one seam to the Cloudflare API. Everything else takes an object with this `request` method,
so tests hand in a fake (tests/fakes.py) and never touch the network."""
import json
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.cloudflare.com/client/v4"


class ApiError(Exception):
    def __init__(self, status, method, path, errors):
        self.status = status
        super().__init__(f"{method} {path}: HTTP {status} {errors}")


class Cloudflare:
    def __init__(self, token, opener=urllib.request.urlopen):
        if not token:
            raise ValueError("CLOUDFLARE_API_TOKEN is not set")
        self._token = token
        self._open = opener

    def request(self, method, path, query=None, body=None):
        url = BASE + path + ("?" + urllib.parse.urlencode(query) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "User-Agent": "apps-site-tools",
        })
        try:
            with self._open(req) as resp:
                payload = json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                errors = json.loads(e.read() or b"{}").get("errors", [])
            except ValueError:
                errors = []
            raise ApiError(e.code, method, path, errors) from None
        if not payload.get("success", True):
            raise ApiError(200, method, path, payload.get("errors", []))
        return payload.get("result")
