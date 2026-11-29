import io
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fakes import ACCOUNT, CONFIG, ZONE, FakeCloudflare  # noqa: E402

import infra  # noqa: E402
from cloudflare import ApiError  # noqa: E402

PROJ = f"/accounts/{ACCOUNT}/pages/projects/apps-site"
DOMAINS = PROJ + "/domains"
DNS = f"/zones/{ZONE}/dns_records"
RECORD = {"id": "r1", "type": "CNAME", "name": "apps.example.com", "content": "apps-site.pages.dev", "proxied": True}


def live(overrides=None):
    """A fake account where everything already matches, with overrides."""
    routes = {
        ("GET", PROJ): {"name": "apps-site", "production_branch": "main"},
        ("GET", DOMAINS): [{"name": "apps.example.com"}],
        ("GET", DNS): [dict(RECORD)],
    }
    routes.update(overrides or {})
    return FakeCloudflare(routes)


class Desired(unittest.TestCase):
    def test_the_real_config_is_valid(self):
        want = infra.desired(infra.load(infra.ROOT / "infra/site.json"))
        self.assertEqual(want["domain"]["name"], "apps.spillson.com")
        self.assertEqual(want["dns"]["record"]["content"], "apps-site.pages.dev")

    def test_the_record_is_always_proxied_cname_to_the_project(self):
        rec = infra.desired(CONFIG)["dns"]["record"]
        self.assertEqual((rec["type"], rec["name"], rec["content"], rec["proxied"]),
                         ("CNAME", "apps.example.com", "apps-site.pages.dev", True))

    def test_bad_inputs_are_refused(self):
        for key, value in [("account_id", "nope"), ("zone_id", ""), ("project", "Apps Site"),
                           ("production_branch", " "), ("hostname", "apps.other.com"),
                           ("hostname", "a.b.example.com"), ("hostname", "example.com")]:
            with self.subTest(key=key, value=value), self.assertRaises(infra.ConfigError):
                infra.desired({**CONFIG, key: value})


class Plan(unittest.TestCase):
    want = infra.desired(CONFIG)

    def test_a_matching_account_needs_nothing(self):
        self.assertEqual(infra.plan(self.want, live()), [])

    def test_an_empty_account_gets_all_three_in_order(self):
        api = FakeCloudflare({("GET", DNS): []})
        kinds = [(a["kind"], a["op"]) for a in infra.plan(self.want, api)]
        self.assertEqual(kinds, [("project", "create"), ("domain", "create"), ("dns", "create")])
        self.assertNotIn(("GET", DOMAINS), [(m, p) for m, p, _, _ in api.calls])

    def test_plan_only_reads(self):
        api = live({("GET", DNS): []})
        infra.plan(self.want, api)
        self.assertEqual(api.writes(), [])

    def test_a_changed_branch_or_record_is_updated(self):
        api = live({("GET", PROJ): {"production_branch": "trunk"},
                      ("GET", DNS): [{**RECORD, "proxied": False}]})
        actions = infra.plan(self.want, api)
        self.assertEqual([(a["kind"], a["op"]) for a in actions], [("project", "update"), ("dns", "update")])
        self.assertEqual(actions[1]["id"], "r1")

    def test_another_record_type_at_the_hostname_is_never_replaced(self):
        for records in ([{"type": "A", "content": "192.0.2.1"}], [RECORD, {**RECORD, "id": "r2"}]):
            with self.subTest(records=records), self.assertRaises(infra.PlanError):
                infra.plan(self.want, live({("GET", DNS): records}))

    def test_other_api_errors_are_not_mistaken_for_missing(self):
        api = live({("GET", PROJ): ApiError(403, "GET", PROJ, [])})
        with self.assertRaises(ApiError):
            infra.plan(self.want, api)


class Apply(unittest.TestCase):
    want = infra.desired(CONFIG)

    def test_each_action_hits_its_endpoint(self):
        api = FakeCloudflare()
        actions = [
            {"kind": "project", "op": "create", "body": {"name": "apps-site"}},
            {"kind": "project", "op": "update", "body": {"production_branch": "main"}},
            {"kind": "domain", "op": "create", "body": {"name": "apps.example.com"}},
            {"kind": "dns", "op": "create", "body": {"name": "apps.example.com"}},
            {"kind": "dns", "op": "update", "id": "r1", "body": {"name": "apps.example.com"}},
        ]
        infra.apply(self.want, actions, api)
        self.assertEqual([(m, p) for m, p, _ in api.writes()], [
            ("POST", f"/accounts/{ACCOUNT}/pages/projects"), ("PATCH", PROJ), ("POST", DOMAINS),
            ("POST", DNS), ("PUT", DNS + "/r1")])

    def test_only_limits_what_is_applied(self):
        api = FakeCloudflare()
        actions = [{"kind": "project", "op": "create", "body": {}}, {"kind": "dns", "op": "create", "body": {}}]
        self.assertEqual([a["kind"] for a in infra.apply(self.want, actions, api, only=["project"])], ["project"])
        self.assertEqual(len(api.writes()), 1)

    def test_apply_never_deletes(self):
        source = (infra.ROOT / "tools/infra.py").read_text()
        self.assertNotIn('"DELETE"', source)


class Cli(unittest.TestCase):
    def run_cli(self, argv, api=None, env=None):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            code = infra.main(argv, env=env if env is not None else {"CLOUDFLARE_API_TOKEN": "t"},
                              api_factory=lambda token: api, out=out)
        finally:
            sys.stderr = old
        return code, out.getvalue(), err.getvalue()

    def config_file(self, cfg=CONFIG):
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(cfg, f)
        f.close()
        self.addCleanup(pathlib.Path(f.name).unlink)
        return f.name

    def test_desired_and_outputs_need_no_network(self):
        code, out, _ = self.run_cli(["desired", "--config", self.config_file()])
        self.assertEqual((code, json.loads(out)["project"]["name"]), (0, "apps-site"))
        code, out, _ = self.run_cli(["outputs", "--config", self.config_file()])
        self.assertEqual(out.split(), ["project=apps-site", f"account_id={ACCOUNT}"])

    def test_a_bad_config_exits_2(self):
        code, _, err = self.run_cli(["plan", "--config", self.config_file({**CONFIG, "project": ""})])
        self.assertEqual(code, 2)
        self.assertIn("project", err)

    def test_plan_prints_and_writes_nothing(self):
        api = live({("GET", DNS): []})
        code, out, _ = self.run_cli(["plan", "--config", self.config_file()], api)
        self.assertEqual(code, 0)
        self.assertIn("create dns apps.example.com", out)
        self.assertEqual(api.writes(), [])

    def test_no_changes(self):
        code, out, _ = self.run_cli(["apply", "--config", self.config_file()], live())
        self.assertEqual((code, out.strip()), (0, "infra: no changes"))

    def test_apply_with_only(self):
        api = live({("GET", DNS): [], ("GET", DOMAINS): []})
        code, out, _ = self.run_cli(["apply", "--only", "domain", "--config", self.config_file()], api)
        self.assertEqual(code, 0)
        self.assertEqual([p for _, p, _ in api.writes()], [DOMAINS])
        self.assertNotIn("dns", out)

    def test_failures_exit_1(self):
        cases = [
            (live({("GET", DNS): [{"type": "A"}]}), {"CLOUDFLARE_API_TOKEN": "t"}, "replacing"),
            (live({("GET", DNS): [], ("POST", DNS): ApiError(403, "POST", DNS, [])}),
             {"CLOUDFLARE_API_TOKEN": "t"}, "HTTP 403"),
        ]
        for api, env, needle in cases:
            with self.subTest(needle=needle):
                code, _, err = self.run_cli(["apply", "--config", self.config_file()], api, env)
                self.assertEqual(code, 1)
                self.assertIn(needle, err)

    def test_missing_token_exits_1(self):
        out, err = io.StringIO(), io.StringIO()
        old, sys.stderr = sys.stderr, err
        try:
            code = infra.main(["plan", "--config", self.config_file()], env={}, out=out)
        finally:
            sys.stderr = old
        self.assertEqual(code, 1)
        self.assertIn("CLOUDFLARE_API_TOKEN", err.getvalue())


if __name__ == "__main__":
    unittest.main()
