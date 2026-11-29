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
SUBDOMAIN = "apps-site-6j2.pages.dev"  # Cloudflare adds a suffix when the plain name is taken
PROJECT = {"name": "apps-site", "production_branch": "main", "subdomain": SUBDOMAIN}
RECORD = {"id": "r1", "type": "CNAME", "name": "apps.example.com", "content": SUBDOMAIN, "proxied": True}


def live(overrides=None):
    """A fake account where everything already matches, with overrides."""
    routes = {
        ("GET", PROJ): dict(PROJECT),
        ("GET", DOMAINS): [{"name": "apps.example.com"}],
        ("GET", DNS): [dict(RECORD)],
    }
    routes.update(overrides or {})
    return FakeCloudflare(routes)


class Desired(unittest.TestCase):
    def test_the_real_config_is_valid(self):
        want = infra.desired(infra.load(infra.ROOT / "infra/site.json"))
        self.assertEqual(want["domain"]["name"], "apps.spillson.com")

    def test_the_record_is_a_proxied_cname_whose_target_comes_from_cloudflare(self):
        rec = infra.desired(CONFIG)["dns"]["record"]
        self.assertEqual((rec["type"], rec["name"], rec["proxied"]), ("CNAME", "apps.example.com", True))
        self.assertNotIn("content", rec)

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
        api = live({("GET", PROJ): {**PROJECT, "production_branch": "trunk"},
                      ("GET", DNS): [{**RECORD, "proxied": False}]})
        actions = infra.plan(self.want, api)
        self.assertEqual([(a["kind"], a["op"]) for a in actions], [("project", "update"), ("dns", "update")])
        self.assertEqual(actions[1]["id"], "r1")

    def test_the_cname_points_at_the_subdomain_cloudflare_gave_the_project(self):
        # Regression: the first deploy built apps-site.pages.dev from the project name, but Cloudflare
        # named the project apps-site-6j2.pages.dev; the plain name belongs to someone else's project.
        create = infra.plan(self.want, live({("GET", DNS): []}))
        self.assertEqual(create, [{"kind": "dns", "op": "create", "body": {**infra.desired(CONFIG)["dns"]["record"],
                                                                         "content": SUBDOMAIN}}])
        guessed = infra.plan(self.want, live({("GET", DNS): [{**RECORD, "content": "apps-site.pages.dev"}]}))
        self.assertEqual([(a["op"], a["id"], a["body"]["content"]) for a in guessed], [("update", "r1", SUBDOMAIN)])

    def test_a_subdomain_that_is_not_the_projects_is_refused(self):
        for sub in ("", None, "evil.pages.dev", "apps-site.pages.dev.evil.com", "apps-site-6j2.example.com",
                    "apps-siteX.pages.dev", "apps-site-6j2.pages.dev/x"):
            with self.subTest(sub=sub), self.assertRaises(infra.PlanError):
                infra.plan(self.want, live({("GET", PROJ): {**PROJECT, "subdomain": sub}}))
        self.assertEqual(infra.target("apps-site", {"subdomain": "apps-site.pages.dev"}), "apps-site.pages.dev")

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
            {"kind": "dns", "op": "create", "body": {"name": "apps.example.com", "content": SUBDOMAIN}},
            {"kind": "dns", "op": "update", "id": "r1", "body": {"name": "apps.example.com", "content": SUBDOMAIN}},
        ]
        infra.apply(self.want, actions, api)
        self.assertEqual([(m, p) for m, p, _ in api.writes()], [
            ("POST", f"/accounts/{ACCOUNT}/pages/projects"), ("PATCH", PROJ), ("POST", DOMAINS),
            ("POST", DNS), ("PUT", DNS + "/r1")])

    def test_a_new_project_gives_the_cname_its_target(self):
        api = FakeCloudflare({("GET", DNS): [], ("POST", f"/accounts/{ACCOUNT}/pages/projects"): dict(PROJECT)})
        actions = infra.plan(self.want, api)
        self.assertNotIn("content", actions[-1]["body"])
        done = infra.apply(self.want, actions, api)
        self.assertEqual(api.writes()[-1], ("POST", DNS, done[-1]["body"]))
        self.assertEqual(done[-1]["body"]["content"], SUBDOMAIN)

    def test_a_cname_with_no_target_and_no_new_project_is_refused(self):
        api = FakeCloudflare({("GET", DNS): []})
        actions = infra.plan(self.want, api)
        with self.assertRaises(infra.PlanError):
            infra.apply(self.want, actions, api, only=["dns"])
        self.assertEqual(api.writes(), [])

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
        self.assertIn(f"create dns apps.example.com -> {SUBDOMAIN}", out)
        self.assertEqual(api.writes(), [])

    def test_plan_names_an_unknown_target_for_a_new_project(self):
        code, out, _ = self.run_cli(["plan", "--config", self.config_file()], FakeCloudflare({("GET", DNS): []}))
        self.assertEqual(code, 0)
        self.assertIn("create dns apps.example.com -> the new project subdomain", out)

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
            (FakeCloudflare({("GET", DNS): [], ("POST", f"/accounts/{ACCOUNT}/pages/projects"): {"name": "apps-site"}}),
             {"CLOUDFLARE_API_TOKEN": "t"}, "reports subdomain"),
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
