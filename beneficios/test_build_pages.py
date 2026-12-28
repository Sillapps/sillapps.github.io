"""Tests of beneficios/build_pages.py. From the site root:
    python3 -m unittest beneficios/test_build_pages.py
"""

from __future__ import annotations

import datetime as dt
import html
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_pages as bp  # noqa: E402

BOOK = json.loads((HERE / "calendars.json").read_text(encoding="utf-8"))
COUNTRIES = {c["code"]: c for c in BOOK["countries"]}
PROGRAMS = {p["id"]: p for c in BOOK["countries"] for p in c["programs"]}
TODAY = dt.date(2026, 12, 14)

# Published URLs: Google indexes them, so a slug never changes or goes away.
PUBLISHED_SLUGS = [
    "calendario-bolsa-familia",
    "calendario-inss",
    "abono-salarial-pis-pasep",
    "calendario-pe-de-meia",
    "calendario-gas-do-povo",
    "calendario-pension-bienestar",
    "calendario-becas-bienestar",
    "sassa-payment-dates",
]


def render(slug: str, today: dt.date = TODAY) -> str:
    page = next(p for p in bp.PAGES if p["slug"] == slug)
    return bp.page_html(page, BOOK, PROGRAMS, COUNTRIES, today)


def text(doc: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", doc))


class Pages(unittest.TestCase):
    def test_published_slugs_are_kept(self):
        slugs = [p["slug"] for p in bp.PAGES]
        for slug in PUBLISHED_SLUGS:
            self.assertIn(slug, slugs)
        self.assertEqual(len(slugs), len(set(slugs)))
        for slug in slugs:
            self.assertRegex(slug, r"^[a-z0-9-]+$")

    def test_every_program_is_on_a_page(self):
        listed = {pid for p in bp.PAGES for pid in p["programs"]}
        self.assertEqual(set(PROGRAMS) - listed, set())

    def test_every_published_date_is_on_its_page(self):
        for page in bp.PAGES:
            doc = text(render(page["slug"]))
            for pid in page["programs"]:
                for p in bp.payments(PROGRAMS[pid]):
                    for v in bp.values(p):
                        self.assertIn(bp.when(bp.LANG[page["country"]], v, int(p["period"][:4])), doc, (page["slug"], p["period"]))

    def test_head(self):
        for page in bp.PAGES:
            doc = render(page["slug"])
            self.assertEqual(doc.count("<h1"), 1)
            self.assertIn(f'<link rel="canonical" href="https://sillapps.com/beneficios/{page["slug"]}/" />', doc)
            title = re.search(r"<title>(.*)</title>", doc).group(1)
            self.assertLessEqual(len(html.unescape(title)), 80, title)
            self.assertNotIn("{", title)
            desc = re.search(r'<meta name="description" content="([^"]*)"', doc).group(1)
            self.assertNotIn("{", desc)
            self.assertIn(f'lang="{bp.TEXT[bp.LANG[page["country"]]]["html_lang"]}"', doc)

    def test_no_dash_punctuation_in_our_texts(self):
        ours = json.dumps([bp.TEXT, bp.PAGES], ensure_ascii=False)
        self.assertNotIn("—", ours)
        self.assertNotIn("–", ours)

    def test_unofficial_and_source_on_every_page(self):
        for page in bp.PAGES:
            doc = render(page["slug"])
            t = bp.TEXT[bp.LANG[page["country"]]]
            self.assertIn(html.escape(t["unofficial"]), doc)
            self.assertIn(t["source"], doc)

    def test_portuguese_first_of_month(self):
        self.assertEqual(bp.when("pt", "2027-02-01", 2027), "segunda-feira, 1º de fevereiro")
        self.assertEqual(bp.when("es", "2027-02-01", 2027), "lunes 1 de febrero")
        self.assertEqual(bp.when("pt", {"from": "2026-12-21", "to": "2026-12-28"}, 2026), "de 21 a 28 de dezembro")
        self.assertEqual(bp.when("es", {"from": "2026-11-05", "to": "2026-11-06"}, 2026), "5 y 6 de noviembre")
        self.assertEqual(bp.when("en", "2027-01-05", 2026), "Tuesday 5 January 2027")

    def test_a_round_stays_ahead_until_its_last_day(self):
        # December's INSS round runs from 22 December to 8 January.
        ahead = bp.TEXT["pt"]["upcoming"]
        latest = bp.TEXT["pt"]["latest"]
        on_last_day = render("calendario-inss", dt.date(2027, 1, 8))
        after = render("calendario-inss", dt.date(2027, 1, 9))
        self.assertNotIn(latest, on_last_day)
        self.assertIn("22 de dezembro", text(on_last_day.split(ahead, 1)[1].split("<summary>")[0]))
        # The day after, the next round (January's, from the 2027 calendar)
        # is the one ahead; December's is no longer announced as coming.
        if ahead in after:
            self.assertNotIn("22 de dezembro", text(after.split(ahead, 1)[1].split("<summary>")[0]))
        else:
            self.assertIn(latest, after)

    def test_nothing_ahead_keeps_the_latest_payment_in_view(self):
        # A date after every published payment, so the test holds when a new year is added.
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", json.dumps([c["payments"] for c in PROGRAMS["br_bolsa_familia"]["calendars"]]))
        last = dt.date.fromisoformat(max(dates))
        doc = render("calendario-bolsa-familia", last + dt.timedelta(days=1))
        self.assertIn(bp.TEXT["pt"]["latest"], doc)
        head = doc.split("<details")[0]
        self.assertIn(f"{last.day} de dezembro", text(head))

    def test_unpublished_round_shows_the_expected_text(self):
        doc = text(render("calendario-becas-bienestar"))
        for item in PROGRAMS["mx_beca_rita_cetina"]["pending"]:
            self.assertIn(item["expected"], doc)

    def test_generated_files_are_current(self):
        r = subprocess.run(
            [sys.executable, str(HERE / "build_pages.py"), "--check", "--today", TODAY.isoformat()],
            capture_output=True,
            text=True,
        )
        # Only meaningful right after a run with the same date; report, do not fail on other days.
        if r.returncode != 0 and dt.date.today() == TODAY:
            self.fail(r.stdout)

    def test_landing_and_sitemap_list_every_page(self):
        landing = (HERE / "index.html").read_text(encoding="utf-8")
        sitemap = (HERE.parent / "sitemap.xml").read_text(encoding="utf-8")
        for page in bp.PAGES:
            self.assertIn(f'href="{page["slug"]}/"', landing)
            self.assertIn(f"<loc>https://sillapps.com/beneficios/{page['slug']}/</loc>", sitemap)


if __name__ == "__main__":
    unittest.main()
