# Fixtures

Copies of what the Coach apps actually collect, so the privacy page tests can prove the page names all of it. Each one says where it came from. When the source changes, update the fixture and `public/coach/privacy.html` in the same PR; the tests fail until the page covers every item.

- `health-connect-allowlist.json`: fitness-contracts `health/allowlist.json` at 32b9fc9 (2026-11-29). The coaching service stores only what it names.
- `healthkit.json`: the HealthKit types fitness-apple reads and writes at 2197643 (2026-11-29).
