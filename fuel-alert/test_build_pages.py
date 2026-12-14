"""Tests of fuel-alert/build_pages.py: python3 -m unittest fuel-alert/test_build_pages.py"""

import datetime as dt
import html
import importlib.util
import json
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("build_pages", Path(__file__).with_name("build_pages.py"))
bp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bp)

D = dt.date


def epdk_soap(inner: str) -> str:
    return ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
            f'<ns:genelSorguResponse xmlns:ns="x"><return>{html.escape(inner)}</return></ns:genelSorguResponse>'
            "</soapenv:Body></soapenv:Envelope>")


def tr_row(date: str, fuel: str, firm: str, price: float) -> str:
    return (f"<PetrolPiyasasiIllereGoreAkaryakitFiyatlari><Tarih>{date} 00:00:00.0</Tarih><YakitTipi>{fuel}</YakitTipi>"
            f"<Il>BURSA</Il><FirmaMarkasi>{firm}</FirmaMarkasi><Fiyat>{price}</Fiyat></PetrolPiyasasiIllereGoreAkaryakitFiyatlari>")


class Turkey(unittest.TestCase):
    def test_slugs_are_ascii_and_stable(self):
        self.assertEqual(bp.slug("İstanbul Anadolu"), "istanbul-anadolu")
        self.assertEqual(bp.slug("Çanakkale"), "canakkale")
        self.assertEqual(bp.slug("Iğdır"), "igdir")
        self.assertEqual(bp.slug("Şanlıurfa"), "sanliurfa")
        self.assertEqual(len({bp.slug(n) for _, n in bp.TR_PROVINCES}), 82)
        self.assertEqual(len({bp.slug(en) for _, en in bp.TH_PROVINCES}), 76)

    def test_turkish_order(self):
        names = [n for _, n in bp.TR_SORTED]
        self.assertLess(names.index("Çorum"), names.index("Denizli"))
        self.assertGreater(names.index("Çanakkale"), names.index("Bursa"))
        self.assertLess(names.index("Iğdır"), names.index("İzmir"))

    def test_outliers_left_out(self):
        self.assertEqual(bp.without_outliers([82.0, 81.5, 39.42, 82.3]), [82.0, 81.5, 82.3])

    def test_old_rows_and_outliers_ignored(self):
        xml = "<R>" + "".join([
            tr_row("2016-06-10", "Motorin", "OLD", 3.78),
            tr_row("2026-12-14", "Motorin", "A", 86.70),
            tr_row("2026-12-13", "Motorin", "B", 86.80),
            tr_row("2026-12-14", "Motorin", "C", 85.48),
            tr_row("2026-12-14", "Motorin", "D", 28.0),
        ]) + "</R>"
        rows = bp.parse_tr_rows(epdk_soap(xml))
        q = bp.summarize_tr(rows, "Motorin", D(2026, 12, 15))
        self.assertEqual(q["price"], 86.70)
        self.assertEqual(q["count"], 3)
        self.assertNotIn("OLD", q["sellers"])
        self.assertIsNone(q["tomorrow"])

    def test_tomorrow_needs_a_majority(self):
        today = D(2026, 12, 15)
        base = [tr_row("2026-12-14", "Motorin", f, 86.0) for f in "ABCD"]
        one = bp.parse_tr_rows(epdk_soap("<R>" + "".join(base[:3] + [tr_row("2026-12-16", "Motorin", "D", 87.2)]) + "</R>"))
        self.assertIsNone(bp.summarize_tr(one, "Motorin", today)["tomorrow"])
        two = bp.parse_tr_rows(epdk_soap("<R>" + "".join(base[:2] + [tr_row("2026-12-16", "Motorin", f, 87.2) for f in "CD"]) + "</R>"))
        q = bp.summarize_tr(two, "Motorin", today)
        self.assertEqual(q["tomorrow"], 87.2)
        self.assertEqual(q["price"], 86.0)

    def test_lpg(self):
        xml = "<R>" + "".join(f"<Row><c1>{p}</c1><c2>{c}</c2><c3>{v}</c3></Row>" for p, c, v in [
            ("Otogaz", "AYGAZ ANONİM ŞİRKETİ", 35.75), ("Otogaz", "IPRAGAZ", 35.90), ("Tüp", "AYGAZ", 900.0),
            ("Otogaz", "X", 28.58)]) + "</R>"
        q = bp.summarize_lpg(bp.parse_lpg_rows(epdk_soap(xml)))
        self.assertEqual(q["price"], 35.83)
        self.assertEqual(bp.short_company("AYGAZ ANONİM ŞİRKETİ"), "AYGAZ")

    def test_fault_raises(self):
        soap = ('<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
                "<soapenv:Fault><faultstring>boom</faultstring></soapenv:Fault></soapenv:Body></soapenv:Envelope>")
        with self.assertRaises(ValueError):
            bp.parse_tr_rows(soap)

    def test_page_shows_tomorrow(self):
        q = {"price": 86.0, "tomorrow": 87.2, "low": 85.5, "high": 86.5, "since": D(2026, 12, 14),
             "sellers": {"A": 86.0, "B": 85.5}, "count": 2}
        b = dict(q, tomorrow=None)
        out = bp.tr_province_page(16, {"benzin": b, "motorin": q, "lpg": None}, D(2026, 12, 15))
        self.assertIn("Yarın 87,20 · ▲ 1,20", out)
        self.assertIn("Yarın için yeni fiyat bildirildi: motorin 87,20 TL.", out)
        self.assertIn('href="/fuel-alert/turkiye/bursa/" aria-current="page"', out)
        self.assertNotIn("—", out)
        self.assertNotIn("–", out)


class Thailand(unittest.TestCase):
    def ptt_soap(self, tag: str, rows: str) -> str:
        return ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
                f'<R xmlns="http://www.pttor.com"><{tag}Result>{html.escape("<PTTOR_DS>" + rows + "</PTTOR_DS>")}</{tag}Result></R>'
                "</soap:Body></soap:Envelope>")

    def test_provincial(self):
        rows = "".join(f"<FUEL_PROVINCIAL><LOCATION>{loc}</LOCATION><PRICE_DATE>2026-12-12T05:00</PRICE_DATE>"
                       f"<PRODUCT>{p}</PRODUCT><PRICE>{v}</PRICE></FUEL_PROVINCIAL>" for loc, p, v in [
                           ("ฝาง", "เบนซินแก๊สโซฮอล์ 95", 39.05), ("ฝาง", "Super Power X99", 49.96), ("ฮอด", "ดีเซล", 39.40)])
        districts, when = bp.parse_ptt_provincial(self.ptt_soap("CurrentOilPriceProvincial", rows))
        self.assertEqual(districts, {"ฝาง": {"g95": 39.05}, "ฮอด": {"b7": 39.40}})
        self.assertEqual(when, dt.datetime(2026, 12, 12, 5, 0))

    def test_empty_province(self):
        soap = ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
                '<R xmlns="http://www.pttor.com"><CurrentOilPriceProvincialResult></CurrentOilPriceProvincialResult></R>'
                "</soap:Body></soap:Envelope>")
        self.assertEqual(bp.parse_ptt_provincial(soap), ({}, None))

    def test_bangchak_change(self):
        items = [{"OilName": "แก๊สโซฮอล์ 95 S EVO", "PriceToday": 39.94, "PriceTomorrow": 40.34},
                 {"OilName": "ไฮพรีเมียม 98", "PriceToday": 50.0, "PriceTomorrow": 51.0},
                 {"OilName": "ไฮดีเซล S", "PriceToday": 41.44, "PriceTomorrow": 41.44}]
        board = bp.parse_bangchak(json.dumps([{"OilList": json.dumps(items)}]).encode())
        self.assertEqual(bp.th_changes(board), {"g95": 0.4})
        self.assertIn("▲ 0.40", bp.th_note(39.94, 0.4))
        self.assertEqual(bp.th_tomorrow_sentence({}, {"g95": 39.94}), "ยังไม่มีประกาศเปลี่ยนราคาสำหรับพรุ่งนี้")

    def test_thai_order(self):
        names = [n for n, _ in bp.TH_SORTED]
        self.assertLess(names.index("ชุมพร"), names.index("เชียงราย"))


class Malaysia(unittest.TestCase):
    def test_next_week(self):
        weeks = [{"date": D(2026, 12, 17), "ron95": 3.40, "ron95_budi95": 1.99, "ron97": 3.75, "diesel": 4.37, "diesel_eastmsia": 4.37},
                 {"date": D(2026, 12, 10), "ron95": 3.42, "ron95_budi95": 1.99, "ron97": 3.75, "diesel": 4.37, "diesel_eastmsia": 4.37}]
        out = bp.my_page(weeks, D(2026, 12, 16))
        self.assertIn("mula 10 Disember 2026", out)
        self.assertIn("Minggu depan 3.40 · ▼ 0.02", out)
        self.assertIn("sudah diterbitkan: RON95 tanpa subsidi RM3.40.", out)


if __name__ == "__main__":
    unittest.main()
