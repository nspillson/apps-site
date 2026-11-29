"""The pages themselves: well formed, self-contained, linked up, and a privacy policy that names
everything Coach actually collects (fixtures/README.md says where each list comes from)."""
import html.parser
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
FIXTURES = ROOT / "tests/fixtures"
CONTACT = "nate@spillson.com"
DASHES = (chr(0x2014), "&" + "mdash;", "&#" + "8212;")  # spelled so this file passes its own test
PAGES = sorted(PUBLIC.rglob("*.html"))
PRIVACY = (PUBLIC / "coach/privacy.html").read_text()
LIMITED_USE = ("The use of information received from Health Connect will adhere to the Health Connect "
               "Permissions policy, including the Limited Use requirements.")

# Each Health Connect item the coaching service keeps, and the words the policy uses for it.
HEALTH_CONNECT_WORDS = {
    "steps": "steps",
    "active_calories": "active calories",
    "resting_heart_rate": "resting heart rate",
    "heart_rate_variability_rmssd": "heart rate variability",
    "vo2_max": "VO2 max",
    "weight": "weight",
    "body_fat": "body fat",
    "lean_body_mass": "lean body mass",
    "sleep_asleep": "time asleep",
    "sleep_deep": "deep",
    "sleep_light": "light",
    "sleep_rem": "REM",
    "sleep_awake": "time awake",
    "dietary_energy": "nutrition: calories",
    "protein": "protein",
    "carbohydrates": "carbohydrates",
    "fat": "fat",
    "fiber": "fiber",
    "start": "start and end time",
    "end": "start and end time",
    "type": "type",
    "duration_min": "duration",
    "active_kcal": "active calories",
    "avg_hr": "average",
    "max_hr": "maximum heart rate",
    "distance_mi": "distance",
    "source_app": "the app that recorded the session",
}
HEALTHKIT_WORDS = {
    "workoutType": "workouts",
    "heartRate": "heart rate",
    "restingHeartRate": "resting heart rate",
    "activeEnergyBurned": "active energy",
    "distanceWalkingRunning": "walking and running distance",
}


class Page(html.parser.HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.tags, self.ids, self.links, self.h1 = [], set(), [], []
        self._in_h1, self.title = False, ""
        self._in_title = False
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if "id" in a:
            self.ids.add(a["id"])
        for key in ("href", "src"):
            if key in a:
                self.links.append(a[key])
        self._in_h1 |= tag == "h1"
        self._in_title |= tag == "title"

    def handle_endtag(self, tag):
        if tag == "h1":
            self._in_h1 = False
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_h1:
            self.h1.append(data)
        if self._in_title:
            self.title += data


def served(path):
    """The file Pages serves for a clean URL path, or None."""
    if path == "/":
        return PUBLIC / "index.html"
    rel = path.lstrip("/")
    for candidate in (rel, rel + ".html", rel + "/index.html"):
        f = PUBLIC / candidate
        if f.is_file():
            return f
    return None


def text_of(markup):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", markup))


class EveryPage(unittest.TestCase):
    def test_there_are_pages(self):
        self.assertEqual({p.relative_to(PUBLIC).as_posix() for p in PAGES},
                         {"index.html", "coach.html", "coach/privacy.html", "404.html"})

    def test_head_and_one_heading(self):
        for p in PAGES:
            with self.subTest(page=p.name):
                page = Page(p.read_text())
                tags = dict((t, a) for t, a in page.tags if t in ("html",))
                self.assertEqual(tags["html"].get("lang"), "en")
                self.assertIn(("meta", {"charset": "utf-8"}), page.tags)
                self.assertTrue(any(t == "meta" and a.get("name") == "viewport" for t, a in page.tags))
                self.assertTrue(page.title.strip())
                self.assertEqual(len([t for t, _ in page.tags if t == "h1"]), 1)
                self.assertIn(("link", {"rel": "stylesheet", "href": "/style.css"}), page.tags)

    def test_nothing_loads_from_anywhere_else_and_no_scripts(self):
        for p in PAGES:
            with self.subTest(page=p.name):
                page = Page(p.read_text())
                self.assertFalse([t for t, _ in page.tags if t in ("script", "iframe", "img", "form")])
                for link in page.links:
                    self.assertTrue(link.startswith(("/", "#", "mailto:")), link)

    def test_every_internal_link_lands(self):
        for p in PAGES:
            page = Page(p.read_text())
            for link in page.links:
                if link.startswith("mailto:"):
                    continue
                path, _, anchor = link.partition("#")
                target = served(path) if path else p
                with self.subTest(page=p.name, link=link):
                    self.assertIsNotNone(target)
                    if anchor:
                        self.assertIn(anchor, Page(target.read_text()).ids)

    def test_one_contact_address(self):
        for p in PAGES:
            for link in Page(p.read_text()).links:
                if link.startswith("mailto:"):
                    self.assertEqual(link, f"mailto:{CONTACT}")

    def test_contact_links_opt_out_of_cloudflare_email_obfuscation(self):
        # spillson.com has Email Address Obfuscation on. It swaps each address for a script-decoded
        # placeholder, and the CSP blocks every script, so readers would see "[email protected]".
        anchor = f'<a href="mailto:{CONTACT}">{CONTACT}</a>'
        for p in PAGES:
            text = p.read_text()
            with self.subTest(page=p.name):
                self.assertEqual(text.count("mailto:"), text.count(f"<!--email_off-->{anchor}<!--/email_off-->"))

    def test_every_page_but_404_is_reachable_from_the_index(self):
        seen, todo = set(), ["/"]
        while todo:
            f = served(todo.pop())
            if f is None or f in seen:
                continue
            seen.add(f)
            todo += [l.partition("#")[0] for l in Page(f.read_text()).links if l.startswith("/") and l != "/style.css"]
        self.assertEqual(seen, set(PAGES) - {PUBLIC / "404.html"})

    def test_house_style_no_em_dashes(self):
        for p in sorted(ROOT.rglob("*")):
            if p.is_file() and ".git" not in p.parts and p.suffix in (".html", ".md", ".css", ".py", ".yml", ".json"):
                with self.subTest(file=str(p.relative_to(ROOT))):
                    text = p.read_text()
                    for dash in DASHES:
                        self.assertNotIn(dash, text)


class Headers(unittest.TestCase):
    TEXT = (PUBLIC / "_headers").read_text()

    def test_locked_down_csp_on_every_path(self):
        block = self.TEXT.split("\n\n")[0]
        self.assertTrue(block.startswith("/*\n"))
        self.assertIn("Content-Security-Policy: default-src 'none'; style-src 'self'", block)
        self.assertIn("frame-ancestors 'none'", block)
        self.assertNotIn("unsafe", self.TEXT)
        self.assertIn("X-Content-Type-Options: nosniff", block)
        self.assertIn("Referrer-Policy: no-referrer", block)

    def test_pages_dev_copies_are_not_indexed(self):
        self.assertIn("https://:project.pages.dev/*\n  X-Robots-Tag: noindex", self.TEXT)
        self.assertIn("https://:version.:project.pages.dev/*\n  X-Robots-Tag: noindex", self.TEXT)


class PrivacyPolicy(unittest.TestCase):
    TEXT = text_of(PRIVACY)

    def section(self, anchor):
        start = PRIVACY.index(f'id="{anchor}"')
        end = PRIVACY.find("<h2", start)
        return text_of(PRIVACY[start:end])

    def test_dated(self):
        self.assertRegex(PRIVACY, r'<p class="meta">Effective (January|February|March|April|May|June|July|'
                                  r'August|September|October|November|December) \d{1,2}, 20\d\d</p>')

    def test_carries_the_limited_use_statement_verbatim(self):
        self.assertIn(LIMITED_USE, self.TEXT)

    def test_covers_what_google_and_apple_ask_a_policy_to_cover(self):
        for anchor in ("health-connect", "apple-health", "use", "where", "access", "security", "deletion",
                       "health-commitments", "changes", "contact"):
            with self.subTest(anchor=anchor):
                self.assertIn(f'id="{anchor}"', PRIVACY)
        for promise in ("advertising", "sells", "credit, insurance, employment or lending", "encrypted"):
            self.assertIn(promise, self.TEXT)

    def test_names_every_health_connect_item_the_service_keeps(self):
        allow = json.loads((FIXTURES / "health-connect-allowlist.json").read_text())
        items = list(allow["metrics"]) + list(allow["workout_fields"])
        unmapped = [i for i in items if i not in HEALTH_CONNECT_WORDS]
        self.assertEqual(unmapped, [], "the allowlist gained items; add them to the policy and this map")
        hc = self.section("health-connect")
        for item in items:
            with self.subTest(item=item):
                self.assertIn(HEALTH_CONNECT_WORDS[item], hc)

    def test_names_every_healthkit_type_the_apps_touch(self):
        kit = json.loads((FIXTURES / "healthkit.json").read_text())
        types = set(kit["phone_reads"]) | set(kit["watch_reads"]) | set(kit["writes"])
        self.assertEqual(types - set(HEALTHKIT_WORDS), set(), "a new HealthKit type; add it to the policy and this map")
        apple = self.section("apple-health")
        for t in kit["phone_reads"]:
            with self.subTest(read=t):
                self.assertIn(HEALTHKIT_WORDS[t], apple)
        self.assertIn("Apple Watch app reads heart rate and active energy", apple)
        self.assertIn("saves your gym sessions and breaks to Apple Health as workouts", apple)

    def test_names_every_service_that_handles_data(self):
        where = self.section("where")
        for service in ("Cloudflare", "Fly.io", "GitHub", "Anthropic", "Grafana Cloud", "Healthchecks"):
            self.assertIn(service, where)

    def test_ask_never_gets_health_connect_data(self):
        self.assertIn("Health Connect data is never sent to Anthropic", self.section("ask"))


if __name__ == "__main__":
    unittest.main()
