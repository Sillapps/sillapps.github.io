#!/usr/bin/env python3
"""Calendar pages of Dia do Pagamento on sillapps.com, generated from calendars.json.

One page per official calendar, in the language of its country:
    beneficios/<slug>/index.html   e.g. beneficios/calendario-bolsa-familia/

Each page shows the dates exactly as published in beneficios/calendars.json
(written by tool/build_calendars.py of sillapps-beneficios, the same file the
app reads): the payments still to come first, the earlier ones folded below,
the official notes, the source of each calendar and when it was last checked.
Rounds announced but not published yet show the data's own "expected" text,
never a guessed date.

The only thing that depends on the day the script runs is which payments are
"still to come" (their last day is today or later, in the country's time) and
the month named in the page title. The hourly site workflow reruns it, so
pages move on by themselves when a payment day passes.

The script also rewrites two generated blocks, between the markers
"beneficios:pages:start" and "beneficios:pages:end":
    - the list of calendars in beneficios/index.html,
    - the page URLs in sitemap.xml.
Everything outside these markers is hand-written and left untouched.

URLs are permanent (Google indexes them): never rename a slug in PAGES.
A program of calendars.json that no page lists is reported as a warning.

HOW TO RERUN (after every new calendars.json):
    python3 beneficios/build_pages.py            (from the site root)
tool/publish_site.sh of sillapps-beneficios runs it and stages the pages.
Python 3.9+, standard library only.

Options:
    --today YYYY-MM-DD   generation date (default: today)
    --check              exit with status 1 if a file would change
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent  # beneficios/
SITE = HERE.parent
BASE_URL = "https://sillapps.com"
APP_URL = f"{BASE_URL}/beneficios/"
CSS = "/styles.css?v=20261214-1"
FONTS_CSS = "/fonts/fonts.css?v=20261118-1"
ICON = "/beneficios/icon-192.png?v=20261118"
PLAY = "https://play.google.com/store/apps/details?id=com.sillapps.beneficios&amp;referrer=utm_source%3Dsillapps.com%26utm_medium%3Dcalendar-page"
APPSTORE = "https://apps.apple.com/app/id6822545419"
START, END = "beneficios:pages:start", "beneficios:pages:end"

e = html.escape

# ---------------------------------------------------------------- languages

MONTHS = {
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split(),
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(),
    "en": "January February March April May June July August September October November December".split(),
}
WEEKDAYS = {
    "pt": ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}

TEXT = {
    "pt": {
        "html_lang": "pt-BR",
        "home": "Dia do Pagamento",
        "unofficial": "Página não oficial: datas copiadas do calendário oficial.",
        "upcoming": "Próximos pagamentos",
        "earlier": "Pagamentos anteriores",
        "latest": "Último pagamento",
        "none_upcoming": "Nenhuma data futura publicada ainda. Quando o calendário oficial sair, ela aparece aqui.",
        "not_published": "Ainda não publicado",
        "notes": "Bom saber",
        "source": "Fonte oficial",
        "published": "publicado em",
        "verified": "conferido por nós em",
        "date": "Data",
        "app_title": "No app",
        "app_text": (
            "No app Dia do Pagamento você escolhe o benefício e o final uma vez e vê a próxima data e quantos dias "
            "faltam. As datas também podem ir para a agenda do celular. Grátis para uma pessoa; o Pro, compra única, "
            "acrescenta a família, os avisos na véspera e no dia e o widget."
        ),
        "others": "Outros calendários",
        "disclaimer": "O Dia do Pagamento é um app não oficial e não tem vínculo com {agency}. Confira sempre no canal oficial.",
        "footer": "Esta página não usa cookies nem análise. © {year} Sillapps. App Store é uma marca da Apple Inc. Google Play é uma marca da Google LLC.",
        "privacy": "Privacidade",
        "legal": "Aviso legal",
        "play_badge": ("/brand/badges/google-play-en.png", "Disponível no Google Play"),
        "and": "e",
        "list_title": "Calendários do Brasil",
    },
    "es": {
        "html_lang": "es-MX",
        "home": "Calendario de Pagos",
        "unofficial": "Página no oficial: fechas copiadas del calendario oficial.",
        "upcoming": "Próximos pagos",
        "earlier": "Pagos anteriores",
        "latest": "Último pago",
        "none_upcoming": "Todavía no hay fechas futuras publicadas. Cuando salga el calendario oficial, aparecerán aquí.",
        "not_published": "Todavía no publicado",
        "notes": "Para saber",
        "source": "Fuente oficial",
        "published": "publicado el",
        "verified": "revisado por nosotros el",
        "date": "Fecha",
        "app_title": "En la app",
        "app_text": (
            "En la app Calendario de Pagos eliges tu programa y tu letra una vez y ves tu próxima fecha y cuántos días "
            "faltan. Las fechas también pueden ir al calendario de tu celular. Gratis para una persona; Pro, pago único, "
            "agrega a tu familia, el aviso un día antes y el día del pago, y el widget."
        ),
        "others": "Otros calendarios",
        "disclaimer": "Calendario de Pagos es una app no oficial y no está afiliada a {agency}. Confirma siempre en el canal oficial.",
        "footer": "Esta página no usa cookies ni analítica. © {year} Sillapps. App Store es una marca de Apple Inc. Google Play es una marca de Google LLC.",
        "privacy": "Privacidad",
        "legal": "Aviso legal",
        "play_badge": ("/brand/badges/google-play-es-419.png", "Disponible en Google Play"),
        "and": "y",
        "list_title": "Calendarios de México",
    },
    "en": {
        "html_lang": "en-ZA",
        "home": "Grant Payment Dates",
        "unofficial": "Unofficial page: dates copied from the official schedule.",
        "upcoming": "Coming payments",
        "earlier": "Earlier payments",
        "latest": "Latest payment",
        "none_upcoming": "No future date has been published yet. It will show here once the official schedule is out.",
        "not_published": "Not published yet",
        "notes": "Good to know",
        "source": "Official source",
        "published": "published on",
        "verified": "checked by us on",
        "date": "Date",
        "app_title": "In the app",
        "app_text": (
            "In the Grant Payment Dates app you pick your grant once and see your next payment date and how many days "
            "are left. The dates can also go into your phone's calendar. Free for one person; Pro, a one-time purchase, "
            "adds your family, an alert the day before and on payday, and the widget."
        ),
        "others": "Other schedules",
        "disclaimer": "Grant Payment Dates is an unofficial app, not affiliated with {agency}. Always check the official channel.",
        "footer": "This page uses no cookies and no analytics. © {year} Sillapps. App Store is a trademark of Apple Inc. Google Play is a trademark of Google LLC.",
        "privacy": "Privacy",
        "legal": "Legal notice",
        "play_badge": ("/brand/badges/google-play-en.png", "Get it on Google Play"),
        "and": "and",
        "list_title": "South African grants",
    },
}
LEGAL_ANCHOR = {"pt": "es", "es": "es", "en": "en"}

# Header of the key column, by key kind.
KEY_HEADER = {
    "nis_last_digit": "Final do NIS",
    "benefit_last_digit": "Final do benefício",
    "birth_month": "Nascidos em",
    "surname_letter": "Letra del apellido",
    "grant_type": "Grant",
}

# ---------------------------------------------------------------- pages
# slug (permanent URL), country, program ids, texts. {month} is the month of
# the first payment still to come (else the last one), {year} its year.

PAGES = [
    {
        "slug": "calendario-bolsa-familia",
        "country": "BR",
        "programs": ["br_bolsa_familia"],
        "title": "Calendário Bolsa Família {month} {year} por final do NIS",
        "h1": "Calendário do Bolsa Família",
        "link": "Por final do NIS",
        "description": "Datas de pagamento do Bolsa Família por final do NIS, de {first} a {last}, copiadas do calendário oficial do MDS. Página não oficial.",
        "lead": "O dia do pagamento depende do último dígito do NIS do responsável familiar, impresso no cartão.",
    },
    {
        "slug": "calendario-inss",
        "country": "BR",
        "programs": ["br_inss_ate_1sm", "br_inss_acima_1sm"],
        "title": "Calendário INSS {month} {year}: pagamento por final do benefício",
        "h1": "Calendário de pagamentos do INSS",
        "link": "Aposentadorias, pensões e BPC, por final do benefício",
        "description": "Datas de pagamento do INSS e do BPC por final do número do benefício, de {first} a {last}, até e acima de 1 salário mínimo, copiadas do calendário oficial. Página não oficial.",
        "lead": "O dia depende do último número antes do traço no número do benefício (em 123.456.789-0, o final é 9) e do valor: até 1 salário mínimo, ou acima.",
    },
    {
        "slug": "abono-salarial-pis-pasep",
        "country": "BR",
        "programs": ["br_abono_salarial_pis_pasep"],
        "title": "Abono salarial PIS/Pasep {year}: calendário por mês de nascimento",
        "h1": "Calendário do abono salarial PIS/Pasep",
        "link": "Por mês de nascimento",
        "description": "Quando sai o abono salarial PIS/Pasep para cada mês de nascimento, copiado do calendário oficial do Ministério do Trabalho. Página não oficial.",
        "lead": "Só para quem tem direito ao abono. A data de liberação depende do mês de nascimento, e o saque vai até o fim do prazo.",
    },
    {
        "slug": "calendario-pe-de-meia",
        "country": "BR",
        "programs": ["br_pe_de_meia", "br_pe_de_meia_eja"],
        "title": "Calendário Pé-de-Meia {year}: datas das parcelas",
        "h1": "Calendário do Pé-de-Meia",
        "link": "Parcelas do ensino médio regular e da EJA",
        "description": "Datas de pagamento das parcelas do Pé-de-Meia, ensino médio regular e EJA, copiadas do calendário oficial do MEC. Página não oficial.",
        "lead": "Cada parcela é paga num período de alguns dias; o dia exato varia para cada estudante.",
    },
    {
        "slug": "calendario-gas-do-povo",
        "country": "BR",
        "programs": ["br_gas_do_povo"],
        "title": "Gás do Povo {year}: datas de liberação dos vales",
        "h1": "Calendário do Gás do Povo",
        "link": "Liberação dos vales-recarga",
        "description": "Datas de liberação dos vales-recarga do Gás do Povo, copiadas da página oficial do programa. Página não oficial.",
        "lead": "Os vales são liberados numa data fixa do mês; cada família recebe um vale a cada 2 ou 3 meses.",
    },
    {
        "slug": "calendario-pension-bienestar",
        "country": "MX",
        "programs": ["mx_adultos_mayores", "mx_discapacidad", "mx_mujeres_bienestar", "mx_madres_trabajadoras"],
        "title": "Calendario Pensión Bienestar {month} {year} por letra del apellido",
        "bimester": True,
        "h1": "Calendario de pagos de las Pensiones Bienestar",
        "link": "Adultos Mayores, Discapacidad, Mujeres y Madres Trabajadoras, por letra",
        "description": "Fechas de pago de la Pensión de Adultos Mayores, Discapacidad, Mujeres Bienestar y Madres Trabajadoras por letra del primer apellido, copiadas del calendario oficial. Página no oficial.",
        "lead": "El depósito llega a la Tarjeta del Bienestar según la primera letra del primer apellido. Puedes disponer del dinero desde ese día.",
    },
    {
        "slug": "calendario-becas-bienestar",
        "country": "MX",
        "programs": ["mx_beca_rita_cetina", "mx_beca_benito_juarez", "mx_beca_jovenes_escribiendo_el_futuro", "mx_beca_gertrudis_bocanegra"],
        "title": "Calendario Becas Bienestar {month} {year}: Rita Cetina, Benito Juárez",
        "h1": "Calendario de pagos de las Becas Bienestar",
        "link": "Rita Cetina, Benito Juárez, Jóvenes Escribiendo el Futuro y Gertrudis Bocanegra",
        "description": "Fechas de pago de las becas Rita Cetina, Benito Juárez, Jóvenes Escribiendo el Futuro y Gertrudis Bocanegra por letra del primer apellido, copiadas del calendario oficial. Página no oficial.",
        "lead": "Cada beca tiene su calendario; el día depende de la primera letra del primer apellido de quien recibe la beca o de su tutor.",
    },
    {
        "slug": "sassa-payment-dates",
        "country": "ZA",
        "programs": ["za_sassa_grants", "za_srd"],
        "title": "SASSA payment dates {month} {year} and the 2026/27 schedule",
        "h1": "SASSA grant payment dates",
        "link": "Older Persons, Disability, Children's grants and SRD",
        "description": "SASSA payment dates for the Older Persons, Disability and Children's grants, month by month, copied from the official 2026/27 schedule. Unofficial page.",
        "lead": "The day depends on the grant: Older Persons first, then Disability, then Children's grants. SRD has its own dates, announced each month.",
    },
]
LANG = {"BR": "pt", "MX": "es", "ZA": "en"}
# Short names of calendars.json too short for a heading.
SHORT = {"mx_beca_jovenes_escribiendo_el_futuro": "Beca Jóvenes Escribiendo el Futuro"}

# ---------------------------------------------------------------- dates


def day(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def span(value) -> tuple[dt.date, dt.date]:
    if isinstance(value, dict):
        return day(value["from"]), day(value["to"])
    return day(value), day(value)


def month_year(lang: str, d: dt.date) -> str:
    m = MONTHS[lang][d.month - 1]
    return f"{m} de {d.year}" if lang in ("pt", "es") else f"{m} {d.year}"


def _dm(lang: str, d: dt.date, year: bool) -> str:
    m = MONTHS[lang][d.month - 1]
    if lang == "en":
        return f"{d.day} {m}" + (f" {d.year}" if year else "")
    n = "1º" if lang == "pt" and d.day == 1 else str(d.day)
    return f"{n} de {m}" + (f" de {d.year}" if year else "")


def when(lang: str, value, ref_year: int) -> str:
    """'quarta-feira, 10 de dezembro', '5 e 6 de novembro', 'de 23 a 30 de março'."""
    a, b = span(value)
    year = a.year != ref_year or b.year != ref_year
    if a == b:
        wd = WEEKDAYS[lang][a.weekday()]
        return f"{wd}, {_dm(lang, a, year)}" if lang == "pt" else f"{wd} {_dm(lang, a, year)}"
    same_month = (a.year, a.month) == (b.year, b.month)
    if same_month and (b - a).days == 1:
        return f"{a.day} {TEXT[lang]['and']} {_dm(lang, b, year)}"
    if same_month:
        first = str(a.day)
    else:
        first = _dm(lang, a, year and a.year != b.year)
    if lang == "pt":
        return f"de {first} a {_dm(lang, b, year)}"
    if lang == "es":
        return f"del {first} al {_dm(lang, b, year)}"
    return f"{first} to {_dm(lang, b, year)}"


# ---------------------------------------------------------------- data


def payments(program: dict) -> list[dict]:
    """Every payment of the program, by period; a later calendar overrides a period."""
    by_period: dict[str, tuple[str, dict, dict]] = {}
    for cal in program.get("calendars", []):
        for p in cal.get("payments", []):
            prev = by_period.get(p["period"])
            if prev is None or cal["published"] >= prev[0]:
                by_period[p["period"]] = (cal["published"], p, cal)
    return [dict(p, _cal=cal) for _, p, cal in (by_period[k] for k in sorted(by_period))]


def values(p: dict) -> list:
    return list(p["by_key"].values()) if "by_key" in p else [p["all"]]


def last_day(p: dict) -> dt.date:
    return max(span(v)[1] for v in values(p))


def first_day(p: dict) -> dt.date:
    return min(span(v)[0] for v in values(p))


def heading(lang: str, p: dict) -> str:
    label = p["label"]
    if re.search(r"20\d\d", label):
        return label
    return f"{label}, {p['period'][:4]}"


def key_label(program: dict, lang: str, k: str) -> str:
    kind = program["key"]
    if kind == "nis_last_digit":
        return f"NIS final {k}"
    if kind == "benefit_last_digit":
        return f"Final {k}"
    if kind == "birth_month":
        return MONTHS["pt"][int(k) - 1].capitalize()
    if kind == "surname_letter":
        return k
    return (program.get("key_labels") or {}).get(k, k)


def signature(program: dict) -> str:
    """Programs with the same dates share one table (the four Bienestar pensions)."""
    return json.dumps([(p["period"], p.get("by_key"), p.get("all")) for p in payments(program)], sort_keys=True)


# ---------------------------------------------------------------- html


def table_by_key(program: dict, lang: str, p: dict, ref_year: int) -> str:
    distinct = {json.dumps(v, sort_keys=True) for v in p["by_key"].values()}
    if len(distinct) == 1 and len(p["by_key"]) == len(program["key_values"]):
        # Same day for every key (Bolsa Família, December 2026): one line.
        everyone = {"pt": "Todos os finais", "es": "Todas las letras", "en": "Every grant"}[lang]
        value = next(iter(p["by_key"].values()))
        return (
            f'<table class="data-table bf-table"><tbody><tr><th scope="row">{everyone}</th>'
            f"<td>{e(when(lang, value, ref_year))}</td></tr></tbody></table>"
        )
    rows = "".join(
        f"<tr><th scope=\"row\">{e(key_label(program, lang, k))}</th><td>{e(when(lang, program_value(p, k), ref_year))}</td></tr>"
        for k in program["key_values"]
        if k in p["by_key"]
    )
    # Long key names (SASSA's "Children's grants (Child Support, Foster Child)") wrap.
    long_ = " bf-long" if program["key"] == "grant_type" else ""
    return (
        f'<table class="data-table bf-table{long_}"><thead><tr><th scope="col">{e(KEY_HEADER[program["key"]])}</th>'
        f'<th scope="col">{e(TEXT[lang]["date"])}</th></tr></thead><tbody>{rows}</tbody></table>'
    )


def program_value(p: dict, k: str):
    return p["by_key"][k]


def table_all(lang: str, pays: list[dict]) -> str:
    """No key (Pé-de-Meia, Gás do Povo): one row per payment."""
    rows = "".join(
        f'<tr><th scope="row">{e(heading(lang, p))}</th><td>{e(when(lang, p["all"], int(p["period"][:4])))}</td></tr>'
        for p in pays
    )
    return f'<table class="data-table bf-table"><tbody>{rows}</tbody></table>'


def block(program: dict, lang: str, pays: list[dict], open_: bool) -> str:
    if not pays:
        return ""
    if "all" in pays[0]:
        return table_all(lang, pays)
    out = []
    for p in pays:
        out.append(f'<h4 class="bf-period">{e(heading(lang, p))}</h4>' + table_by_key(program, lang, p, int(p["period"][:4])))
    return "".join(out)


def program_section(group: list[dict], lang: str, today: dt.date) -> str:
    program = group[0]
    t = TEXT[lang]
    # One program: its full name; several sharing one table: their short names.
    names = [group[0]["name"]] if len(group) == 1 else [SHORT.get(g["id"], g["short_name"]) for g in group]
    title = names[0] if len(names) == 1 else ", ".join(names[:-1]) + f" {t['and']} " + names[-1]
    pays = payments(program)
    coming = [p for p in pays if last_day(p) >= today]
    earlier = [p for p in pays if last_day(p) < today][::-1]
    parts = [f'<section class="section bf-program" id="{e(program["id"])}">', f"<h2>{e(title)}</h2>"]
    if program.get("summary") and len(group) == 1:
        parts.append(f'<p class="note">{e(program["summary"])}</p>')
    parts.append(f'<h3>{e(t["upcoming"])}</h3>')
    if coming:
        parts.append(block(program, lang, coming, True))
    pending = program.get("pending") or []
    for item in pending:
        parts.append(
            f'<p class="bf-pending"><strong>{e(heading(lang, item))}: {e(t["not_published"])}.</strong> {e(item.get("expected", ""))}</p>'
        )
    if not coming and not pending:
        parts.append(f'<p class="bf-pending">{e(t["none_upcoming"])}</p>')
    if earlier and not coming:
        # Nothing ahead yet: the latest payment stays in view, the rest folds.
        parts.append(f'<h3>{e(t["latest"])}</h3>' + block(program, lang, earlier[:1], True))
        earlier = earlier[1:]
    if earlier:
        parts.append(f'<details class="bf-earlier"><summary>{e(t["earlier"])}</summary>{block(program, lang, earlier, False)}</details>')
    notes = []
    for cal in program.get("calendars", []):
        for n in cal.get("notes", []):
            if n not in notes:
                notes.append(n)
    for n in program.get("notes", []):
        if n not in notes:
            notes.append(n)
    if notes:
        parts.append(f'<h3>{e(t["notes"])}</h3><ul class="bf-notes">' + "".join(f"<li>{e(n)}</li>" for n in notes) + "</ul>")
    sources = []
    for cal in sorted(program.get("calendars", []), key=lambda c: c["published"], reverse=True):
        sources.append(
            f'<a href="{e(cal["source_url"])}" rel="noopener">{e(cal["source_title"])}</a>, '
            f'{e(t["published"])} {e(_dm(lang, day(cal["published"]), True))}; '
            f'{e(t["verified"])} {e(_dm(lang, day(cal["last_verified"]), True))}.'
        )
    if not sources and program.get("official_url"):
        sources.append(f'<a href="{e(program["official_url"])}" rel="noopener">{e(program["official_url"])}</a>')
    if sources:
        parts.append(f'<p class="bf-source"><strong>{e(t["source"])}:</strong> ' + "<br />".join(sources) + "</p>")
    parts.append("</section>")
    return "\n".join(parts)


def groups(page: dict, programs: dict) -> list[list[dict]]:
    out: list[list[dict]] = []
    seen: dict[str, list[dict]] = {}
    for pid in page["programs"]:
        prog = programs.get(pid)
        if prog is None:
            continue
        sig = signature(prog) if prog.get("calendars") else pid
        if sig in seen:
            seen[sig].append(prog)
        else:
            seen[sig] = [prog]
            out.append(seen[sig])
    return out


def title_month(page: dict, programs: dict, lang: str, today: dt.date) -> tuple[str, int]:
    """Month of the first payment still to come, else of the last one (a
    pension page names the round's two months: "noviembre-diciembre")."""
    pays = []
    for pid in page["programs"]:
        if pid in programs:
            pays += payments(programs[pid])
    if not pays:
        return MONTHS[lang][today.month - 1], today.year
    coming = sorted((p for p in pays if last_day(p) >= today), key=first_day)
    p = coming[0] if coming else max(pays, key=last_day)
    d = first_day(p) if coming else last_day(p)
    label = p["label"]
    # A two-month round ("Bimestre noviembre-diciembre") names both months.
    m = re.search(r"([a-záéíóú]+-[a-záéíóú]+)", label.lower())
    month = m.group(1) if m and page.get("bimester") else MONTHS[lang][d.month - 1]
    return month, d.year


def date_range(page: dict, programs: dict, lang: str) -> tuple[str, str]:
    pays = [p for pid in page["programs"] if pid in programs for p in payments(programs[pid])]
    if not pays:
        return "", ""
    return month_year(lang, min(map(first_day, pays))), month_year(lang, max(map(last_day, pays)))


def page_html(page: dict, book: dict, programs: dict, countries: dict, today: dt.date) -> str:
    country = countries[page["country"]]
    lang = LANG[page["country"]]
    t = TEXT[lang]
    tz_today = today
    month, year = title_month(page, programs, lang, tz_today)
    first, last = date_range(page, programs, lang)
    title = page["title"].format(month=month, year=year)
    description = page["description"].format(first=first, last=last)
    url = f"{APP_URL}{page['slug']}/"
    sections = "\n".join(program_section(g, lang, tz_today) for g in groups(page, programs))
    others = [p for p in PAGES if p["slug"] != page["slug"]]
    same = [p for p in others if p["country"] == page["country"]]
    rest = [p for p in others if p["country"] != page["country"]]
    links = "".join(
        f'<li><a class="stack-link" href="../{e(p["slug"])}/" lang="{TEXT[LANG[p["country"]]]["html_lang"]}">'
        f'<strong>{e(p["h1"])}</strong><span>{e(p["link"])}</span></a></li>'
        for p in same + rest
    )
    play_img, play_alt = t["play_badge"]
    crumbs = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": t["home"], "item": APP_URL},
            {"@type": "ListItem", "position": 2, "name": page["h1"], "item": url},
        ],
    }
    agency = country.get("disclaimer_agency", "")
    return f"""<!doctype html>
<html lang="{t['html_lang']}" data-app="beneficios">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="theme-color" content="#f5f2ea" />
    <meta name="apple-itunes-app" content="app-id=6822545419" />
    <link rel="icon" type="image/png" href="{ICON}" />
    <link rel="apple-touch-icon" href="/beneficios/apple-touch-icon.png" />
    <title>{e(title)}</title>
    <meta name="description" content="{e(description)}" />
    <link rel="canonical" href="{url}" />
    <meta property="og:type" content="website" />
    <meta property="og:title" content="{e(title)}" />
    <meta property="og:description" content="{e(description)}" />
    <meta property="og:url" content="{url}" />
    <meta property="og:image" content="{APP_URL}og.jpg" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:card" content="summary_large_image" />
    <link rel="stylesheet" href="{FONTS_CSS}" />
    <link rel="stylesheet" href="{CSS}" />
    <script type="application/ld+json">{json.dumps(crumbs, ensure_ascii=False)}</script>
  </head>
  <body>
    <main>
      <section class="panel hero">
        <div class="panel-inner">
          <div class="nav-row">
            <a class="back-link" href="../">{e(t['home'])}</a>
            <a class="back-link" href="/">Sillapps</a>
          </div>
          <div class="masthead">
            <div>
              <p class="eyebrow">{e(country['name'])} · {e(t['home'])}</p>
              <h1 class="title">{e(page['h1'])}</h1>
            </div>
            <img class="app-mark" src="{ICON}" alt="" width="76" height="76" />
          </div>
          <p class="intro">{e(page['lead'])} {e(t['unofficial'])}</p>
          <div class="section-grid">
{sections}
            <section class="section bf-app" id="app">
              <h2>{e(t['app_title'])}</h2>
              <p>{e(t['app_text'])}</p>
              <div class="bf-badges">
                <a class="play-badge" href="{PLAY}"><img src="{play_img}" alt="{e(play_alt)}" width="646" height="250" /></a>
                <a class="play-badge" href="{APPSTORE}"><img src="/brand/badges/app-store-en.svg" alt="Download on the App Store" width="120" height="40" style="width:144px;margin:0" /></a>
              </div>
            </section>
            <section class="section" id="outros">
              <h2>{e(t['others'])}</h2>
              <ul class="stack">{links}</ul>
            </section>
          </div>
          <p class="note bf-disclaimer">{e(t['disclaimer'].format(agency=agency))}</p>
          <footer class="site-footer">
            <nav aria-label="{e(t['legal'])}">
              <a href="../privacy.html">{e(t['privacy'])}</a>
              <a href="/legal.html#{LEGAL_ANCHOR[lang]}">{e(t['legal'])}</a>
              <a href="mailto:contact@sillapps.com">contact@sillapps.com</a>
            </nav>
            <p>{e(t['footer'].format(year=today.year))}</p>
          </footer>
        </div>
      </section>
    </main>
  </body>
</html>
"""


# ---------------------------------------------------------------- blocks


def landing_block(indent: str) -> str:
    lines = []
    for code in ("BR", "MX", "ZA"):
        lang = LANG[code]
        pages = [p for p in PAGES if p["country"] == code]
        lines.append(f'{indent}<section class="section" lang="{TEXT[lang]["html_lang"]}">')
        lines.append(f'{indent}  <h2>{e(TEXT[lang]["list_title"])}</h2>')
        lines.append(f'{indent}  <ul class="stack">')
        for p in pages:
            lines.append(
                f'{indent}    <li><a class="stack-link" href="{p["slug"]}/"><strong>{e(p["h1"])}</strong>'
                f'<span>{e(p["link"])}</span></a></li>'
            )
        lines.append(f"{indent}  </ul>")
        lines.append(f"{indent}</section>")
    return "\n".join(lines)


def sitemap_block(lastmods: dict[str, str], indent: str) -> str:
    return "\n".join(
        f"{indent}<url>\n{indent}  <loc>{APP_URL}{p['slug']}/</loc>\n{indent}  <lastmod>{lastmods[p['slug']]}</lastmod>\n{indent}</url>"
        for p in PAGES
    )


def replace_block(text: str, block: str, path: Path) -> str:
    pattern = re.compile(r"(<!-- " + re.escape(START) + r" -->\n)(.*?)(^[ \t]*<!-- " + re.escape(END) + r" -->)", re.S | re.M)
    if not pattern.search(text):
        raise SystemExit(f"{path}: markers <!-- {START} --> / <!-- {END} --> not found")
    return pattern.sub(lambda m: m.group(1) + block + "\n" + m.group(3), text, count=1)


def marker_indent(text: str) -> str:
    m = re.search(r"^([ \t]*)<!-- " + re.escape(START) + " -->", text, re.M)
    return m.group(1) if m else ""


# ---------------------------------------------------------------- main


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--today", type=dt.date.fromisoformat, default=None)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    # The runner is on UTC: take Brazil's date (the main market), so a
    # payment day ends with the Brazilian day.
    today = args.today or (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).date()

    book = json.loads((HERE / "calendars.json").read_text(encoding="utf-8"))
    countries = {c["code"]: c for c in book["countries"]}
    programs = {p["id"]: p for c in book["countries"] for p in c["programs"]}
    slugs = [p["slug"] for p in PAGES]
    if len(set(slugs)) != len(slugs):
        raise SystemExit(f"duplicate slugs: {slugs}")

    outputs: dict[Path, str] = {}
    lastmods: dict[str, str] = {}
    for page in PAGES:
        path = HERE / page["slug"] / "index.html"
        outputs[path] = page_html(page, book, programs, countries, today)
        old = path.read_text(encoding="utf-8") if path.exists() else None
        lastmods[page["slug"]] = None if old != outputs[path] else ""
    # lastmod: today for a page that changes now, else the date already in the sitemap.
    sitemap = SITE / "sitemap.xml"
    smap = sitemap.read_text(encoding="utf-8")
    for page in PAGES:
        if lastmods[page["slug"]] is None:
            lastmods[page["slug"]] = today.isoformat()
        else:
            m = re.search(re.escape(f"{APP_URL}{page['slug']}/") + r"</loc>\s*<lastmod>([\d-]+)</lastmod>", smap)
            lastmods[page["slug"]] = m.group(1) if m else today.isoformat()

    landing = HERE / "index.html"
    text = landing.read_text(encoding="utf-8")
    outputs[landing] = replace_block(text, landing_block(marker_indent(text)), landing)
    outputs[sitemap] = replace_block(smap, sitemap_block(lastmods, marker_indent(smap)), sitemap)

    changed = [p for p, c in outputs.items() if not p.exists() or p.read_text(encoding="utf-8") != c]
    if args.check:
        for p in changed:
            print(f"would change: {p.relative_to(SITE)}")
        return 1 if changed else 0
    for p in changed:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(outputs[p], encoding="utf-8")
        print(f"wrote {p.relative_to(SITE)}")
    listed = {pid for p in PAGES for pid in p["programs"]}
    for pid in programs:
        if pid not in listed:
            print(f"warning: program {pid} of calendars.json is on no page (add it to PAGES in beneficios/build_pages.py)")
    print(f"{len(PAGES)} calendar pages, {len(changed)} file(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
