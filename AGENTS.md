# AGENTS.md

The public pages for Nate's apps at `https://apps.spillson.com`: a list of apps, and for each app a support page and a privacy policy. Today that's Coach (`/coach` and `/coach/privacy`), the training app in the `nspillson/fitness` repos. The App Store and Google Play listings link here. Static HTML on Cloudflare Pages, no build step.

## Layout

| Path | One job |
|---|---|
| `public/` | Exactly what Pages serves. A file at `coach/privacy.html` is served at `/coach/privacy` |
| `public/_headers` | Security headers on every path, and noindex on the `pages.dev` copies |
| `infra/site.json` | The one input for the infrastructure: account, zone, project, branch and hostname |
| `tools/infra.py` | Decides the Pages project, its custom domain and the proxied CNAME from `infra/site.json`, then plans or applies them |
| `tools/smoke.py` | Fetches the live pages without following redirects and checks status, heading and headers |
| `tools/rollback.py` | Rolls production back to the deployment before the newest one |
| `tools/cloudflare.py` | The one seam to the Cloudflare API; tests use `tests/fakes.py` |
| `tests/fixtures/` | What Coach actually collects, copied from its repos, so the policy tests can check the page names all of it |

## Rules

1. **TDD, test first. Always.** Red, green, refactor. Every bug fix ships with the test that would have caught it.
2. **A privacy policy claims only what the code does.** Each sentence about data has to be true of the apps and the coaching service as they run today. When Coach starts or stops collecting something, update `tests/fixtures/`, the policy and its effective date in the same PR, before the app change ships. The tests fail when a fixture names something the policy doesn't. Say "I" for Nate; he's the operator.
3. **The pages stay plain.** No scripts, trackers, fonts, images or anything loaded from another host, so the policy's "no analytics or tracking code" stays true. `tests/test_site.py` holds this and the CSP in `_headers` enforces it. Wrap every `mailto:` link in `<!--email_off-->...<!--/email_off-->`: spillson.com has Cloudflare Email Address Obfuscation on, and its decoding script can't run under that CSP.
4. **Decide in code, apply with a tool** (engineering standard DEL-5). Every rule about the Cloudflare resources lives in `tools/infra.py`'s `desired()`, tested in `tests/test_infra.py` against a fake. `infra.py` never deletes and refuses to replace a DNS record of another type at the hostname; that's a person's call.
5. **Nothing deploys on red.** `pipeline.yml` deploys only after `test` and `plan` pass, only from main and only while the repo variable `APPS_SITE_DEPLOY` is `true`. It smoke-tests the deployment, then the real hostname, and rolls back on red. The wiring is tested in `tests/test_workflow.py`; change the test first.
6. **Secrets never touch the repo or an agent.** Nate sets `CLOUDFLARE_API_TOKEN` as a repo secret. Never ask for or handle the value. Never run `wrangler login` or deploy from a session.
7. **Coverage only goes up.** CI runs the suite under branch coverage and fails under `fail_under` in `.coveragerc`. Raise it when coverage rises; never lower it to make a PR pass. `tools/` is standard library only.
8. **Writing style.** Plain language a reader outside tech follows. No em dashes, no Oxford comma, headings that name the thing and never lead with a count.
9. **Docs follow the release.** Once a change deploys from main, update the README, this file and CHANGELOG.md wherever they describe it.

Run before every push:

```bash
python3 -m unittest discover -s tests
```

`just coverage` runs the same suite under coverage and writes `coverage/html/`. `just serve` serves `public/` locally.

## Git

Commit as `Nate Berent-Spillson <nate@spillson.com>`. Merge PRs with **rebase and merge**: linear history, no merge commits, no squash. A change to a privacy policy merges only after Nate has read the new text.
