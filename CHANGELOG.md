# Changelog

Releases of apps.spillson.com. Every release that deploys from main gets an entry.

## v0.1.0 (unreleased)

- The Coach privacy policy at `/coach/privacy`, effective November 29, 2026: what Coach reads from Apple Health and Health Connect, what you log, Ask and Anthropic, where data lives, who can see it, security, deletion and the Health Connect Limited Use statement. Its tests check it names everything in Coach's Health Connect allowlist and every HealthKit type the apps touch.
- The Coach support page at `/coach`, the apps index at `/` and a 404 page. One stylesheet, no scripts, a locked down CSP and noindex on the `pages.dev` copies.
- `tools/infra.py` (Pages project, custom domain and CNAME from `infra/site.json`), `tools/smoke.py` and `tools/rollback.py`, with tests against a fake Cloudflare API.
- `pipeline.yml`: test under branch coverage, plan and a deploy gated on `APPS_SITE_DEPLOY` that smoke-tests and rolls back on red.
