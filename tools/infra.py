#!/usr/bin/env python3
"""Decide in code, apply with a tool (engineering standard DEL-5).

    infra.py desired              the configuration infra/site.json asks for, as JSON (no network)
    infra.py outputs              project= and account_id= lines for the workflow (no network)
    infra.py plan                 what would change in the account (reads only)
    infra.py apply [--only KIND]  make the account match; KIND is project, domain or dns

Three things and nothing else: the Pages project, its custom domain and the proxied CNAME that
points the hostname at the project. The CNAME target is the pages.dev name Cloudflare gave the
project, read back from the API, because Cloudflare adds a suffix when the plain name is taken
(apps-site became apps-site-6j2.pages.dev). It never deletes, and it refuses to replace a DNS
record of another type at the hostname. The token comes from CLOUDFLARE_API_TOKEN.
"""
import argparse
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from cloudflare import ApiError, Cloudflare  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
KINDS = ("project", "domain", "dns")
HEX32 = re.compile(r"^[0-9a-f]{32}$")
PROJECT = re.compile(r"^[a-z0-9][a-z0-9-]{0,56}$")


class ConfigError(Exception):
    pass


class PlanError(Exception):
    pass


def desired(cfg):
    """The resources infra/site.json asks for. Every rule about them lives here."""
    for key in ("account_id", "zone_id"):
        if not HEX32.match(str(cfg.get(key, ""))):
            raise ConfigError(f"{key} must be a 32 character Cloudflare id")
    if not PROJECT.match(str(cfg.get("project", ""))):
        raise ConfigError("project must be lowercase letters, digits and hyphens")
    if not str(cfg.get("production_branch", "")).strip():
        raise ConfigError("production_branch is required")
    zone, host = str(cfg.get("zone", "")), str(cfg.get("hostname", ""))
    if not zone or not host.endswith("." + zone) or host.count(".") != zone.count(".") + 1:
        raise ConfigError("hostname must be one label under zone")
    return {
        "account_id": cfg["account_id"],
        "project": {"name": cfg["project"], "production_branch": cfg["production_branch"]},
        "domain": {"project": cfg["project"], "name": host},
        "dns": {
            "zone_id": cfg["zone_id"],
            "record": {
                "type": "CNAME",
                "name": host,
                "proxied": True,
                "ttl": 1,
                "comment": "apps-site: Pages custom domain, managed by tools/infra.py",
            },
        },
    }


def target(name, project):
    """The CNAME target: the project's own pages.dev name. Cloudflare picks it, so it is read, never
    built from the project name. Anything but name.pages.dev or name-suffix.pages.dev is refused."""
    sub = str((project or {}).get("subdomain", ""))
    if not re.fullmatch(rf"{re.escape(name)}(-[a-z0-9]+)?\.pages\.dev", sub):
        raise PlanError(f"the Pages project {name} reports subdomain {sub!r}, not {name}[-suffix].pages.dev")
    return sub


def load(path):
    return json.loads(pathlib.Path(path).read_text())


def _missing(api, path):
    try:
        return api.request("GET", path), False
    except ApiError as e:
        if e.status == 404:
            return None, True
        raise


def plan(want, api):
    """Actions that make the account match `want`, read-only. Raises PlanError on a replace."""
    acct, proj = want["account_id"], want["project"]
    actions = []
    project, missing = _missing(api, f"/accounts/{acct}/pages/projects/{proj['name']}")
    if missing:
        actions.append({"kind": "project", "op": "create", "body": dict(proj)})
    elif project.get("production_branch") != proj["production_branch"]:
        actions.append({"kind": "project", "op": "update",
                        "body": {"production_branch": proj["production_branch"]}})

    host = want["domain"]["name"]
    domains = [] if missing else api.request("GET", f"/accounts/{acct}/pages/projects/{proj['name']}/domains") or []
    if host not in {d.get("name") for d in domains}:
        actions.append({"kind": "domain", "op": "create", "body": {"name": host}})

    rec, zone = dict(want["dns"]["record"]), want["dns"]["zone_id"]
    if not missing:
        rec["content"] = target(proj["name"], project)
    existing = api.request("GET", f"/zones/{zone}/dns_records", query={"name": host}) or []
    if len(existing) > 1 or any(r.get("type") != "CNAME" for r in existing):
        kinds = ", ".join(sorted(r.get("type", "?") for r in existing))
        raise PlanError(f"{host} already has {kinds} records; replacing them is a person's call")
    if not existing:
        actions.append({"kind": "dns", "op": "create", "body": rec})
    elif (existing[0].get("content"), existing[0].get("proxied")) != (rec.get("content"), rec["proxied"]):
        actions.append({"kind": "dns", "op": "update", "id": existing[0]["id"], "body": rec})
    return actions


def apply(want, actions, api, only=None):
    """Run the plan's actions. A DNS action planned before the project existed has no target yet;
    it takes the subdomain from the project this run created, and is refused without one."""
    acct, name, zone = want["account_id"], want["project"]["name"], want["dns"]["zone_id"]
    done, created = [], None
    for a in actions:
        if only and a["kind"] not in only:
            continue
        if a["kind"] == "dns" and "content" not in a["body"]:
            a = {**a, "body": {**a["body"], "content": target(name, created)}}
        if a["kind"] == "project" and a["op"] == "create":
            created = api.request("POST", f"/accounts/{acct}/pages/projects", body=a["body"])
        elif a["kind"] == "project":
            api.request("PATCH", f"/accounts/{acct}/pages/projects/{name}", body=a["body"])
        elif a["kind"] == "domain":
            api.request("POST", f"/accounts/{acct}/pages/projects/{name}/domains", body=a["body"])
        elif a["op"] == "create":
            api.request("POST", f"/zones/{zone}/dns_records", body=a["body"])
        else:
            api.request("PUT", f"/zones/{zone}/dns_records/{a['id']}", body=a["body"])
        done.append(a)
    return done


def describe(action):
    body = action["body"]
    text = f"{action['op']} {action['kind']} {body.get('name', '')}".rstrip()
    if action["kind"] == "dns":
        text += f" -> {body.get('content', 'the new project subdomain')}"
    return text


def main(argv=None, env=None, api_factory=Cloudflare, out=sys.stdout):
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("desired", "outputs", "plan", "apply"))
    ap.add_argument("--config", default=str(ROOT / "infra/site.json"))
    ap.add_argument("--only", action="append", choices=KINDS)
    args = ap.parse_args(argv)
    try:
        want = desired(load(args.config))
    except ConfigError as e:
        print(f"infra: {e}", file=sys.stderr)
        return 2
    if args.command == "desired":
        print(json.dumps(want, indent=2), file=out)
        return 0
    if args.command == "outputs":
        print(f"project={want['project']['name']}\naccount_id={want['account_id']}", file=out)
        return 0
    try:
        api = api_factory(env.get("CLOUDFLARE_API_TOKEN", ""))
        actions = plan(want, api)
    except (ValueError, PlanError, ApiError) as e:
        print(f"infra: {e}", file=sys.stderr)
        return 1
    if not actions:
        print("infra: no changes", file=out)
        return 0
    for a in actions:
        if not args.only or a["kind"] in args.only:
            print(f"infra: {describe(a)}", file=out)
    if args.command == "apply":
        try:
            apply(want, actions, api, only=args.only)
        except (PlanError, ApiError) as e:
            print(f"infra: {e}", file=sys.stderr)
            return 1
        print("infra: applied", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
