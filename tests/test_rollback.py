import io
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fakes import ACCOUNT, CONFIG, FakeCloudflare  # noqa: E402

import json  # noqa: E402
import tempfile  # noqa: E402

import rollback  # noqa: E402
from cloudflare import ApiError  # noqa: E402

BASE = f"/accounts/{ACCOUNT}/pages/projects/apps-site/deployments"


def dep(id_, status):
    return {"id": id_, "latest_stage": {"status": status}}


class Target(unittest.TestCase):
    def test_skips_the_newest_and_failed_ones(self):
        self.assertEqual(rollback.target([dep("new", "success"), dep("bad", "failure"), dep("old", "success")])["id"], "old")

    def test_nothing_to_go_back_to(self):
        self.assertIsNone(rollback.target([dep("only", "success")]))
        self.assertIsNone(rollback.target([]))


class Main(unittest.TestCase):
    def setUp(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(CONFIG, f)
        f.close()
        self.addCleanup(pathlib.Path(f.name).unlink)
        self.config = f.name

    def run_main(self, api, env=None):
        out, err = io.StringIO(), io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            code = rollback.main(["--config", self.config], env=env or {"CLOUDFLARE_API_TOKEN": "t"},
                                 api_factory=lambda t: api, out=out)
        finally:
            sys.stderr = old
        return code, out.getvalue() + err.getvalue()

    def test_rolls_back_to_the_previous_success(self):
        api = FakeCloudflare({("GET", BASE): [dep("new", "success"), dep("prev", "success")], ("POST", BASE + "/prev/rollback"): {}})
        code, out = self.run_main(api)
        self.assertEqual(code, 0)
        self.assertEqual(api.writes(), [("POST", BASE + "/prev/rollback", None)])
        self.assertEqual(api.calls[0][2], {"env": "production"})
        self.assertIn("prev", out)

    def test_first_deploy_stays_red(self):
        api = FakeCloudflare({("GET", BASE): [dep("only", "success")]})
        code, out = self.run_main(api)
        self.assertEqual((code, api.writes()), (1, []))
        self.assertIn("no earlier", out)

    def test_api_errors_exit_1(self):
        api = FakeCloudflare({("GET", BASE): ApiError(403, "GET", BASE, [])})
        self.assertEqual(self.run_main(api)[0], 1)


if __name__ == "__main__":
    unittest.main()
