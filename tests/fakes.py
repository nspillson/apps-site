"""A fake of the Cloudflare API with the real one's shape: results, and ApiError with a status."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from cloudflare import ApiError  # noqa: E402

ACCOUNT = "a" * 32
ZONE = "b" * 32
CONFIG = {
    "account_id": ACCOUNT, "zone": "example.com", "zone_id": ZONE, "project": "apps-site",
    "production_branch": "main", "hostname": "apps.example.com",
}


class FakeCloudflare:
    """Routes keyed by (method, path). A route may be a value, an ApiError or a callable."""

    def __init__(self, routes=None):
        self.routes = dict(routes or {})
        self.calls = []

    def request(self, method, path, query=None, body=None):
        self.calls.append((method, path, query, body))
        route = self.routes.get((method, path))
        if route is None and method == "GET":
            raise ApiError(404, method, path, [{"code": 8000007, "message": "not found"}])
        if isinstance(route, ApiError):
            raise route
        return route(query, body) if callable(route) else route

    def writes(self):
        return [(m, p, b) for m, p, _, b in self.calls if m != "GET"]
