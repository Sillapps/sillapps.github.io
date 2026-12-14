#!/usr/bin/env python3
"""Fuel price pages of Pompada on sillapps.com, rebuilt from the public sources.

Pages (in the country's language):
    fuel-alert/turkiye/                 81 provinces, today's prices (Turkish)
    fuel-alert/turkiye/<il>/            one province: sign, distributors
    fuel-alert/thailand/                Bangkok, and every province (Thai)
    fuel-alert/thailand/<province>/     one province: sign, districts
    fuel-alert/malaysia/                this week's and next week's prices (Malay)

Sources and rules are the app's (sillapps-fuel-asia, docs/data_sources.md):
    - Türkiye: EPDK web services. A province's price is the median of the
      latest prices its distributors declared (rows within 10 days of the
      newest, values more than 8 % from the median left out). Tomorrow's
      price is shown once a majority of distributors declared it. LPG:
      median of the companies' autogas prices; İstanbul has no list, so the
      national LPG bulletin is shown there and says so.
    - Thailand: PTT OR (Bangkok, and every district of the other
      provinces, median per fuel) and Bangchak (tomorrow's change, the same
      amount everywhere). Bangkok falls back to Bangchak when PTT fails.
    - Malaysia: data.gov.my `fuelprice` (weekly, Ministry of Finance).
The pages never predict a price: they only show declared or published ones.

A source that fails leaves the existing page untouched (never a page with
missing prices). The script also rewrites the generated blocks between
"fuel-alert:pages:start" and "fuel-alert:pages:end" in sitemap.xml and
fuel-alert/index.html. Edit this script, not the generated HTML. Slugs are
permanent: published URLs must never change.

Run from the site root (Python 3.9+, standard library only):
    python3 fuel-alert/build_pages.py            all three countries
    python3 fuel-alert/build_pages.py tr th      some of them
Exit status 1 when a whole country could not be read and its pages are
older than 36 hours (8 days for Malaysia's weekly prices): GitHub then mails
the owner. What could be built is written in any case.
Tests: python3 -m unittest fuel-alert/test_build_pages.py
"""

from __future__ import annotations

import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent  # fuel-alert/
SITE = HERE.parent
BASE_URL = "https://sillapps.com"
APP_PATH = "/fuel-alert/"
CSS = ["/fonts/fonts.css?v=20261026-1", "/styles.css?v=20261026-1", "/fuel-alert/prices.css?v=20261214-3"]
START, END = "fuel-alert:pages:start", "fuel-alert:pages:end"
PLAY = "https://play.google.com/store/apps/details?id=com.sillapps.fuelalert&referrer=utm_source%3Dsillapps.com%26utm_medium%3D{medium}"
UA = "Mozilla/5.0 (compatible; sillapps.com fuel price pages)"

TR_TZ, TH_TZ, MY_TZ = ZoneInfo("Europe/Istanbul"), ZoneInfo("Asia/Bangkok"), ZoneInfo("Asia/Kuala_Lumpur")

# --------------------------------------------------------------------------
# Regions (same lists as lib/src/prices/domain/regions.dart in the app)

TR_PROVINCES = [
    (1, "Adana"), (2, "Adıyaman"), (3, "Afyonkarahisar"), (4, "Ağrı"), (5, "Amasya"), (6, "Ankara"),
    (7, "Antalya"), (8, "Artvin"), (9, "Aydın"), (10, "Balıkesir"), (11, "Bilecik"), (12, "Bingöl"),
    (13, "Bitlis"), (14, "Bolu"), (15, "Burdur"), (16, "Bursa"), (17, "Çanakkale"), (18, "Çankırı"),
    (19, "Çorum"), (20, "Denizli"), (21, "Diyarbakır"), (22, "Edirne"), (23, "Elazığ"), (24, "Erzincan"),
    (25, "Erzurum"), (26, "Eskişehir"), (27, "Gaziantep"), (28, "Giresun"), (29, "Gümüşhane"), (30, "Hakkari"),
    (31, "Hatay"), (32, "Isparta"), (33, "Mersin"), (35, "İzmir"), (36, "Kars"), (37, "Kastamonu"),
    (38, "Kayseri"), (39, "Kırklareli"), (40, "Kırşehir"), (41, "Kocaeli"), (42, "Konya"), (43, "Kütahya"),
    (44, "Malatya"), (45, "Manisa"), (46, "Kahramanmaraş"), (47, "Mardin"), (48, "Muğla"), (49, "Muş"),
    (50, "Nevşehir"), (51, "Niğde"), (52, "Ordu"), (53, "Rize"), (54, "Sakarya"), (55, "Samsun"),
    (56, "Siirt"), (57, "Sinop"), (58, "Sivas"), (59, "Tekirdağ"), (60, "Tokat"), (61, "Trabzon"),
    (62, "Tunceli"), (63, "Şanlıurfa"), (64, "Uşak"), (65, "Van"), (66, "Yozgat"), (67, "Zonguldak"),
    (68, "Aksaray"), (69, "Bayburt"), (70, "Karaman"), (71, "Kırıkkale"), (72, "Batman"), (73, "Şırnak"),
    (74, "Bartın"), (75, "Ardahan"), (76, "Iğdır"), (77, "Yalova"), (78, "Karabük"), (79, "Kilis"),
    (80, "Osmaniye"), (81, "Düzce"), (341, "İstanbul Anadolu"), (342, "İstanbul Avrupa"),
]

TH_PROVINCES = [
    ("กระบี่", "Krabi"), ("กาญจนบุรี", "Kanchanaburi"), ("กาฬสินธุ์", "Kalasin"),
    ("กำแพงเพชร", "Kamphaeng Phet"), ("ขอนแก่น", "Khon Kaen"), ("จันทบุรี", "Chanthaburi"),
    ("ฉะเชิงเทรา", "Chachoengsao"), ("ชลบุรี", "Chonburi"), ("ชัยนาท", "Chai Nat"), ("ชัยภูมิ", "Chaiyaphum"),
    ("ชุมพร", "Chumphon"), ("เชียงราย", "Chiang Rai"), ("เชียงใหม่", "Chiang Mai"), ("ตรัง", "Trang"),
    ("ตราด", "Trat"), ("ตาก", "Tak"), ("นครนายก", "Nakhon Nayok"), ("นครปฐม", "Nakhon Pathom"),
    ("นครพนม", "Nakhon Phanom"), ("นครราชสีมา", "Nakhon Ratchasima"), ("นครศรีธรรมราช", "Nakhon Si Thammarat"),
    ("นครสวรรค์", "Nakhon Sawan"), ("นนทบุรี", "Nonthaburi"), ("นราธิวาส", "Narathiwat"), ("น่าน", "Nan"),
    ("บึงกาฬ", "Bueng Kan"), ("บุรีรัมย์", "Buriram"), ("ปทุมธานี", "Pathum Thani"),
    ("ประจวบคีรีขันธ์", "Prachuap Khiri Khan"), ("ปราจีนบุรี", "Prachinburi"), ("ปัตตานี", "Pattani"),
    ("พระนครศรีอยุธยา", "Ayutthaya"), ("พะเยา", "Phayao"), ("พังงา", "Phang Nga"), ("พัทลุง", "Phatthalung"),
    ("พิจิตร", "Phichit"), ("พิษณุโลก", "Phitsanulok"), ("เพชรบุรี", "Phetchaburi"),
    ("เพชรบูรณ์", "Phetchabun"), ("แพร่", "Phrae"), ("ภูเก็ต", "Phuket"), ("มหาสารคาม", "Maha Sarakham"),
    ("มุกดาหาร", "Mukdahan"), ("แม่ฮ่องสอน", "Mae Hong Son"), ("ยโสธร", "Yasothon"), ("ยะลา", "Yala"),
    ("ร้อยเอ็ด", "Roi Et"), ("ระนอง", "Ranong"), ("ระยอง", "Rayong"), ("ราชบุรี", "Ratchaburi"),
    ("ลพบุรี", "Lopburi"), ("ลำปาง", "Lampang"), ("ลำพูน", "Lamphun"), ("เลย", "Loei"),
    ("ศรีสะเกษ", "Sisaket"), ("สกลนคร", "Sakon Nakhon"), ("สงขลา", "Songkhla"), ("สตูล", "Satun"),
    ("สมุทรปราการ", "Samut Prakan"), ("สมุทรสงคราม", "Samut Songkhram"), ("สมุทรสาคร", "Samut Sakhon"),
    ("สระแก้ว", "Sa Kaeo"), ("สระบุรี", "Saraburi"), ("สิงห์บุรี", "Sing Buri"), ("สุโขทัย", "Sukhothai"),
    ("สุพรรณบุรี", "Suphan Buri"), ("สุราษฎร์ธานี", "Surat Thani"), ("สุรินทร์", "Surin"),
    ("หนองคาย", "Nong Khai"), ("หนองบัวลำภู", "Nong Bua Lam Phu"), ("อ่างทอง", "Ang Thong"),
    ("อำนาจเจริญ", "Amnat Charoen"), ("อุดรธานี", "Udon Thani"), ("อุตรดิตถ์", "Uttaradit"),
    ("อุทัยธานี", "Uthai Thani"), ("อุบลราชธานี", "Ubon Ratchathani"),
]

_TR_ORDER = "aâbcçdefgğhıiîjklmnoöprsştuûüvyz"


def tr_lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def tr_key(s: str) -> list[int]:
    return [_TR_ORDER.index(c) if c in _TR_ORDER else 100 + ord(c) for c in tr_lower(s)]


def th_key(s: str) -> str:
    """Thai dictionary order: a leading vowel (เ แ โ ใ ไ) sorts after its consonant."""
    return s[1] + s[0] + s[2:] if len(s) > 1 and s[0] in "เแโใไ" else s


def slug(name: str) -> str:
    s = tr_lower(name)
    for a, b in zip("çğıöşüâîû", "cgiosuaiu"):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


# --------------------------------------------------------------------------
# Numbers and dates

def median(values: list[float]) -> float:
    return statistics.median(values)


def without_outliers(values: list[float], tolerance: float = 0.08) -> list[float]:
    """Values within [tolerance] of the median (the app's withoutOutliers)."""
    if len(values) < 3:
        return list(values)
    m = median(values)
    kept = [v for v in values if abs(v - m) <= m * tolerance]
    return kept or list(values)


def r2(x: float) -> float:
    return round(x + 1e-9, 2)


def num_tr(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def num_dot(x: float) -> str:
    return f"{x:.2f}"


def signed(x: float, fmt) -> str:
    return ("+" if x > 0 else "−") + fmt(abs(x))


TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
TH_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
MY_MONTHS = ["Januari", "Februari", "Mac", "April", "Mei", "Jun", "Julai", "Ogos", "September", "Oktober", "November", "Disember"]


def date_tr(d: dt.date) -> str:
    return f"{d.day} {TR_MONTHS[d.month - 1]} {d.year}"


def date_th(d: dt.date) -> str:
    return f"{d.day} {TH_MONTHS[d.month - 1]} {d.year + 543}"


def date_my(d: dt.date) -> str:
    return f"{d.day} {MY_MONTHS[d.month - 1]} {d.year}"


# --------------------------------------------------------------------------
# HTTP

def fetch(url: str, data: bytes | None = None, headers: dict | None = None, method: str | None = None,
          timeout: int = 60, tries: int = 3) -> bytes:
    h = {"User-Agent": UA, "Accept-Encoding": "identity"}
    h.update(headers or {})
    last: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as res:
                return res.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
            last = e
            time.sleep(10 * (i + 1))
    raise RuntimeError(f"{url}: {last}")


# --------------------------------------------------------------------------
# Türkiye: EPDK

EPDK = "https://lisansws.epdk.gov.tr/services/{s}.{s}HttpSoap11Endpoint"
EPDK_REST = "https://apigateway.epdk.gov.tr/lpgBayiSatisFiyatBultenGunluk/"
BENZIN, MOTORIN, OTOGAZ = "Kurşunsuz Benzin 95 Oktan", "Motorin", "Otogaz"


def epdk(service: str, sorgu: int, params: list[str]) -> str:
    p = "".join(f"<parametreler>{html.escape(v)}</parametreler>" for v in params)
    body = ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            'xmlns:gen="http://genel.service.ws.epvys.g222.tubitak.gov.tr/"><soapenv:Body><gen:genelSorgu>'
            f"<sorguNo>{sorgu}</sorguNo>{p}</gen:genelSorgu></soapenv:Body></soapenv:Envelope>")
    raw = fetch(EPDK.format(s=service), body.encode(), {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": '"genelSorgu"'})
    return raw.decode("utf-8")


def epdk_inner(soap: str) -> ET.Element:
    outer = ET.fromstring(soap)
    for e in outer.iter():
        if e.tag.endswith("faultstring"):
            raise ValueError(f"EPDK fault: {e.text}")
    for e in outer.iter():
        if e.tag.split("}")[-1] == "return":
            return ET.fromstring((e.text or "").strip())
    raise ValueError("EPDK: no <return>")


def text(e: ET.Element, name: str) -> str:
    c = e.find(name)
    return (c.text or "").strip() if c is not None else ""


def to_float(s: str) -> float | None:
    try:
        v = float(s.replace(",", "."))
    except ValueError:
        return None
    return v if v > 0 else None


def parse_tr_rows(soap: str) -> list[tuple[dt.date, str, str, float]]:
    """sorguNo 72: (date, fuel, distributor, price) per distributor's latest declaration."""
    out = []
    for e in epdk_inner(soap).iter("PetrolPiyasasiIllereGoreAkaryakitFiyatlari"):
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", text(e, "Tarih"))
        price = to_float(text(e, "Fiyat"))
        if m and price:
            out.append((dt.date(int(m[1]), int(m[2]), int(m[3])), text(e, "YakitTipi"), text(e, "FirmaMarkasi"), price))
    return out


def parse_lpg_rows(soap: str) -> list[tuple[str, str, float]]:
    """sorguNo 54: (product, company, price)."""
    out = []
    for r in epdk_inner(soap).iter("Row"):
        price = to_float(text(r, "c3"))
        if price:
            out.append((text(r, "c1"), text(r, "c2"), price))
    return out


def short_company(legal: str) -> str:
    s = legal.replace("&amp;", "&").strip()
    m = re.search(r"\s+(PETROL|AKARYAKIT|DAĞITIM|DAGITIM|GAZ DAĞITIM|LPG|SANAYİ|SANAYI|TİCARET|TICARET|ANONİM|ANONIM|"
                  r"A\.Ş\.|LİMİTED|LTD|ÜRÜNLERİ|PETROLCÜLÜK|DEPOLAMA|ENDÜSTRİ|TAŞIMACILIK|VE)(?=\s|$).*$", s)
    if m and m.start() > 0:
        s = s[:m.start()]
    return s.strip()


def summarize_tr(rows, fuel: str, today: dt.date) -> dict | None:
    """Today's median, range, distributors, and tomorrow's price once a majority declared it."""
    rows = [r for r in rows if r[1] == fuel]
    if not rows:
        return None
    newest = max(r[0] for r in rows)
    active = [r for r in rows if r[0] >= newest - dt.timedelta(days=10)]
    current = [r for r in active if r[0] <= today]
    future = [r for r in active if r[0] > today]
    if not current:
        return None
    prices = without_outliers([r[3] for r in current])
    kept = sorted((r for r in current if r[3] in prices), key=lambda r: (r[3], r[2]))
    firms = {r[2] for r in active}
    tomorrow = None
    if future and len({r[2] for r in future}) * 2 >= len(firms):
        tomorrow = r2(median(without_outliers([r[3] for r in future])))
    return {
        "price": r2(median(prices)), "low": min(prices), "high": max(prices),
        "since": max(r[0] for r in kept), "tomorrow": tomorrow,
        "sellers": {r[2]: r[3] for r in kept}, "count": len(kept),
    }


def summarize_lpg(rows) -> dict | None:
    otogaz = [r for r in rows if r[0] == OTOGAZ]
    if not otogaz:
        return None
    prices = without_outliers([r[2] for r in otogaz])
    return {"price": r2(median(prices)), "low": min(prices), "high": max(prices), "count": len(prices), "national": False}


def lpg_national(day: dt.date) -> dict | None:
    body = json.dumps({"raporTarihi": day.strftime("%d.%m.%Y")}).encode()
    data = json.loads(fetch(EPDK_REST, body, {"Content-Type": "application/json"}, method="GET", tries=1))
    for row in data.get("data") or []:
        if row.get("Yakıt") == OTOGAZ and row.get("Fiyat"):
            return {"price": r2(float(row["Fiyat"])), "national": True}
    return None


def load_tr(now: dt.datetime) -> dict:
    """Province code → data, or an exception per failed province."""
    today = now.date()

    def one(code: int):
        rows = parse_tr_rows(epdk("bildirimPetrolAkaryakitFiyatlari", 72, [str(code)]))
        lpg = None
        if code not in (341, 342):
            lpg = summarize_lpg(parse_lpg_rows(epdk("bildirimLPGTarife", 54, [today.strftime("%d/%m/%Y"), str(code)])))
        b, m = summarize_tr(rows, BENZIN, today), summarize_tr(rows, MOTORIN, today)
        if not b or not m:
            raise ValueError(f"EPDK {code}: no benzin or motorin")
        return {"benzin": b, "motorin": m, "lpg": lpg}

    out: dict = {}
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(one, code): code for code, _ in TR_PROVINCES}
        for f in cf.as_completed(futures):
            try:
                out[futures[f]] = f.result()
            except Exception as e:  # noqa: BLE001 (one province, logged)
                out[futures[f]] = e
    national = None
    for day in (today, today - dt.timedelta(days=1)):  # today's bulletin comes out during the day
        try:
            national = lpg_national(day)
        except Exception as e:  # noqa: BLE001 (throttled gateway: HTTP 429)
            print(f"tr: national LPG bulletin {day}: {e}", file=sys.stderr)
            time.sleep(20)
        if national:
            break
    if not national:
        # Last resort: the median of the provinces' LPG prices, labelled as such.
        lpgs = [d["lpg"]["price"] for d in out.values() if isinstance(d, dict) and d.get("lpg")]
        national = {"price": r2(median(lpgs)), "national": "median"} if lpgs else None
    for code in (341, 342):
        if isinstance(out.get(code), dict):
            out[code]["lpg"] = national
    return out


# --------------------------------------------------------------------------
# Thailand: PTT OR and Bangchak

PTT = "https://orapiweb.pttor.com/oilservice/OilPrice.asmx"
BANGCHAK = "https://oil-price.bangchak.co.th/ApiOilPrice2/th"
# (key, Thai label, PTT product, Bangchak test)
TH_FUELS = [
    ("g95", "แก๊สโซฮอล์ 95", "เบนซินแก๊สโซฮอล์ 95"),
    ("g91", "แก๊สโซฮอล์ 91", "เบนซินแก๊สโซฮอล์ 91"),
    ("e20", "แก๊สโซฮอล์ E20", "เบนซินแก๊สโซฮอล์ E20"),
    ("e85", "แก๊สโซฮอล์ E85", "เบนซินแก๊สโซฮอล์ E85"),
    ("b7", "ดีเซล B7", "ดีเซล"),
    ("b20", "ดีเซล B20", "ดีเซล B20"),
    ("dp", "ดีเซลพรีเมียม", "Super Power Diesel"),
    ("bz", "เบนซิน 95", "เบนซิน"),
]
TH_LABEL = {k: label for k, label, _ in TH_FUELS}
PTT_FUEL = {p: k for k, _, p in TH_FUELS}


def bangchak_fuel(name: str) -> str | None:
    n = name.strip()
    if "98" in n:
        return None
    for needle, key in (("E85", "e85"), ("E20", "e20"), ("แก๊สโซฮอล์ 91", "g91"), ("แก๊สโซฮอล์ 95", "g95"), ("B20", "b20")):
        if needle in n:
            return key
    if "ดีเซล" in n:
        return "dp" if "พรีเมียม" in n else "b7"
    return None


def ptt(action: str, params: dict) -> str:
    # PTT's parser is line-based: one element per line or "Missing parameters".
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">', "<soap:Body>",
             f'<{action} xmlns="http://www.pttor.com">',
             *[f"<{k}>{html.escape(v)}</{k}>" for k, v in params.items()],
             f"</{action}>", "</soap:Body>", "</soap:Envelope>", ""]
    raw = fetch(PTT, "\n".join(lines).encode(), {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"http://www.pttor.com/{action}"'})
    return raw.decode("utf-8")


def ptt_inner(soap: str) -> ET.Element | None:
    for e in ET.fromstring(soap).iter():
        if e.tag.endswith("Result"):
            t = (e.text or "").strip()
            if not t:
                return None
            if not t.startswith("<"):
                raise ValueError(f"PTT: {t[:80]}")
            return ET.fromstring(t)
    raise ValueError("PTT: no result")


def ptt_date(s: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(s.strip())
    except ValueError:
        return None


def parse_ptt_current(soap: str) -> tuple[dict[str, float], dt.datetime | None]:
    inner = ptt_inner(soap)
    prices, when = {}, None
    for f in ([] if inner is None else inner.iter("FUEL")):
        key, price = PTT_FUEL.get(text(f, "PRODUCT")), to_float(text(f, "PRICE"))
        if key and price:
            prices[key] = price
            when = ptt_date(text(f, "PRICE_DATE")) or when
    return prices, when


def parse_ptt_provincial(soap: str) -> tuple[dict[str, dict[str, float]], dt.datetime | None]:
    """District → fuel → price."""
    inner = ptt_inner(soap)
    out: dict[str, dict[str, float]] = {}
    when = None
    for f in ([] if inner is None else inner.iter("FUEL_PROVINCIAL")):
        key, price, place = PTT_FUEL.get(text(f, "PRODUCT")), to_float(text(f, "PRICE")), text(f, "LOCATION")
        if key and price and place:
            out.setdefault(place, {})[key] = price
            when = ptt_date(text(f, "PRICE_DATE")) or when
    return out, when


def parse_bangchak(raw: bytes) -> dict:
    """Today's and tomorrow's Bangkok prices by fuel (Bangchak's own board)."""
    data = json.loads(raw)
    board = data[0] if isinstance(data, list) else data
    items = board.get("OilList")
    if isinstance(items, str):
        items = json.loads(items)
    today, tomorrow = {}, {}
    for it in items or []:
        key = bangchak_fuel(it.get("OilName", ""))
        t, n = to_float(str(it.get("PriceToday", ""))), to_float(str(it.get("PriceTomorrow", "")))
        if key and t and key not in today:
            today[key] = t
            if n:
                tomorrow[key] = n
    return {"today": today, "tomorrow": tomorrow}


def load_th(now: dt.datetime) -> dict:
    out: dict = {}
    try:
        out["bangchak"] = parse_bangchak(fetch(BANGCHAK))
    except Exception as e:  # noqa: BLE001
        out["bangchak"] = e
    try:
        prices, when = parse_ptt_current(ptt("CurrentOilPrice", {"Language": "TH"}))
        if not prices:
            raise ValueError("PTT: empty Bangkok prices")
        out["bkk"] = {"prices": prices, "when": when, "source": "ptt"}
    except Exception as e:  # noqa: BLE001
        bc = out["bangchak"]
        out["bkk"] = {"prices": bc["today"], "when": None, "source": "bangchak"} if isinstance(bc, dict) and bc["today"] else e

    def one(name: str):
        districts, when = parse_ptt_provincial(ptt("CurrentOilPriceProvincial", {"Language": "TH", "Province": name}))
        if not districts:
            raise ValueError(f"PTT {name}: no district")
        return {"districts": districts, "when": when}

    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(one, th): th for th, _ in TH_PROVINCES}
        for f in cf.as_completed(futures):
            try:
                out[futures[f]] = f.result()
            except Exception as e:  # noqa: BLE001
                out[futures[f]] = e
    return out


def th_changes(bangchak) -> dict[str, float]:
    """Announced change per fuel (Bangchak's tomorrow minus its today), non-zero only."""
    if not isinstance(bangchak, dict):
        return {}
    out = {}
    for k, t in bangchak["today"].items():
        n = bangchak["tomorrow"].get(k)
        if n is not None and abs(n - t) >= 0.005:
            out[k] = r2(n - t)
    return out


# --------------------------------------------------------------------------
# Malaysia: data.gov.my

DATAGOVMY = "https://api.data.gov.my/data-catalogue/?id=fuelprice&filter=level@series_type&sort=-date&limit=12"
MY_FUELS = [("ron95", "RON95 tanpa subsidi"), ("ron95_budi95", "RON95 BUDI95"), ("ron97", "RON97"),
            ("diesel", "Diesel"), ("diesel_eastmsia", "Diesel Sabah, Sarawak dan Labuan")]


def load_my(now: dt.datetime) -> list[dict]:
    rows = [r for r in json.loads(fetch(DATAGOVMY)) if r.get("series_type") == "level"]
    weeks = []
    for r in rows:
        d = dt.date.fromisoformat(r["date"][:10])
        weeks.append({"date": d, **{k: float(r[k]) for k, _ in MY_FUELS if r.get(k) not in (None, "")}})
    if not weeks:
        raise ValueError("data.gov.my: no weekly row")
    return sorted(weeks, key=lambda w: w["date"], reverse=True)


# --------------------------------------------------------------------------
# HTML

def esc(s) -> str:
    return html.escape(str(s), quote=True)


def digits(value: str) -> str:
    """Seven-segment digits over unlit "8"s, like the app's sign."""
    ghost = re.sub(r"\d", "8", value)
    return f'<span class="seg" aria-hidden="true"><span class="seg-off">{ghost}</span><span class="seg-on">{value}</span></span>'


def sign(title: str, unit: str, rows: list[tuple[str, float, str]], caption_extra: str = "") -> str:
    """rows: (fuel label, price, note html)."""
    def row(label: str, price: float, note: str) -> str:
        small = "<small>" + note + "</small>" if note else ""
        return (f'<tr><th scope="row">{esc(label)}{small}</th>'
                f'<td><span class="sr-only">{esc(num_dot(price))}</span>{digits(num_dot(price))}</td></tr>')

    body = "".join(row(*r) for r in rows)
    return (f'<div class="sign-wrap"><table class="price-sign"><caption><span class="sign-head"><span>{esc(title)}</span><span class="unit">{esc(unit)}</span></span>{caption_extra}</caption>'
            f"<tbody>{body}</tbody></table></div>")


FOOTER_LINKS = {"tr": ("Gizlilik", "Yasal bilgiler"), "th": ("ความเป็นส่วนตัว", "ข้อมูลทางกฎหมาย"),
                "ms": ("Privasi", "Notis undang-undang")}


def page(*, lang: str, path: str, title: str, description: str, eyebrow: str, h1: str, back: tuple[str, str],
         body: str, footer: str, og_locale: str) -> str:
    url = BASE_URL + path
    links = "\n".join(f'    <link rel="stylesheet" href="{c}" />' for c in CSS)
    return f"""<!doctype html>
<html lang="{lang}" data-app="fuel-alert">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="theme-color" content="#ece9e4" />
    <link rel="icon" type="image/png" href="/fuel-alert/icon-192.png" />
    <link rel="apple-touch-icon" href="/fuel-alert/icon-192.png" />
    <title>{esc(title)}</title>
    <meta name="description" content="{esc(description)}" />
    <link rel="canonical" href="{url}" />
    <meta property="og:type" content="website" />
    <meta property="og:site_name" content="Sillapps" />
    <meta property="og:locale" content="{og_locale}" />
    <meta property="og:title" content="{esc(title)}" />
    <meta property="og:description" content="{esc(description)}" />
    <meta property="og:url" content="{url}" />
    <meta property="og:image" content="{BASE_URL}/fuel-alert/og.jpg" />
    <meta property="og:image:width" content="1200" />
    <meta property="og:image:height" content="630" />
    <meta name="twitter:card" content="summary_large_image" />
{links}
  </head>
  <body>
    <main>
      <section class="panel hero">
        <div class="panel-inner">
          <div class="nav-row">
            <a class="back-link" href="{back[0]}">{esc(back[1])}</a>
          </div>
          <div class="masthead">
            <div>
              <p class="eyebrow">{eyebrow}</p>
              <h1 class="title">{esc(h1)}</h1>
            </div>
            <img class="app-mark" src="/fuel-alert/icon-192.png" alt="" width="76" height="76" />
          </div>
{body}
          <footer class="site-footer">
            <p>{footer}</p>
            <p><a href="/fuel-alert/privacy.html">{FOOTER_LINKS[lang][0]}</a> · <a href="/legal.html">{FOOTER_LINKS[lang][1]}</a> · © {dt.date.today().year} Sillapps. Google Play is a trademark of Google LLC.</p>
          </footer>
        </div>
      </section>
    </main>
  </body>
</html>
"""


def app_box(heading: str, text_html: str, medium: str) -> str:
    return f"""          <section class="section app-box">
            <h2>{esc(heading)}</h2>
            <p>{text_html}</p>
            <a class="play-badge" href="{esc(PLAY.format(medium=medium))}">
              <img src="/brand/badges/google-play-en.png" alt="Get it on Google Play" width="646" height="250" loading="lazy" />
            </a>
          </section>
"""


def place_list(heading: str, items: list[tuple[str, str]], current: str = "") -> str:
    cur = ' aria-current="page"'
    lis = "".join(
        f'<li><a href="{href}"{cur if href == current else ""}>{esc(name)}</a></li>'
        for name, href in items)
    return f'          <section class="section"><h2>{esc(heading)}</h2><ul class="place-list">{lis}</ul></section>\n'


# --------------------------------------------------------------------------
# Türkiye pages

TR_NAMES = {code: name for code, name in TR_PROVINCES}
TR_SORTED = sorted(TR_PROVINCES, key=lambda p: tr_key(p[1]))
TR_DIR = "turkiye"


def tr_href(code: int) -> str:
    return f"{APP_PATH}{TR_DIR}/{slug(TR_NAMES[code])}/"


def tr_note(q: dict) -> str:
    t = q.get("tomorrow")
    if t is None or abs(t - q["price"]) < 0.005:
        return ""
    d = t - q["price"]
    cls = "up" if d > 0 else "down"
    arrow = "▲" if d > 0 else "▼"
    return f'<span class="{cls}">Yarın {num_tr(t)} · {arrow} {num_tr(abs(d))}</span>'


TR_LPG_LABEL = {True: "Türkiye ortalaması", "median": "80 ilin ortancası"}
TR_FOOTER = ("Pompada bağımsız bir uygulamadır: EPDK'ya, bir kamu kurumuna veya bir akaryakıt dağıtıcısına bağlı değildir. "
             "Fiyatlar bilgi amaçlıdır; istasyondaki fiyat biraz farklı olabilir.")
TR_APP = ("Pompada'da 81 ilin fiyatları ve yarınki fiyat ücretsiz. Pro ile zam veya indirim bildirildiği anda haber alırsınız, "
          "fiyat panosu ana ekranınızda durur. Hesap yok, konum izni yok.")


def tr_province_page(code: int, d: dict, today: dt.date) -> str:
    name = TR_NAMES[code]
    b, m, lpg = d["benzin"], d["motorin"], d["lpg"]
    rows = [("Benzin (95)", b["price"], tr_note(b)), ("Motorin", m["price"], tr_note(m))]
    if lpg:
        rows.append(("LPG (otogaz)", lpg["price"], f"<span>{TR_LPG_LABEL[lpg['national']]}</span>" if lpg.get("national") else ""))
    announced = [label for label, q in (("benzin", b), ("motorin", m)) if tr_note(q)]
    if announced:
        tomorrow = "Yarın için yeni fiyat bildirildi: " + ", ".join(
            f"{label} {num_tr(q['tomorrow'])} TL" for label, q in (("benzin", b), ("motorin", m)) if tr_note(q)) + "."
    else:
        tomorrow = "Yarın için henüz yeni fiyat bildirilmedi."
    sellers = sorted(set(b["sellers"]) | set(m["sellers"]),
                     key=lambda f: (m["sellers"].get(f, 1e9), b["sellers"].get(f, 1e9), f))
    def cell(q: dict, f: str) -> str:
        return num_tr(q["sellers"][f]) if f in q["sellers"] else "-"

    trs = "".join(f"<tr><td>{esc(f)}</td><td>{cell(b, f)}</td><td>{cell(m, f)}</td></tr>" for f in sellers)
    cheapest = min(m["sellers"], key=m["sellers"].get)
    lpg_text = ""
    if lpg and lpg.get("national") == "median":
        lpg_text = f" EPDK bu il için LPG listesi yayımlamıyor: {num_tr(lpg['price'])} TL, 80 ilin LPG fiyatlarının ortancasıdır."
    elif lpg and lpg.get("national"):
        lpg_text = f" EPDK bu il için LPG listesi yayımlamıyor: {num_tr(lpg['price'])} TL, EPDK'nın günlük LPG bülteninde Türkiye ortalamasıdır."
    elif lpg:
        lpg_text = f" LPG (otogaz) {num_tr(lpg['price'])} TL, {lpg['count']} şirketin fiyatlarının ortancası."
    since = max(b["since"], m["since"])
    body = f"""          <p class="intro">
            Bugün {esc(name)} için benzin <strong>{num_tr(b['price'])} TL</strong>, motorin <strong>{num_tr(m['price'])} TL</strong>{f", LPG <strong>{num_tr(lpg['price'])} TL</strong>" if lpg else ""}. {esc(tomorrow)}
          </p>
          {sign(name, "TL/L", rows)}
          <p class="sign-facts">{b['count']} dağıtıcı · motorin {num_tr(m['low'])} ile {num_tr(m['high'])} TL arası · en ucuz motorin: {esc(cheapest)}</p>
          <div class="section-grid">
{app_box("Zam gelmeden haberiniz olsun", esc(TR_APP), "tr-" + slug(name))}
          <section class="section">
            <h2>Dağıtıcılara göre fiyatlar</h2>
            <div class="table-scroll"><table class="data-table price-table">
              <thead><tr><th scope="col">Dağıtıcı</th><th scope="col">Benzin</th><th scope="col">Motorin</th></tr></thead>
              <tbody>{trs}</tbody>
            </table></div>
            <p class="table-note">TL/litre, EPDK'ya bildirilen son fiyatlar, motorine göre sıralı.</p>
          </section>
          <section class="section">
            <h2>Fiyatlar nereden geliyor?</h2>
            <p>Kaynak: EPDK web servisleri (İllere Göre Akaryakıt Bayi Fiyatları ve İllere Göre LPG Fiyatları), son bildirim {esc(date_tr(since))}. İl fiyatı, dağıtıcıların bildirdiği son fiyatların ortancasıdır; ortancadan %8'den fazla sapan değerler hesaba katılmaz.{esc(lpg_text)} Pompada zam tahmini yapmaz, yalnızca bildirilen fiyatları gösterir.</p>
          </section>
{place_list("Diğer iller", [(n, tr_href(c)) for c, n in TR_SORTED], tr_href(code))}          </div>
"""
    lpg_desc = f", LPG {num_tr(lpg['price'])} TL" if lpg else ""
    return page(
        lang="tr", path=tr_href(code), og_locale="tr_TR",
        title=f"{name} akaryakıt fiyatları: benzin, motorin, LPG · Pompada",
        description=(f"{date_tr(today)}: {name} için benzin {num_tr(b['price'])} TL, motorin {num_tr(m['price'])} TL{lpg_desc}. "
                     f"{b['count']} dağıtıcının EPDK'ya bildirdiği fiyatlar, en ucuz dağıtıcı ve yarınki fiyat."),
        eyebrow=f"{esc(date_tr(today))} · EPDK verileri", h1=f"{name} akaryakıt fiyatları",
        back=(f"{APP_PATH}{TR_DIR}/", "Tüm iller"), body=body, footer=esc(TR_FOOTER))


def tr_index_page(data: dict, today: dt.date) -> str:
    rows = []
    for code, name in TR_SORTED:
        d = data.get(code)
        if not isinstance(d, dict):
            continue
        lpg = d["lpg"]
        rows.append(f'<tr><td><a href="{tr_href(code)}">{esc(name)}</a></td><td>{num_tr(d["benzin"]["price"])}</td>'
                    f'<td>{num_tr(d["motorin"]["price"])}</td><td>{num_tr(lpg["price"]) if lpg else "-"}</td></tr>')
    ok = [d for d in data.values() if isinstance(d, dict)]
    mot = sorted(ok, key=lambda d: d["motorin"]["price"])
    low_code = next(c for c, d in data.items() if d is mot[0])
    high_code = next(c for c, d in data.items() if d is mot[-1])
    body = f"""          <p class="intro">
            81 ilde bugünkü benzin, motorin ve LPG fiyatları. Motorin en ucuz {esc(TR_NAMES[low_code])} ({num_tr(mot[0]['motorin']['price'])} TL), en pahalı {esc(TR_NAMES[high_code])} ({num_tr(mot[-1]['motorin']['price'])} TL). Bir ile dokunun: dağıtıcıların fiyatları ve yarınki fiyat.
          </p>
          <div class="section-grid">
          <section class="section">
            <h2>İllere göre akaryakıt fiyatları</h2>
            <div class="table-scroll"><table class="data-table price-table">
              <thead><tr><th scope="col">İl</th><th scope="col">Benzin</th><th scope="col">Motorin</th><th scope="col">LPG</th></tr></thead>
              <tbody>{"".join(rows)}</tbody>
            </table></div>
            <p class="table-note">TL/litre. Her il için dağıtıcıların EPDK'ya bildirdiği son fiyatların ortancası. EPDK İstanbul için il LPG listesi yayımlamıyor: orada Türkiye geneli değer gösterilir.</p>
          </section>
{app_box("Zam gelmeden haberiniz olsun", esc(TR_APP), "tr-index")}          </div>
"""
    return page(
        lang="tr", path=f"{APP_PATH}{TR_DIR}/", og_locale="tr_TR",
        title="Akaryakıt fiyatları il il: benzin, motorin, LPG bugün · Pompada",
        description=(f"{date_tr(today)}: 81 ilde benzin, motorin ve LPG fiyatları, dağıtıcıların EPDK'ya bildirdiği fiyatlardan. "
                     "İl il en ucuz dağıtıcı ve yarınki fiyat."),
        eyebrow=f"{esc(date_tr(today))} · EPDK verileri", h1="Akaryakıt fiyatları il il",
        back=(APP_PATH, "Pompada"), body=body, footer=esc(TR_FOOTER))


# --------------------------------------------------------------------------
# Thailand pages

TH_DIR = "thailand"
TH_EN = {th: en for th, en in TH_PROVINCES}
TH_SORTED = sorted(TH_PROVINCES, key=lambda p: th_key(p[0]))


def th_href(name: str | None) -> str:
    return f"{APP_PATH}{TH_DIR}/" + (f"{slug(TH_EN[name])}/" if name else "")


TH_FOOTER = ("Pompada เป็นแอปอิสระ ไม่ได้เป็นของหรือเกี่ยวข้องกับ ปตท. น้ำมันและการค้าปลีก (PTT OR) บางจาก หรือหน่วยงานรัฐใด "
             "ราคาใช้เพื่อเป็นข้อมูล ราคาที่สถานีอาจต่างกันเล็กน้อย")
TH_APP = ("ใน Pompada ดูราคาน้ำมันวันนี้และพรุ่งนี้ได้ทุกจังหวัดฟรี Pro แจ้งเตือนทันทีเมื่อประกาศราคาใหม่ "
          "และมีวิดเจ็ตป้ายราคาบนหน้าจอหลัก ไม่ต้องสมัครบัญชี ไม่ขอสิทธิ์เข้าถึงตำแหน่ง")


def th_note(price: float, change: float | None) -> str:
    if not change:
        return ""
    cls, arrow = ("up", "▲") if change > 0 else ("down", "▼")
    return f'<span class="{cls}">พรุ่งนี้ {num_dot(price + change)} · {arrow} {num_dot(abs(change))}</span>'


def th_tomorrow_sentence(changes: dict[str, float], base: dict[str, float]) -> str:
    keys = [k for k, _, _ in TH_FUELS if k in changes and k in base]
    if not keys:
        return "ยังไม่มีประกาศเปลี่ยนราคาสำหรับพรุ่งนี้"
    parts = ", ".join(f"{TH_LABEL[k]} {signed(changes[k], num_dot)} บาท" for k in keys[:3])
    return f"ประกาศราคาใหม่ มีผลพรุ่งนี้ 05.00 น.: {parts}"


def th_sources(extra: str) -> str:
    return f"""          <section class="section">
            <h2>ราคามาจากไหน</h2>
            <p>ราคาวันนี้จากบริการราคาน้ำมันสาธารณะของ PTT OR ราคาพรุ่งนี้จากป้ายราคาของบางจาก ซึ่งอัปเดตในเย็นวันก่อนเปลี่ยนราคา{esc(extra)} Pompada ไม่คาดเดาราคา แสดงเฉพาะราคาที่ประกาศแล้ว ไม่มีราคา LPG และ NGV ในแหล่งข้อมูลนี้</p>
          </section>
"""


def th_province_page(name: str, d: dict, changes: dict, today: dt.date) -> str:
    districts = d["districts"]
    med = {}
    rng = {}
    for k, _, _ in TH_FUELS:
        vals = [p[k] for p in districts.values() if k in p]
        if vals:
            med[k] = r2(median(vals))
            rng[k] = (min(vals), max(vals))
    rows = [(TH_LABEL[k], med[k], th_note(med[k], changes.get(k))) for k, _, _ in TH_FUELS if k in med]
    cols = [k for k in ("g95", "e20", "b7") if k in med]
    trs = "".join(
        f"<tr><td>{esc(place)}</td>" + "".join(f"<td>{num_dot(p[k]) if k in p else '-'}</td>" for k in cols) + "</tr>"
        for place, p in sorted(districts.items(), key=lambda x: th_key(x[0])))
    short = {"g95": "GSH95", "e20": "E20", "b7": "B7"}
    head = "".join(f'<th scope="col">{short[k]}</th>' for k in cols)
    g95 = f"แก๊สโซฮอล์ 95 {num_dot(med['g95'])} บาท" if "g95" in med else ""
    b7 = f"ดีเซล {num_dot(med['b7'])} บาท" if "b7" in med else ""
    first = " ".join(x for x in (g95, b7) if x)
    when = d.get("when")
    body = f"""          <p class="intro">
            ราคาน้ำมันวันนี้ที่{esc(name)}: <strong>{esc(first)}</strong> (ค่ากลางของ {len(districts)} อำเภอ) {esc(th_tomorrow_sentence(changes, med))}
          </p>
          {sign(name, "บาท/ลิตร", rows)}
          <p class="sign-facts">{len(districts)} อำเภอ{f" · แก๊สโซฮอล์ 95 {num_dot(rng['g95'][0])} ถึง {num_dot(rng['g95'][1])} บาท" if "g95" in rng else ""}{f" · ราคามีผล {esc(date_th(when.date()))}" if when else ""}</p>
          <div class="section-grid">
{app_box("รู้ก่อนเติม", esc(TH_APP), "th-" + slug(TH_EN[name]))}
          <section class="section">
            <h2>ราคาน้ำมันแต่ละอำเภอ</h2>
            <div class="table-scroll"><table class="data-table price-table">
              <thead><tr><th scope="col">อำเภอ</th>{head}</tr></thead>
              <tbody>{trs}</tbody>
            </table></div>
            <p class="table-note">บาท/ลิตร ราคาจาก PTT OR</p>
          </section>
{th_sources(" นอกกรุงเทพฯ ราคาพรุ่งนี้คือราคาจังหวัดวันนี้บวกส่วนต่างที่ประกาศ เพราะปรับเท่ากันทุกที่")}
{place_list("จังหวัดอื่น", [("กรุงเทพฯ", th_href(None))] + [(n, th_href(n)) for n, _ in TH_SORTED], th_href(name))}          </div>
"""
    return page(
        lang="th", path=th_href(name), og_locale="th_TH",
        title=f"ราคาน้ำมัน{name}วันนี้และพรุ่งนี้ ทุกอำเภอ · Pompada",
        description=(f"ราคาน้ำมันวันนี้ {date_th(today)} ที่{name}: {first} ราคาทุกอำเภอจาก PTT OR "
                     "และราคาพรุ่งนี้เมื่อมีประกาศ"),
        eyebrow=f"{esc(date_th(today))} · PTT OR, บางจาก", h1=f"ราคาน้ำมัน{name}วันนี้",
        back=(th_href(None), "ทุกจังหวัด"), body=body, footer=esc(TH_FOOTER))


def th_index_page(data: dict, changes: dict, today: dt.date) -> str:
    bkk = data["bkk"]
    prices = bkk["prices"]
    rows = [(TH_LABEL[k], prices[k], th_note(prices[k], changes.get(k))) for k, _, _ in TH_FUELS if k in prices]
    trs = []
    for name, _ in TH_SORTED:
        d = data.get(name)
        if not isinstance(d, dict):
            continue
        vals = {k: r2(median([p[k] for p in d["districts"].values() if k in p]))
                for k in ("g95", "b7") if any(k in p for p in d["districts"].values())}
        trs.append(f'<tr><td><a href="{th_href(name)}">{esc(name)}</a></td><td>{num_dot(vals["g95"]) if "g95" in vals else "-"}</td>'
                   f'<td>{num_dot(vals["b7"]) if "b7" in vals else "-"}</td></tr>')
    first = " ".join(f"{TH_LABEL[k]} {num_dot(prices[k])} บาท" for k in ("g95", "b7") if k in prices)
    src = "PTT OR" if bkk["source"] == "ptt" else "บางจาก"
    body = f"""          <p class="intro">
            ราคาน้ำมันวันนี้ กรุงเทพฯ และปริมณฑล: <strong>{esc(first)}</strong> {esc(th_tomorrow_sentence(changes, prices))}
          </p>
          {sign("กรุงเทพฯ", "บาท/ลิตร", rows)}
          <p class="sign-facts">ราคาขายปลีก {esc(src)}{f" · ราคามีผล {esc(date_th(bkk['when'].date()))}" if bkk.get("when") else ""}</p>
          <div class="section-grid">
{app_box("รู้ก่อนเติม", esc(TH_APP), "th-index")}
          <section class="section">
            <h2>ราคาน้ำมันทุกจังหวัด</h2>
            <div class="table-scroll"><table class="data-table price-table">
              <thead><tr><th scope="col">จังหวัด</th><th scope="col">แก๊สโซฮอล์ 95</th><th scope="col">ดีเซล B7</th></tr></thead>
              <tbody>{"".join(trs)}</tbody>
            </table></div>
            <p class="table-note">บาท/ลิตร ค่ากลางของราคาทุกอำเภอในจังหวัด จาก PTT OR</p>
          </section>
{th_sources("")}          </div>
"""
    return page(
        lang="th", path=th_href(None), og_locale="th_TH",
        title="ราคาน้ำมันวันนี้และพรุ่งนี้ ทุกจังหวัด · Pompada",
        description=(f"ราคาน้ำมันวันนี้ {date_th(today)}: {first} (กรุงเทพฯ) ราคาพรุ่งนี้เมื่อมีประกาศ "
                     "และราคาทุกจังหวัดทุกอำเภอ"),
        eyebrow=f"{esc(date_th(today))} · PTT OR, บางจาก", h1="ราคาน้ำมันวันนี้",
        back=(APP_PATH, "Pompada"), body=body, footer=esc(TH_FOOTER))


# --------------------------------------------------------------------------
# Malaysia page

MY_PATH = f"{APP_PATH}malaysia/"
MY_FOOTER = ("Pompada ialah aplikasi bebas: ia tidak bergabung dengan Kerajaan Malaysia, Kementerian Kewangan "
             "atau mana-mana syarikat minyak. Harga untuk makluman sahaja.")
MY_APP = ("Dalam Pompada, harga minggu ini dan minggu depan percuma. Dengan Pro, anda dimaklumkan sebaik harga baharu "
          "diterbitkan pada Rabu malam, dan papan harga ada di skrin utama. Tiada akaun, tiada akses lokasi.")


def my_page(weeks: list[dict], today: dt.date) -> str:
    current = next((w for w in weeks if w["date"] <= today), weeks[-1])
    nxt = next((w for w in reversed(weeks) if w["date"] > today), None)

    def note(k):
        if not nxt or k not in nxt or abs(nxt[k] - current[k]) < 0.005:
            return ""
        d = nxt[k] - current[k]
        cls, arrow = ("up", "▲") if d > 0 else ("down", "▼")
        return f'<span class="{cls}">Minggu depan {num_dot(nxt[k])} · {arrow} {num_dot(abs(d))}</span>'

    rows = [(label, current[k], note(k)) for k, label in MY_FUELS if k in current]
    if nxt:
        changed = [f"{label} RM{num_dot(nxt[k])}" for k, label in MY_FUELS if k in nxt and k in current and abs(nxt[k] - current[k]) >= 0.005]
        nxt_text = (f"Harga minggu depan (mula {date_my(nxt['date'])}, 12:01 pagi) sudah diterbitkan: "
                    + (", ".join(changed) + "." if changed else "tiada perubahan."))
    else:
        nxt_text = "Harga minggu depan diterbitkan pada Rabu malam."
    hist = "".join(
        f"<tr><td>{w['date'].strftime('%d/%m/%Y')}</td>" + "".join(f"<td>{num_dot(w[k]) if k in w else '-'}</td>" for k in ("ron95", "ron95_budi95", "ron97", "diesel")) + "</tr>"
        for w in weeks[:8])
    body = f"""          <p class="intro">
            Harga minyak minggu ini (mula {esc(date_my(current['date']))}): RON95 tanpa subsidi <strong>RM{num_dot(current['ron95'])}</strong>, RON95 BUDI95 <strong>RM{num_dot(current.get('ron95_budi95', 0))}</strong>, RON97 <strong>RM{num_dot(current['ron97'])}</strong>, diesel <strong>RM{num_dot(current['diesel'])}</strong> di Semenanjung. {esc(nxt_text)}
          </p>
          {sign("Malaysia", "RM/liter", rows)}
          <p class="sign-facts">Harga runcit mingguan Kementerian Kewangan · berkuat kuasa {esc(date_my(current['date']))}</p>
          <div class="section-grid">
{app_box("Tahu sebelum isi minyak", esc(MY_APP), "my")}
          <section class="section">
            <h2>Harga 8 minggu lepas</h2>
            <div class="table-scroll"><table class="data-table price-table">
              <thead><tr><th scope="col">Mula</th><th scope="col">RON95</th><th scope="col">BUDI95</th><th scope="col">RON97</th><th scope="col">Diesel</th></tr></thead>
              <tbody>{hist}</tbody>
            </table></div>
            <p class="table-note">RM/liter. RON95 tanpa subsidi; BUDI95 untuk rakyat Malaysia yang layak; diesel Semenanjung.</p>
          </section>
          <section class="section">
            <h2>Dari mana harga ini?</h2>
            <p>Sumber: data.gov.my, set data harga minyak Kementerian Kewangan (CC BY 4.0). Harga baharu berkuat kuasa pada hari Khamis jam 12:01 pagi dan biasanya diterbitkan pada Rabu malam. Diesel di Sabah, Sarawak dan Labuan mempunyai harga sendiri.</p>
          </section>
          </div>
"""
    return page(
        lang="ms", path=MY_PATH, og_locale="ms_MY",
        title="Harga minyak minggu ini dan minggu depan: RON95, RON97, diesel · Pompada",
        description=(f"Harga minyak mula {date_my(current['date'])}: RON95 RM{num_dot(current['ron95'])}, BUDI95 RM{num_dot(current.get('ron95_budi95', 0))}, "
                     f"RON97 RM{num_dot(current['ron97'])}, diesel RM{num_dot(current['diesel'])}. Harga minggu depan sebaik diterbitkan."),
        eyebrow=f"{esc(date_my(today))} · data.gov.my", h1="Harga minyak minggu ini",
        back=(APP_PATH, "Pompada"), body=body, footer=esc(MY_FOOTER))


# --------------------------------------------------------------------------
# Files, sitemap, links block

def write(path: str, content: str, changed: set[str]) -> None:
    f = SITE / path.lstrip("/") / "index.html"
    if f.exists() and f.read_text(encoding="utf-8") == content:
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")
    changed.add(path)


def all_paths() -> list[str]:
    return ([f"{APP_PATH}{TR_DIR}/"] + [tr_href(c) for c, _ in TR_SORTED]
            + [th_href(None)] + [th_href(n) for n, _ in TH_SORTED] + [MY_PATH])


def replace_block(text_: str, block: str, label: str) -> str:
    pattern = re.compile(rf"([ \t]*)<!-- {START} -->.*?<!-- {END} -->", re.S)
    m = pattern.search(text_)
    if not m:
        raise SystemExit(f"{label}: markers {START} / {END} missing")
    indent = m.group(1)
    return text_[:m.start()] + f"{indent}<!-- {START} -->\n{block}\n{indent}<!-- {END} -->" + text_[m.end():]


def update_sitemap(changed: set[str], today: dt.date) -> None:
    f = SITE / "sitemap.xml"
    s = f.read_text(encoding="utf-8")
    old = dict(re.findall(r"<loc>https://sillapps\.com(/fuel-alert/[^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", s))
    urls = []
    for p in all_paths():
        if not (SITE / p.lstrip("/") / "index.html").exists():
            continue
        lastmod = today.isoformat() if p in changed or p not in old else old[p]
        urls.append(f"  <url>\n    <loc>{BASE_URL}{p}</loc>\n    <lastmod>{lastmod}</lastmod>\n  </url>")
    new = replace_block(s, "\n".join(urls), "sitemap.xml")
    if new != s:
        f.write_text(new, encoding="utf-8")


def update_app_page() -> None:
    f = HERE / "index.html"
    s = f.read_text(encoding="utf-8")
    block = """              <ul class="feature-list">
                <li><a href="turkiye/" lang="tr">Akaryakıt fiyatları il il</a>: petrol, diesel and LPG in Türkiye's 81 provinces</li>
                <li><a href="thailand/" lang="th">ราคาน้ำมันวันนี้ ทุกจังหวัด</a>: Bangkok and every province of Thailand</li>
                <li><a href="malaysia/" lang="ms">Harga minyak minggu ini</a>: this week's and next week's prices in Malaysia</li>
              </ul>"""
    new = replace_block(s, block, "fuel-alert/index.html")
    if new != s:
        f.write_text(new, encoding="utf-8")


# --------------------------------------------------------------------------

def stale(path: str, now: dt.datetime, hours: int = 36) -> bool:
    """True when the page's last commit is older than [hours] (or unknown):
    a source down for a few hours is not worth an e-mail, a day and a half is."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%ct", "--", str(SITE / path.lstrip("/") / "index.html")],
                             cwd=SITE, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return True
    return not out or now.timestamp() - int(out) > hours * 3600


def build(countries: list[str]) -> int:
    changed: set[str] = set()
    failed = []
    now = dt.datetime.now(dt.timezone.utc)

    if "tr" in countries:
        today = now.astimezone(TR_TZ).date()
        data = load_tr(now.astimezone(TR_TZ))
        bad = {c: e for c, e in data.items() if not isinstance(e, dict)}
        for c, e in bad.items():
            print(f"tr {TR_NAMES[c]}: {e}", file=sys.stderr)
        for code, d in data.items():
            if isinstance(d, dict):
                write(tr_href(code), tr_province_page(code, d, today), changed)
        if len(bad) < len(data) // 2:
            write(f"{APP_PATH}{TR_DIR}/", tr_index_page(data, today), changed)
        if len(bad) >= len(data) // 2 and stale(f"{APP_PATH}{TR_DIR}/", now):
            failed.append(f"tr ({len(bad)} provinces failed, pages older than 36 hours)")

    if "th" in countries:
        today = now.astimezone(TH_TZ).date()
        data = load_th(now.astimezone(TH_TZ))
        changes = th_changes(data["bangchak"])
        if not isinstance(data["bangchak"], dict):
            print(f"th Bangchak: {data['bangchak']}", file=sys.stderr)
        bad = [n for n, _ in TH_PROVINCES if not isinstance(data.get(n), dict)]
        for n in bad:
            print(f"th {TH_EN[n]}: {data[n]}", file=sys.stderr)
        for n, _ in TH_PROVINCES:
            if isinstance(data.get(n), dict):
                write(th_href(n), th_province_page(n, data[n], changes, today), changed)
        if isinstance(data["bkk"], dict):
            write(th_href(None), th_index_page(data, changes, today), changed)
        else:
            print(f"th Bangkok: {data['bkk']}", file=sys.stderr)
        if (not isinstance(data["bkk"], dict) or len(bad) > len(TH_PROVINCES) // 2) and stale(th_href(None), now):
            failed.append("th (pages older than 36 hours)")

    if "my" in countries:
        today = now.astimezone(MY_TZ).date()
        try:
            write(MY_PATH, my_page(load_my(now), today), changed)
        except Exception as e:  # noqa: BLE001
            print(f"my: {e}", file=sys.stderr)
            if stale(MY_PATH, now, hours=8 * 24):  # weekly prices
                failed.append("my (page older than 8 days)")

    update_sitemap(changed, now.astimezone(TR_TZ).date())
    update_app_page()
    print(f"{len(changed)} page(s) changed")
    if failed:
        print("failed: " + ", ".join(failed), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a in ("tr", "th", "my")]
    sys.exit(build(args or ["tr", "th", "my"]))
