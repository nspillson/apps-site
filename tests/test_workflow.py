"""The pipeline's wiring, tested (engineering standard DEL-2): nothing deploys on red or before Nate
switches it on, and the token only reaches the jobs that touch Cloudflare."""
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TEXT = (ROOT / ".github/workflows/pipeline.yml").read_text()


def jobs(text):
    """{job name: block} by indentation under `jobs:`; standard library only, like the conformance check."""
    body = text.split("\njobs:\n", 1)[1]
    out, name = {}, None
    for line in body.splitlines():
        m = re.match(r"^  ([a-z-]+):\s*$", line)
        if m:
            name = m.group(1)
            out[name] = ""
        elif name:
            out[name] += line + "\n"
    return out


def steps(block):
    return [s for s in re.split(r"\n      - ", block) if s.strip()][1:]


JOBS = jobs(TEXT)


class Triggers(unittest.TestCase):
    def test_runs_on_every_push_to_main_and_every_pr(self):
        self.assertRegex(TEXT, r"(?m)^  push:\n    branches: \[main\]$")
        self.assertRegex(TEXT, r"(?m)^  pull_request:$")
        self.assertRegex(TEXT, r"(?m)^permissions:\n  contents: read$")

    def test_three_jobs(self):
        self.assertEqual(list(JOBS), ["test", "plan", "deploy"])


class Test(unittest.TestCase):
    def test_runs_the_suite_under_coverage_and_reports_the_floor(self):
        block = JOBS["test"]
        self.assertIn("python3 -m coverage run -m unittest discover -s tests", block)
        self.assertRegex(block, r"(?m)^\s+python3 -m coverage report$")
        self.assertNotIn("secrets.", block)


class Gates(unittest.TestCase):
    def test_plan_needs_test_and_the_switch(self):
        self.assertRegex(JOBS["plan"], r"(?m)^    needs: test$")
        self.assertIn("vars.APPS_SITE_DEPLOY == 'true'", JOBS["plan"])
        self.assertIn("tools/infra.py plan", JOBS["plan"])
        self.assertNotIn("apply", JOBS["plan"])

    def test_deploy_needs_test_and_plan_on_main_with_the_switch(self):
        block = JOBS["deploy"]
        self.assertRegex(block, r"(?m)^    needs: \[test, plan\]$")
        cond = re.search(r"(?m)^    if: (.+)$", block).group(1)
        for part in ("github.event_name != 'pull_request'", "github.ref == 'refs/heads/main'",
                     "vars.APPS_SITE_DEPLOY == 'true'"):
            self.assertIn(part, cond)
        self.assertIn("cancel-in-progress: false", block)


class DeployOrder(unittest.TestCase):
    def test_steps_run_in_the_safe_order(self):
        names = [re.search(r"name: (.+)", s).group(1) for s in steps(JOBS["deploy"]) if "name:" in s]
        self.assertEqual(names, [
            "Read the project and account from infra/site.json",
            "Create the Pages project if it's missing",
            "Deploy public/",
            "Smoke the deployment",
            "Attach the custom domain and its CNAME",
            "Smoke apps.spillson.com",
            "Roll back on red",
        ])

    def test_the_domain_waits_for_a_good_deployment(self):
        block = JOBS["deploy"]
        self.assertLess(block.index("--only project"), block.index("pages deploy public"))
        self.assertLess(block.index("deployment-url"), block.rindex("tools/infra.py apply\n"))

    def test_rollback_runs_only_on_failure(self):
        last = steps(JOBS["deploy"])[-1]
        self.assertIn("if: failure()", last)
        self.assertIn("tools/rollback.py", last)

    def test_project_and_account_come_from_the_config_not_the_workflow(self):
        cfg = json.loads((ROOT / "infra/site.json").read_text())
        self.assertNotIn(cfg["account_id"], TEXT)
        self.assertNotIn("--project-name=apps-site", TEXT)
        self.assertIn("steps.site.outputs.project", TEXT)

    def test_the_deployment_smoke_waits_for_its_certificate(self):
        self.assertIn('tools/smoke.py "${{ steps.pages.outputs.deployment-url }}" --wait', JOBS["deploy"])

    def test_smoke_checks_the_hostname_in_the_config(self):
        cfg = json.loads((ROOT / "infra/site.json").read_text())
        self.assertIn(f"tools/smoke.py https://{cfg['hostname']} --wait", JOBS["deploy"])


if __name__ == "__main__":
    unittest.main()
