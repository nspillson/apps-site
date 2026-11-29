test:
    python3 -m unittest discover -s tests

# Branch coverage of tools/, floor in .coveragerc (needs: pip install -r requirements-ci.txt).
coverage:
    python3 -m coverage run -m unittest discover -s tests
    python3 -m coverage html --fail-under=0
    python3 -m coverage report

# Serve public/ on localhost:8000. Clean URLs need the .html: /coach.html, /coach/privacy.html.
serve:
    python3 -m http.server 8000 --directory public

# What tools/infra.py would change in Cloudflare (reads only; needs CLOUDFLARE_API_TOKEN).
plan:
    python3 tools/infra.py plan

smoke base="https://apps.spillson.com":
    python3 tools/smoke.py {{base}}
