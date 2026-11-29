#!/usr/bin/env python3
"""Roll production back to the deployment before the newest one (engineering standard DEL-3).

    rollback.py [--config infra/site.json]

The deploy job runs this when a smoke check fails after a deploy. The newest production deployment
is the one that just failed; this rolls back to the newest successful one before it. With nothing
to go back to (the first deploy), it says so and exits 1, and the job stays red.
"""
import argparse
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cloudflare import ApiError, Cloudflare  # noqa: E402
from infra import ConfigError, desired, load  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]


def target(deployments):
    """The deployment to go back to: the newest successful one after the newest of all."""
    for d in deployments[1:]:
        if (d.get("latest_stage") or {}).get("status") == "success":
            return d
    return None


def main(argv=None, env=None, api_factory=Cloudflare, out=sys.stdout):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", default=str(ROOT / "infra/site.json"))
    args = ap.parse_args(argv)
    try:
        want = desired(load(args.config))
        api = api_factory(env.get("CLOUDFLARE_API_TOKEN", ""))
        base = f"/accounts/{want['account_id']}/pages/projects/{want['project']['name']}/deployments"
        good = target(api.request("GET", base, query={"env": "production"}) or [])
        if good is None:
            print("rollback: no earlier successful deployment to go back to", file=out)
            return 1
        api.request("POST", f"{base}/{good['id']}/rollback")
    except (ConfigError, ValueError, ApiError) as e:
        print(f"rollback: {e}", file=sys.stderr)
        return 1
    print(f"rollback: production is back on {good['id']}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
