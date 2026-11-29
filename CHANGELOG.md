# Changelog

Releases of apps.spillson.com. Every release that deploys from main gets an entry.

## v0.1.0 (unreleased)

- Fix: the contact address shows on every page. spillson.com has Cloudflare Email Address Obfuscation on, which swapped it for "[email protected]" and a decoding script the CSP blocks. Each link is now wrapped in `<!--email_off-->`, a test checks every page and the smoke check fails if a live page loses its `mailto:` link.
- Fix: the CNAME for `apps.spillson.com` points at the `pages.dev` name Cloudflare gave the project, read from the API. Cloudflare named it `apps-site-6j2.pages.dev`, so the old target, built from the project name, would have pointed at someone else's project. The first deploy stopped before the DNS step, so nothing pointed there.
- Fix: the deployment smoke check waits up to 5 minutes for a new deployment's certificate, and a page that doesn't answer is reported with the reason instead of `HTTP 0`.
- The Coach privacy policy at `/coach/privacy`, effective November 29, 2026: what Coach reads from Apple Health and Health Connect, what you log, Ask and Anthropic, where data lives, who can see it, security, deletion and the Health Connect Limited Use statement. Its tests check it names everything in Coach's Health Connect allowlist and every HealthKit type the apps touch.
- The Coach support page at `/coach`, the apps index at `/` and a 404 page. One stylesheet, no scripts, a locked down CSP and noindex on the `pages.dev` copies.
- `tools/infra.py` (Pages project, custom domain and CNAME from `infra/site.json`), `tools/smoke.py` and `tools/rollback.py`, with tests against a fake Cloudflare API.
- `pipeline.yml`: test under branch coverage, plan and a deploy gated on `APPS_SITE_DEPLOY` that smoke-tests and rolls back on red.
