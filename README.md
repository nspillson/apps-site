# apps-site

Support pages and privacy policies for Nate's apps, served at `https://apps.spillson.com`.

| Page | Address |
|---|---|
| Apps | `https://apps.spillson.com/` |
| Coach | `https://apps.spillson.com/coach` |
| Coach privacy policy | `https://apps.spillson.com/coach/privacy` |

Everything served is in `public/`. There's no build step: Cloudflare Pages serves the folder as it is, with clean URLs.

## Test

```bash
python3 -m unittest discover -s tests
```

The suite checks every page (head, one heading, no scripts or outside resources, links that land, one contact address, no em dashes), the security headers and the Coach policy against what Coach collects (`tests/fixtures/`). It also tests the infrastructure tools against a fake Cloudflare API and the pipeline's wiring.

## Deploy

`pipeline.yml` deploys on every push to main once the repo variable `APPS_SITE_DEPLOY` is `true`:

1. `tools/infra.py apply --only project` creates the Pages project `apps-site` if it's missing.
2. Wrangler deploys `public/` to it.
3. `tools/smoke.py` checks the new deployment.
4. `tools/infra.py apply` attaches `apps.spillson.com` and creates its proxied CNAME to the project's own `pages.dev` name, which it reads from Cloudflare (`apps-site-6j2.pages.dev`; Cloudflare added the suffix).
5. `tools/smoke.py https://apps.spillson.com --wait 600` checks the real hostname, waiting up to 10 minutes for its first certificate.
6. On any failure, `tools/rollback.py` puts production back on the previous good deployment.

On pull requests the `plan` job prints what `tools/infra.py` would change, reading only.

### One-time setup

Nate does these; agents never see the token.

1. Create a Cloudflare API token with **Account: Cloudflare Pages: Edit** and **Zone: DNS: Edit** for `spillson.com`.
2. Save it as the repo secret `CLOUDFLARE_API_TOKEN`.
3. Set the repo variable `APPS_SITE_DEPLOY` to `true`. Until then nothing reaches Cloudflare.

### Rollback

The deploy job rolls back by itself when a smoke check fails. To roll back by hand, revert the commit on main and let the pipeline redeploy, or run `CLOUDFLARE_API_TOKEN=... python3 tools/rollback.py`.
