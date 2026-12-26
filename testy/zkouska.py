# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.58.0"]
# ///
"""Zkouška celé aplikace na vymyšlených datech ve skutečném prohlížeči (Edge, případně Chrome).

  uv run --script testy/zkouska.py          projde aplikaci sama a vypíše, co vyšlo
  uv run --script testy/zkouska.py --ukaz   otevře okno s vymyšlenými daty k vyzkoušení rukou
  uv run --script testy/zkouska.py dph      jen zkoušky, které mají ve jméně funkce „dph“ (jde zadat i víc slov)

Zkoušky běží čtyři najednou, každá ve vlastním prohlížeči s vlastními daty, takže se navzájem neovlivní.

Data prohlížeče jsou dočasná a po zavření zmizí. Přístup na internet je vypnutý, takže se nic nedostane na Google Disk.
Aplikace si při zkoušce myslí, že je 20. 1. 2027, aby výsledky vycházely pořád stejně. Očekávané částky jsou spočítané
ručně z testy/vzorova-data.json, ne opsané z aplikace.
"""
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error, sync_playwright

TESTY = Path(__file__).resolve().parent
APLIKACE = TESTY.parent / "index.html"
DATA, VYPIS = TESTY / "vzorova-data.json", TESTY / "vzorovy-vypis.json"
DNES = "2027-01-20T10:00:00+01:00"

# Co má vyjít. Prosinec 2026: výstup 21 % = 100 000 + 4 958,68 − 10 000, k tomu samovyměření 2 450 × 21 %;
# odpočet 4 200 + 120 + 515. Rok 2026: příjmy 200 000 + 300 000 + 4 000 × 24,4 + 4 958,68 − 10 000, výdaje 60 %.
DPH = {"Daň na výstupu (ř. 62)": "20 456,00 Kč", "Odpočet (ř. 63)": "4 835,00 Kč", "Vlastní daň (ř. 64)": "15 621,00 Kč"}
DAN = {"Příjmy": "592 559,00 Kč", "Výdaje paušálem 60 %": "355 535,00 Kč", "Daň po slevě": "4 710,00 Kč",
       "Sociální pojištění": "60 056,00 Kč", "Zdravotní pojištění": "39 664,00 Kč"}
PREHLED = {"Čeká na úhradu": "121 000,00 Kč", "Po splatnosti": "121 000,00 Kč", "DPH za prosinec 2026": "15 621,00 Kč"}

provoz: set[str] = set()  # kam se aplikace pokusila připojit


def stejne(co, vyslo, ma_byt):
    if vyslo != ma_byt:
        raise AssertionError(f"{co}: má být {ma_byt}, vyšlo {vyslo}")


def spust_prohlizec(pw, okno: bool):
    for kanal in ("msedge", "chrome"):
        try:
            return pw.chromium.launch(channel=kanal, headless=not okno, args=["--start-maximized"] if okno else [])
        except Error as e:
            if "is not found" not in str(e):
                raise
    sys.exit("Zkouška potřebuje Microsoft Edge nebo Google Chrome.")


class Okno:
    """Čistý prohlížeč s nahranými vymyšlenými daty."""

    def __init__(self, prohlizec, sirka: int | None = 1280):
        velikost = {"viewport": {"width": sirka, "height": 900}} if sirka else {"no_viewport": True}
        self.ctx = prohlizec.new_context(locale="cs-CZ", timezone_id="Europe/Prague", accept_downloads=True, **velikost)
        self.ctx.clock.set_fixed_time(DNES)
        self.ctx.route(re.compile(r"^(https?|wss?):"), self._zadny_internet)
        self.s = self.ctx.new_page()
        self.s.set_default_timeout(10000)
        self.chyby: list[str] = []
        self.s.on("pageerror", lambda e: self.chyby.append(str(e)))
        self.s.goto(APLIKACE.as_uri() + "#nastaveni")
        if self.chyby:
            raise AssertionError("aplikace se nespustila: " + self.chyby[0][:200])
        self.s.locator('input[onchange*="importAll"]').set_input_files(DATA)
        self.hlaska("Záloha načtena")

    @staticmethod
    def _zadny_internet(route):
        provoz.add(f"{route.request.method} {urlparse(route.request.url).hostname}")
        route.abort()

    def hlaska(self, text: str):
        self.s.locator("#toast", has_text=text).wait_for(timeout=5000)

    def jdi(self, kam: str, co: str | None = None):
        self.s.evaluate("([k, c]) => c ? go(k, c) : go(k)", [kam, co])

    def text(self) -> str:
        return re.sub(r"[\u00a0\u202f]", " ", self.s.locator("#main").inner_text())

    def karta(self, popis: str) -> str:
        k = self.s.locator(".card.stat", has=self.s.locator("span", has_text=popis)).first
        return re.sub(r"[\u00a0\u202f]", " ", k.locator("b").first.inner_text())

    def radek(self, nadpis: str, popis: str) -> str:
        karta = self.s.locator(".card", has=self.s.locator("h3", has_text=nadpis)).last
        r = karta.locator("tr", has=self.s.locator("td", has_text=popis)).first
        return re.sub(r"[\u00a0\u202f]", " ", r.locator("td").last.inner_text())

    def tlacitko(self, text: str, presne: bool = True):
        self.s.locator("#main").get_by_role("button", name=text, exact=presne).first.click()

    def stahni(self, tlacitko: str) -> tuple[str, bytes]:
        with self.s.expect_download(timeout=20000) as d:
            self.tlacitko(tlacitko, presne=False)
        return d.value.suggested_filename, Path(d.value.path()).read_bytes()

    def doklad(self, cislo: str) -> dict:
        return self.s.evaluate("c => Store.docs().concat(Store.zalohy()).find(d => d.cislo === c) || {}", cislo)

    def stav(self, cislo: str) -> str:
        return self.s.evaluate("c => stavKod(Store.docs().concat(Store.zalohy()).find(d => d.cislo === c))", cislo)

    def uloz(self, cislo: str):
        self.s.locator("#form").get_by_role("button", name=re.compile("^Uložit (fakturu|doklad)$")).click()
        # hlášku o uložení může hned přepsat hláška o PDF, proto se čeká na zapsaný doklad
        self.s.wait_for_function("c => !F && Store.docs().concat(Store.zalohy()).some(d => d.cislo === c)", arg=cislo)

    def vypln(self, **pole):
        for k, v in pole.items():
            self.s.locator(f'[data-k="{k}"]').fill(v)

    def polozka(self, i: int, nazev: str, cena: str, sazba: str = "21", typ: str = "bez_dph"):
        r = self.s.locator("table.items tbody tr").nth(i)
        r.locator("input").nth(0).fill(nazev)
        r.locator("input").nth(3).fill(cena)
        r.locator("select").nth(0).select_option(typ)
        r.locator("select").nth(1).select_option(sazba)

    def uhrada(self, typ: str, cislo: str, datum: str, castka: str, tlacitko: str = "Zapsat úhradu"):
        self.jdi(typ, cislo)
        self.tlacitko(tlacitko)
        self.vypln(u_datum=datum, u_castka=castka)
        self.s.locator("#ask").get_by_role("button", name="Zapsat").click()
        self.s.wait_for_function("() => !document.querySelector('#ask input')")

    def podani(self, mesic: str) -> tuple[dict, list, list]:
        """Podání DPH: řádky 1 a 2 přiznání, oddíly A.4 a A.5 kontrolního hlášení"""
        r = self.s.evaluate("m => { const r = DPH.build(Store.docs(), m, {}, '1.1.2027'); return {Z: r.Z, kh: r.files[Object.keys(r.files).find(f => f.startsWith('DPHKH1'))], w: r.warnings}; }", mesic)
        kh = ET.fromstring(r["kh"])
        return ({k: r["Z"][k] for k in ("obrat23", "dan23", "obrat5", "dan5")}, [(v.get("c_evid_dd"), v.get("zakl_dane1"), v.get("dppd")) for v in kh.iter("VetaA4")],
                [tuple(v.get(k) for k in ("zakl_dane1", "dan1", "zakl_dane2", "dan2")) for v in kh.iter("VetaA5")])

    def zavri(self):
        self.ctx.close()
        if self.chyby:
            raise AssertionError("chyba ve skriptu aplikace: " + "; ".join(self.chyby)[:300])


# ---------- jednotlivé zkoušky ----------
def zaloha(o: Okno):
    """Nahrání zálohy, uložení v prohlížeči a stažení zálohy"""
    o.s.reload()
    stejne("počet dokladů po znovunačtení", o.s.evaluate("Store.docs().length"), 10)
    o.jdi("nastaveni")
    _, obsah = o.stahni("Stáhnout zálohu všech dat")
    if json.loads(obsah) != json.loads(DATA.read_text(encoding="utf-8")):
        raise AssertionError("stažená záloha se liší od nahraných dat")


def obrazovky(o: Okno):
    """Všechny obrazovky se otevřou bez chyby"""
    kroky = [(k, None) for k in o.s.evaluate("TOP") if k != "hledat"] + [("hledat", "vzor")]
    kroky += [(d["typ"], d["cislo"]) for d in o.s.evaluate("Store.docs().map(d => ({typ: d.typ, cislo: d.cislo}))")]
    for kam, co in kroky:
        o.jdi(kam, co)
        zkontroluj_text(o, f"{kam} {co or ''}".strip())
    for akce in ("A.novaVydana()", "A.novaPrijata()", "A.kontakt()", "A.kontakt('00000019')", "A.upravVydanou('202612004')"):
        o.s.evaluate(akce)
        zkontroluj_text(o, akce)


def zkontroluj_text(o: Okno, kde: str):
    t = o.text()
    m = re.search(r"undefined|\bNaN\b|\[object|Invalid Date|Infinity|Chyba:", t)
    if m or len(t) < 20:
        raise AssertionError(f"obrazovka {kde}: " + (f"text „{t[max(0, m.start() - 40):m.end() + 40]}“" if m else "je prázdná"))


def prehled(o: Okno):
    """Přehled: neuhrazené faktury a DPH"""
    o.jdi("prehled")
    for popis, castka in PREHLED.items():
        stejne(popis, o.karta(popis), castka)


def dph(o: Okno):
    """DPH za prosinec 2026: přiznání, kontrolní a souhrnné hlášení"""
    o.jdi("dph")
    for popis, castka in DPH.items():
        stejne(popis, o.karta(popis), castka)
    xml = {}
    for co in ("přiznání", "kontrolní hlášení", "souhrnné hlášení"):
        nazev, obsah = o.stahni(f"Stáhnout {co}")
        xml[nazev.split("-")[0]] = ET.fromstring(obsah)
    p, kh, sh = xml["DPHDP3"], xml["DPHKH1"], xml["DPHSHV"]
    stejne("přiznání, vlastní daň", p.find(".//Veta6").get("dano_da"), "15621")
    stejne("přiznání, ř. 21", p.find(".//Veta2").get("pln_sluzby"), "98000")
    stejne("přiznání, odpočet 21 %, 12 % a samovyměření", [p.find(".//Veta4").get(k) for k in ("odp_tuz23_nar", "odp_tuz5_nar", "od_zdp23")], ["4200", "120", "515"])
    stejne("kontrolní hlášení, A.4", [(v.get("c_evid_dd"), v.get("zakl_dane1")) for v in kh.iter("VetaA4")], [("202612003", "100000.00"), ("202612006", "-10000.00")])
    stejne("kontrolní hlášení, A.5", [(v.get("zakl_dane1"), v.get("dan1")) for v in kh.iter("VetaA5")], [("4958.68", "1041.32")])
    stejne("kontrolní hlášení, A.2", [(v.get("zakl_dane1"), v.get("dan1")) for v in kh.iter("VetaA2")], [("2450.00", "514.50")])
    stejne("kontrolní hlášení, B.2 a B.3", [v.get("dan1") for v in kh.iter("VetaB2")] + [v.get("dan2") for v in kh.iter("VetaB3")], ["4200.00", "120.00"])
    stejne("souhrnné hlášení", [(v.get("k_stat"), v.get("c_vat"), v.get("pln_hodnota")) for v in sh.iter("VetaR")], [("DE", "123456789", "98000")])


def dan_z_prijmu(o: Okno):
    """Daň z příjmů a pojistné za rok 2026"""
    o.jdi("dan")
    stejne("předvolený rok", o.s.locator("#main select").first.input_value(), "2026")
    for popis, castka in DAN.items():
        stejne(popis, o.karta(popis), castka)
    for nadpis, popis, castka in (("ČSSZ", "Minimální vyměřovací základ", "205 668,00 Kč"), ("ČSSZ", "Doplatek", "3 056,00 Kč"), ("ČSSZ", "Nová měsíční záloha", "5 281,00 Kč"),
                                  ("zdravotní pojišťovnu", "Doplatek", "3 664,00 Kč"), ("zdravotní pojišťovnu", "Nová měsíční záloha", "3 488,00 Kč")):
        stejne(f"{nadpis}: {popis}", o.radek(nadpis, popis), castka)
    _, obsah = o.stahni("Stáhnout přiznání")
    stejne("XML přiznání, doplatek daně", ET.fromstring(obsah).find(".//VetaD").get("kc_zbyvpred"), "4710")
    _, obsah = o.stahni("Stáhnout přehled")
    ET.fromstring(obsah)


def nova_faktura(o: Okno):
    """Nová faktura, její PDF a ISDOC, číselná řada"""
    def vypln(cislo="", mysi=False):
        o.s.get_by_role("button", name="+ Nová faktura").first.click()
        o.s.locator('[data-k="odberatel"]').select_option(label="Vzorová firma s.r.o.")
        o.s.locator('[data-k="cislo"]').fill(cislo)
        pole = o.s.locator("table.items tbody tr").first.locator("input")
        pole.nth(0).click()
        o.s.keyboard.type("Konzultace")
        # cena a jednotka se doplní z ceníku při přechodu na množství, napsané číslo se přitom nesmí ztratit
        if mysi:
            pole.nth(1).click(click_count=3)
        else:
            o.s.keyboard.press("Tab")
        o.s.keyboard.type("2")
        stejne("množství, jednotka a cena po výběru z ceníku " + ("(myš)" if mysi else "(Tab)"),
               [pole.nth(i).input_value() for i in (1, 2, 3)], ["2", "h", "1500"])
        o.tlacitko("Uložit fakturu")
    vypln()
    o.hlaska("Doklad 202701001 uložen")
    d = o.doklad("202701001")
    stejne("základ, DPH a celkem", [d["soucty"][k] for k in ("zaklad", "dph", "celkem")], [3000, 630, 3630])
    stejne("splatnost", d["splatnost"], "2027-02-03")
    if "AM:3630.00" not in (o.s.locator(".pqr").get_attribute("data-qr") or ""):
        raise AssertionError("v QR platbě na faktuře chybí částka 3630.00")
    nazev, pdf = o.stahni("Stáhnout PDF")
    if not pdf.startswith(b"%PDF") or len(pdf) < 10000:
        raise AssertionError(f"{nazev} není platné PDF ({len(pdf)} B)")
    _, isdoc = o.stahni("ISDOC")
    stejne("ISDOC, částka k úhradě", float(ET.fromstring(isdoc).find(".//{*}PayableAmount").text), 3630.0)
    vypln("202701001")
    o.hlaska("Číslo 202701001 už existuje")
    vypln(mysi=True)
    o.hlaska("Doklad 202701002 uložen")
    stejne("celkem u druhé faktury", o.doklad("202701002")["soucty"]["celkem"], 3630)


def faktura_z_navrhu(o: Okno):
    """Faktura z návrhu se dvěma platbami"""
    o.jdi("vydane")
    radek = o.s.locator("tr", has_text="20279999")
    t = radek.inner_text()
    if "Klient platil dvakrát." not in t or not re.search(r"23\.\s?0?1\.\s?2027", t):
        raise AssertionError(f"v kartě K vystavení chybí poznámka nebo lhůta 23. 1. 2027: {t!r}")
    radek.get_by_role("button", name="Vystavit").click()
    o.tlacitko("Přesto vystavit")
    if "Klient platil dvakrát." not in o.text():
        raise AssertionError("nad formulářem chybí poznámka z návrhu")
    o.tlacitko("Uložit fakturu")
    o.hlaska("Doklad 202701001 uložen")
    d = o.doklad("202701001")
    stejne("částka, úhrady, DUZP a VS", [d["soucty"]["celkem"], [u["castka"] for u in d["uhrady"]], d["duzp"], d["vs"]], [6000, [1000, 5000], "2027-01-15", "20279999"])
    stejne("počet QR kódů na uhrazené faktuře", o.s.locator(".pqr").count(), 0)
    if "neplaťte" not in o.text():
        raise AssertionError("na uhrazené faktuře chybí „Uhrazeno dne … – neplaťte.“")
    stejne("stav návrhu", o.s.evaluate("Store.files['k_vystaveni/20279999.json'].stav"), "vystaveno")
    o.jdi("vydane")
    if "K vystavení" in o.text():
        raise AssertionError("vystavený návrh zůstal v kartě K vystavení")


def podvrzeny_navrh(o: Okno):
    """Podvržené soubory ve frontě K vystavení: žádný cizí kód, falešný kontakt ani zastavená synchronizace"""
    zle = '<img src=x onerror="window.__cizi=1">'
    navrh = {"format": "fakturace-navrh/1", "stav": "navrh", "mena": zle, "celkem": 1, "popis": zle, "poznamka": zle, "vytvoreno": zle, "duzp": zle, "odberatel": {"nazev": zle, "email": zle},
             "polozky": [{"nazev": zle, "sazba": zle, "cena": zle}], "uhrady": [{"datum": zle, "castka": 1}], "ucet": {"cislo": zle}, "vs": zle, "objednavka": zle}
    podvrh = {"klic": "x');window.__cizi=1;//", "nazev": "Podvržený kontakt"}
    o.s.evaluate("""([n, k]) => { Store.files['k_vystaveni/zly1.json'] = {...n, id: 'zly1'}; Store.files['k_vystaveni/zly2.json'] = {'kontakty/podvrh.json': k, 'sablony/podvrh.json': k};
      Store.files['k_vystaveni/zly3.json'] = {id: 'zly3', stav: 'navrh', polozky: [null], uhrady: [null, 5], odberatel: 'x'}; }""", [navrh, podvrh])
    for kam in ("prehled", "vydane", "kontakty", "sablony", "cenik"):
        o.jdi(kam)
        o.s.wait_for_timeout(150)
        zkontroluj_text(o, kam)
        if "Podvržený" in o.text():
            raise AssertionError(f"soubor z k_vystaveni se objevil v sekci {kam}")
    stejne("spuštěný cizí kód", o.s.evaluate("window.__cizi || 0"), 0)
    o.jdi("vydane")
    stejne("podvržený návrh jde vystavit", o.s.locator("tr", has_text="zly1").get_by_role("button", name="Vystavit").is_disabled(), True)
    obsah = o.s.evaluate("""async () => { const puvodni = window.gfetch, out = []; try { for (const [p, t] of [['k_vystaveni/a.json', '{"id":'], ['k_vystaveni/b.json', '"' + 'x'.repeat(200000) + '"'], ['k_vystaveni/c.json', '{"id":"c"}']]) {
      window.gfetch = async () => new Response(t); out.push(JSON.stringify(await gjson(p, 'x')) || 'přeskočeno'); } } finally { window.gfetch = puvodni; } return out; }""")
    stejne("nedopsaný, obří a správný soubor z Disku", obsah, ["přeskočeno", "přeskočeno", '{"id":"c"}'])


def banka(o: Okno):
    """Výpis z banky: spárování a zápis úhrad"""
    def nahraj():
        o.jdi("banka")
        o.s.locator('input[onchange*="bankSoubor"]').set_input_files(VYPIS)
        o.hlaska("Načteno 3 pohybů")
    nahraj()
    stejne("spárované platby", o.karta("Spárováno k zapsání"), "2")
    stejne("příchozí bez dokladu", o.karta("Příchozí bez dokladu"), "1")
    o.tlacitko("Zapsat zaškrtnuté úhrady")
    o.hlaska("Zapsáno 2 úhrad")
    stejne("úhrada faktury 202612003", [u["castka"] for u in o.doklad("202612003")["uhrady"]], [121000])
    nahraj()
    stejne("stejný výpis podruhé", [o.karta("Spárováno k zapsání"), o.karta("Už zapsáno dříve")], ["0", "2"])


def znacka(o: Okno):
    """Značka jen na vybraných fakturách: nastavení, faktura z návrhu, dobropis, běžná faktura"""
    PRUH = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI4IiBoZWlnaHQ9IjgiLz4="
    def na_fakture(cislo, se_znackou, kde, nazev="Zelená <ukázka> & syn", mail="zahrada@example.com"):
        o.jdi("vydana", cislo)
        papir = o.s.locator(".paper")
        t = papir.locator(".pa > div").first.inner_text()  # údaje dodavatele
        stejne(kde + ", dodavatel", t.split("\n")[:2], ["Dodavatel", "Jan Testovací"])
        obecny = "jan.testovaci@example.com"
        ma_byt = {"12345679": True, f"provozovatel značky {nazev}": se_znackou, mail: se_znackou, obecny: not se_znackou}
        stejne(kde, {x: x in t for x in ma_byt}, ma_byt)
        stejne(kde + ", logo", papir.locator(".plogo").count(), 0 if se_znackou else 1)  # logo má jen firma, ne značka
        isdoc = ET.fromstring(o.stahni("ISDOC")[1]).find(".//{*}AccountingSupplierParty")
        stejne(kde + ", ISDOC", [isdoc.find(".//{*}PartyName/{*}Name").text, isdoc.find(".//{*}ElectronicMail").text], ["Jan Testovací", mail if se_znackou else obecny])
        return o.doklad(cislo)
    def uloz(cislo):
        o.s.locator("#form").get_by_role("button", name=re.compile("^Uložit (fakturu|doklad)$")).click()
        o.hlaska(f"Doklad {cislo} uložen")
    prepinac = o.s.locator('[data-k="znacka"]')
    # nastavení: značka se uloží, firma zůstane beze změny
    firma = o.s.evaluate("JSON.parse(JSON.stringify(Store.firma()))")
    o.s.evaluate("l => saveNast({faktura: {logo: l}})", PRUH)
    o.jdi("nastaveni")
    karta = o.s.locator("#s-znacka")
    karta.locator('[data-k="nazev"]').fill("Zelená <ukázka> & syn")
    karta.locator('[data-k="email"]').fill("zahrada")
    karta.get_by_role("button", name="Uložit značku").click()
    o.hlaska("E-mail značky není platný")
    karta.locator('[data-k="email"]').fill("zahrada@example.com")
    karta.get_by_role("button", name="Uložit značku").click()
    o.hlaska("Značka uložena")
    o.tlacitko("Uložit firmu a účty")
    o.hlaska("Uloženo")
    stejne("firma po uložení", o.s.evaluate("Store.firma()"), {**firma, "znacka": {"nazev": "Zelená <ukázka> & syn", "email": "zahrada@example.com", "telefon": ""}})
    # faktura z návrhu má značku sama
    o.s.evaluate("A.zNavrhu('20279999', 1)")
    stejne("přepínač u návrhu", prepinac.is_checked(), True)
    uloz("202701001")
    stejne("částka se značkou", na_fakture("202701001", True, "faktura z návrhu")["soucty"]["celkem"], 6000)
    if not o.stahni("Stáhnout PDF")[1].startswith(b"%PDF"):
        raise AssertionError("PDF faktury se značkou není platné")
    podpis = o.s.evaluate("vypln('{firma}', Store.get('202701001', 'vydana'))")
    stejne("podpis v e-mailu", podpis, "Jan Testovací\nZelená <ukázka> & syn")
    # běžná nová faktura značku nemá, dokud ji člověk nezapne; dobropis a kopie ji převezmou
    o.s.evaluate("A.novaVydana()")
    stejne("přepínač u nové faktury", prepinac.is_checked(), False)
    o.s.evaluate("A.kopie('202612005')")
    stejne("přepínač u kopie běžné faktury", prepinac.is_checked(), False)
    uloz("202701002")
    stejne("údaj o značce v běžné faktuře", "znacka" in na_fakture("202701002", False, "běžná faktura"), False)
    o.s.evaluate("A.kopie('202612005')")
    o.s.locator("label.sw", has=prepinac).click()
    uloz("202701003")
    na_fakture("202701003", True, "značka zapnutá ručně")
    o.s.evaluate("A.dobropis('202701003')")
    stejne("přepínač u dobropisu", prepinac.is_checked(), True)
    o.s.locator('[data-k="duvod"]').fill("Sleva")
    uloz("202701004")
    # zrušení značky v Nastavení vystavené faktury nezmění, ani když se upraví
    o.jdi("nastaveni")
    for pole in ("nazev", "email"):
        karta.locator(f'[data-k="{pole}"]').fill("")
    karta.get_by_role("button", name="Uložit značku").click()
    o.hlaska("Značka zrušena")
    na_fakture("202701004", True, "dobropis po zrušení značky")
    o.s.evaluate("A.upravVydanou('202701001')")
    uloz("202701001")
    na_fakture("202701001", True, "upravená faktura po zrušení značky")
    o.s.evaluate("A.novaVydana()")
    stejne("přepínač bez nastavené značky", prepinac.count(), 0)


def zaloha_cela(o: Okno):
    """Zálohová faktura zaplacená najednou: není v DPH ani příjmech, po zaplacení z ní vznikne faktura"""
    pred = o.podani("2027_01")
    o.jdi("zalohy")
    o.tlacitko("+ Nová zálohová faktura")
    o.s.locator('[data-k="odberatel"]').select_option(label="Eva Příkladná")
    o.polozka(0, "Záloha na projekt", "3000", typ="s_dph")
    stejne("pole pro DUZP u zálohy", o.s.locator('[data-k="duzp"]').count(), 0)
    o.uloz("82027001")
    papir = o.s.locator(".paper").inner_text()
    stejne("text na záloze", ["není daňový doklad" in papir, "Zálohová faktura" in papir, "Datum zdan. plnění" in papir], [True, True, False])
    qr = o.s.locator(".pqr").get_attribute("data-qr") or ""
    stejne("QR platba na záloze", ["AM:3000.00" in qr, "X-VS:82027001" in qr, "MSG:Zaloha 82027001" in qr], [True, True, True])
    stejne("záloha mezi daňovými doklady", o.s.evaluate("Store.docs().length"), 10)
    stejne("DPH se zálohou nezmění", o.podani("2027_01"), pred)
    if not o.stahni("Stáhnout PDF")[1].startswith(b"%PDF"):
        raise AssertionError("PDF zálohové faktury není platné")
    stejne("ISDOC zálohy", ET.fromstring(o.stahni("ISDOC")[1]).find("{*}DocumentType").text, "4")
    # po zaplacení aplikace hlídá lhůtu 15 dnů a DPH
    o.uhrada("zaloha", "82027001", "2027-01-18", "3000")
    stejne("stav po zaplacení", o.stav("82027001"), "bez_dokladu")
    o.jdi("prehled")
    if "82027001 Eva Příkladná – daňový doklad vystav do 02.02.2027" not in o.text():
        raise AssertionError("v přehledu chybí lhůta pro daňový doklad k záloze")
    o.s.evaluate("dphMonth = '2027_01'")
    o.jdi("dph")
    if "k zálohové faktuře 82027001 nemá daňový doklad" not in o.text():
        raise AssertionError("v DPH chybí upozornění na zálohu bez dokladu")
    o.jdi("zaloha", "82027001")
    o.tlacitko("Vystavit fakturu na celou částku")
    o.uloz("202701001")
    d = o.doklad("202701001")
    stejne("faktura ze zálohy", [d["soucty"]["celkem"], d["duzp"], d["vs"], d["k_zaloze"], d["uhrazeno_pri_vystaveni"], d["text"]], [3000, "2027-01-18", "82027001", "82027001", "2027-01-18", ""])
    stejne("QR kódy a výzva neplatit", [o.s.locator(".pqr").count(), "neplaťte" in o.text()], [0, True])
    stejne("stavy", [o.stav("82027001"), o.stav("202701001")], ["vyuctovano", "uhrazeno"])
    stejne("příjem roku 2027", o.s.evaluate("danPrijmy(2027, 60).radky.map(r => [r.cislo, r.zaklad])"), [["202701001", 2479.34]])
    # stejná platba ve výpisu z banky už se podruhé nenabídne, druhá skutečná platba ano
    tx = "[1, 2].map(i => ({id: 'b' + i, datum: '2027-01-18', castka: 3000, mena: 'CZK', vs: '82027001'}))"
    stejne("výpis z banky", o.s.evaluate(f"Banka.match({tx}, bankDoklady()).map(b => b.stav)"), ["hotovo", "nenalezeno"])
    o.jdi("zaloha", "82027001")
    o.tlacitko("Storno")
    o.hlaska("Ze zálohové faktury už vznikl doklad 202701001")
    o.jdi("vydana", "202701001")
    o.tlacitko("Storno")
    o.tlacitko("Ano, stornovat")
    o.hlaska("Doklad stornován")
    stejne("záloha po stornu faktury", o.stav("82027001"), "bez_dokladu")


def zaloha_po_castech(o: Okno):
    """Záloha na dvě platby: daňové doklady k platbám, vyúčtování s doplatkem, bez doplatku a s přeplatkem, DPH"""
    o.jdi("zalohy")
    o.tlacitko("+ Nová zálohová faktura")
    o.s.locator('[data-k="odberatel"]').select_option(label="Vzorová firma s.r.o.")
    o.polozka(0, "Projekt", "10000")
    o.tlacitko("+ položka")
    o.polozka(1, "Tisk", "1000", "12")
    o.uloz("82027001")  # 12 100 + 1 120 = 13 220
    # první platbu zapíše banka podle variabilního symbolu
    o.s.evaluate("bankZpracuj([{id: 'p1', datum: '2026-12-28', castka: 5000, mena: 'CZK', vs: '82027001'}]); go('banka')")
    stejne("platba spárovaná se zálohou, ale jen k potvrzení (částečná)", o.s.evaluate("bank.map(b => [b.stav, b.doc.cislo, b.jiste])"), [["navrh", "82027001", False]])
    o.s.evaluate("bank[0].ok = true")
    o.tlacitko("Zapsat zaškrtnuté úhrady")
    o.hlaska("K zaplacené záloze 82027001 vystav daňový doklad")
    o.jdi("zaloha", "82027001")
    stejne("faktura na celou částku u částečné platby", o.s.get_by_role("button", name="Vystavit fakturu na celou částku").count(), 0)
    prosinec = o.podani("2026_12")[0]
    o.tlacitko("Daňový doklad k platbě 28.12.2026", presne=False)
    o.uloz("202701001")
    # 5 000 v poměru 12 100 : 1 120 = 4 576,40 (DPH 794,25) a 423,60 (DPH 45,39)
    d = o.doklad("202701001")
    stejne("doklad k první platbě", [(p["sazba"], p["celkem"], p["dph"]) for p in d["polozky"]] + [d["druh"], d["duzp"], d["k_zaloze"]], [(21, 4576.4, 794.25), (12, 423.6, 45.39), "platba", "2026-12-28", "82027001"])
    papir = o.s.locator(".paper").inner_text()
    stejne("doklad k platbě na papíře", ["Daňový doklad k platbě" in papir, "Den přijetí platby" in papir, "neplaťte" in papir, "Datum splatnosti" in papir], [True, True, True, False])
    po = o.podani("2026_12")[0]
    # 19 941,32 + 794,25 = 20 735,57; přiznání zaokrouhluje až celý řádek
    stejne("DPH ze zálohy patří do prosince", [prosinec["dan23"], prosinec["dan5"], po["dan23"], po["dan5"]], [19941, 0, 20736, 45])
    o.uhrada("zaloha", "82027001", "2027-01-05", "8220")
    o.s.evaluate("A.zalohaVyuctovat('82027001')")
    o.hlaska("Nejdřív vystav daňový doklad k přijaté platbě")
    o.tlacitko("Daňový doklad k platbě 05.01.2027", presne=False)
    o.uloz("202701002")  # 7 523,60 (DPH 1 305,75) a 696,40 (DPH 74,61)
    stejne("doklad k druhé platbě", [(p["celkem"], p["dph"]) for p in o.doklad("202701002")["polozky"]], [(7523.6, 1305.75), (696.4, 74.61)])
    stejne("stav zálohy", o.stav("82027001"), "k_vyuctovani")

    def vyuctuj(cena, cislo):
        o.jdi("zaloha", "82027001")
        o.tlacitko("Vyúčtovat konečnou fakturou")
        o.polozka(0, "Projekt", cena)
        stejne("odběratel je zamčený", o.s.locator('[data-k="odberatel"]').is_disabled(), True)
        o.uloz(cislo)
        return o.doklad(cislo)

    def stornuj(cislo):
        o.jdi("vydana", cislo)
        o.tlacitko("Storno")
        o.tlacitko("Ano, stornovat")
        o.hlaska("Doklad stornován")

    # stejná cena: všechno pokryly zálohy
    d = vyuctuj("10000", "202701003")
    stejne("vyúčtování bez doplatku", [d["soucty"][k] for k in ("zaklad", "dph", "celkem")] + [len(d["polozky"]), o.stav("202701003")], [0, 0, 0, 6, "uhrazeno"])
    if "uhrazená zálohou – neplaťte" not in o.text():
        raise AssertionError("na vyúčtování bez doplatku chybí, že se nic neplatí")
    stejne("QR kód u nulového vyúčtování", o.s.locator(".pqr").count(), 0)
    z, a4, a5 = o.podani("2027_01")
    stejne("leden: jen druhá platba, nulové vyúčtování se nevykazuje", [z["dan23"], z["dan5"], a4, a5], [1306, 75, [], [("6217.85", "1305.75", "621.79", "74.61")]])
    o.jdi("vydana", "202701001")
    o.tlacitko("Storno")
    o.hlaska("Záloha je už odečtená na konečné faktuře 202701003")
    stornuj("202701003")
    # vyšší cena: doplatek 2 000 + DPH 420
    d = vyuctuj("12000", "202701004")
    stejne("vyúčtování s doplatkem", [d["soucty"][k] for k in ("zaklad", "dph", "celkem")] + [d["vs"], o.stav("202701004")], [2000, 420, 2420, "202701004", "neuhrazeno"])
    if "AM:2420.00" not in (o.s.locator(".pqr").get_attribute("data-qr") or ""):
        raise AssertionError("QR platba na vyúčtování nemá částku doplatku")
    o.s.evaluate("A.upravVydanou('202701004')")
    o.uloz("202701004")
    stejne("úprava vyúčtování nezmění odečet", o.doklad("202701004")["soucty"]["celkem"], 2420)
    o.s.evaluate("A.kopie('202701004')")
    stejne("kopie vyúčtování nemá odečtené zálohy", [o.s.evaluate("F.items.length"), o.s.evaluate("F.k_zaloze || ''")], [2, ""])
    stornuj("202701004")
    # nižší cena: přeplatek 1 000 + DPH 210 se vrací
    d = vyuctuj("9000", "202701005")
    stejne("vyúčtování s přeplatkem", [d["soucty"]["celkem"], o.stav("202701005"), "K vrácení" in o.s.locator(".paper").inner_text()], [-1210, "k_vraceni", True])
    stejne("příjem ze záloh a vyúčtování před vrácením", o.s.evaluate("danPrijmy(2027, 60).radky.map(r => r.cislo)"), ["202701002"])


def dobropis_a_storno(o: Okno):
    """Dobropis: povinný důvod, strop, zápočet s neuhrazenou fakturou, kontrolní hlášení; storno"""
    o.jdi("vydana", "202612003")
    o.tlacitko("Dobropis")
    stejne("předvyplněné vrácení celé ceny", o.s.evaluate("formSums()[1].celkem"), -121000)
    o.tlacitko("Uložit doklad")
    o.hlaska("Vyplň důvod opravy")
    o.vypln(duvod="Sleva po reklamaci")
    o.s.locator("#sniz").fill("130000")
    o.tlacitko("Snížit jen o tuto částku")
    o.hlaska("zbývá jen 121")
    o.s.locator("#sniz").fill("12100")
    o.tlacitko("Snížit jen o tuto částku")
    o.uloz("202701001")
    d = o.doklad("202701001")
    stejne("dobropis", [d["druh"], d["k_dokladu"], d["duvod"], *(d["soucty"][k] for k in ("zaklad", "dph", "celkem"))], ["dobropis", "202612003", "Sleva po reklamaci", -10000, -2100, -12100])
    papir = re.sub(r"[\u00a0\u202f]", " ", o.s.locator(".paper").inner_text())
    stejne("dobropis na papíře", ["Důvod opravy: Sleva po reklamaci" in papir, "12 100,00 Kč je započteno s dokladem 202612003" in papir, "Den důvodu opravy" in papir], [True, True, True])
    stejne("po zápočtu", [o.stav("202701001"), o.stav("202612003"), o.s.evaluate("Banka.chybi(Store.get('202612003', 'vydana'))")], ["uhrazeno", "castecne", 108900])
    stejne("zápočet příjem nemění", o.s.evaluate("Math.round(danPrijmy(2027, 60).radky.reduce((s, r) => s + r.zaklad, 0) * 100)"), 0)
    # druhý, malý dobropis k velké faktuře jde do A.5 podle vlastní částky, první do A.4; rozhoduje den odeslání
    o.s.evaluate("A.dobropis('202612003')")
    stejne("nabídne jen zbytek", o.s.evaluate("formSums()[1].celkem"), -108900)
    o.vypln(duvod="Chybná cena", duzp="2027-01-10", datum_uplatneni="2027-02-03")
    o.s.locator("#sniz").fill("1210")
    o.tlacitko("Snížit jen o tuto částku")
    o.uloz("202701002")
    stejne("leden: velký dobropis v A.4", o.podani("2027_01")[1:], ([("202701001", "-10000.00", "20.01.2027")], []))
    stejne("únor: malý dobropis v A.5", o.podani("2027_02")[1:], ([], [("-1000.00", "-210.00", "0", "0")]))
    # úprava dobropisu přepočítá zápočet, storno ho zruší
    o.s.evaluate("A.upravVydanou('202701002')")
    o.s.locator("#sniz").fill("2420")
    o.tlacitko("Snížit jen o tuto částku")
    o.uloz("202701002")
    stejne("zápočet po úpravě", o.s.evaluate("Banka.chybi(Store.get('202612003', 'vydana'))"), 106480)
    o.jdi("vydana", "202612003")
    o.tlacitko("Storno")
    o.hlaska("K dokladu je vystavený dobropis")
    for c in ("202701001", "202701002"):
        o.jdi("vydana", c)
        o.tlacitko("Storno")
        o.tlacitko("Ano, stornovat")
        o.s.wait_for_function("c => Store.get(c, 'vydana').storno", arg=c)
    stejne("faktura po stornu dobropisů", [o.stav("202612003"), o.doklad("202612003")["uhrady"]], ["po", []])
    o.jdi("vydana", "202612003")
    o.tlacitko("Storno")
    o.tlacitko("Ano, stornovat")
    o.hlaska("Doklad stornován")
    stejne("storno", o.doklad("202612003").get("storno"), True)


def isdoc_eur(o: Okno):
    """ISDOC faktury v eurech: pořadí částek podle schématu 6.0.2"""
    o.jdi("vydana", "202612004")
    x = ET.fromstring(o.stahni("ISDOC")[1])
    souhrn = [(p.tag.split("}")[1], p.text) for p in x.find("{*}LegalMonetaryTotal")]
    stejne("souhrn", souhrn[:2] + souhrn[-2:], [("TaxExclusiveAmount", "98000.00"), ("TaxExclusiveAmountCurr", "4000.00"), ("PayableAmount", "98000.00"), ("PayableAmountCurr", "4000.00")])
    stejne("daně", [p.tag.split("}")[1] for p in x.find("{*}TaxTotal")][-2:], ["TaxAmountCurr", "TaxAmount"])


def okraje(o: Okno):
    """QR kód se vejde na stránku ve všech jazycích"""
    for c in ("202612003", "202612004"):
        for jazyk in ("cs", "en", "de"):
            presah = o.s.evaluate("""([c, j]) => { const p = Object.keys(Store.files).find(p => p.endsWith('/' + c + '.json')); Store.files[p].jazyk = j; go('vydana', c);
              const pravy = s => document.querySelector(s).getBoundingClientRect().right; return Math.round(pravy('.pqr') - pravy('.pi')); }""", [c, jazyk])
            stejne(f"faktura {c}, {jazyk}: přesah QR kódu v bodech", presah, 0)


def texty_emailu(o: Okno):
    """Text e-mailu odpovídá druhu dokladu ve všech jazycích"""
    r = o.s.evaluate("""() => { const p = {soucty: {celkem: -1210}, mena: 'CZK', splatnost: '2027-02-03', k_dokladu: '202701001', duvod: 'Sleva $& 5 %', uhrady: []}, out = {};
      const druhy = {zaloha: {typ: 'zaloha', soucty: {celkem: 1210}, polozky: []}, platba: {druh: 'platba', soucty: {celkem: 1210}}, dobropis: {druh: 'dobropis'}, uhrazeno: {soucty: {celkem: 1210}, uhrady: [{castka: 1210}]}, faktura: {soucty: {celkem: 1210}}};
      for (const j of Object.keys(L10N)) for (const k in druhy) { const d = {...p, cislo: '7' + k, typ: 'vydana', ...druhy[k]}; out[j + ' ' + k] = mailTexty(d, L10N[j]).map(x => vypln(x, d)); } return out; }""")
    for kde, (predmet, text) in r.items():
        text = re.sub(r"[\u00a0\u202f]", " ", text)
        druh = kde.split()[1]
        stejne(f"{kde}: číslo v předmětu, nevyplněné místo, částka", ["7" + druh in predmet, "{" in predmet + text, "1 210,00 Kč" in text], [True, False, druh != "uhrazeno"])
        stejne(f"{kde}: důvod opravy", "Sleva $& 5 %" in text, druh == "dobropis")
    stejne("česky", ["Cena se snižuje o" in r["cs dobropis"][1], "nic dalšího neplaťte" in r["cs uhrazeno"][1], "se splatností 03.02.2027" in r["cs faktura"][1]], [True, True, True])


def vraceni_penez(o: Okno):
    """Dobropis k zaplacené faktuře: vrácení peněz se hlídá, páruje z banky a sníží příjem"""
    o.jdi("vydana", "202612005")
    o.tlacitko("Dobropis")
    stejne("zápočet se u zaplacené faktury nenabízí", o.s.locator('[data-k="zapocist"]').count(), 0)
    o.vypln(duvod="Sleva po reklamaci")
    o.s.locator("#sniz").fill("605")
    o.tlacitko("Snížit jen o tuto částku")
    o.uloz("202701001")
    stejne("stav", o.stav("202701001"), "k_vraceni")
    o.jdi("prehled")
    if not re.search(r"Vrátit peníze – 202701001 Eva Příkladná\s*605,00 Kč", o.text()):
        raise AssertionError("v přehledu chybí úkol vrátit peníze")
    stejne("nevrácené peníze příjem nesnižují", o.s.evaluate("danPrijmy(2027, 60).prijmy"), 0)
    # odchozí platba s variabilním symbolem původní faktury patří k dobropisu, příchozí ne
    o.s.evaluate("bankZpracuj([{id: 'v1', datum: '2027-01-19', castka: -605, mena: 'CZK', vs: '202612005'}, {id: 'v2', datum: '2027-01-19', castka: 605, mena: 'CZK', vs: '202612005'}]); go('banka')")
    stejne("párování vratky", o.s.evaluate("bank.map(b => [b.stav, (b.doc || {}).cislo || ''])"), [["navrh", "202701001"], ["nenalezeno", ""]])
    o.tlacitko("Zapsat zaškrtnuté úhrady")
    o.hlaska("Zapsáno 1 úhrad")
    stejne("po vrácení", [o.stav("202701001"), [u["castka"] for u in o.doklad("202701001")["uhrady"]], o.s.evaluate("danPrijmy(2027, 60).prijmy")], ["uhrazeno", [-605], -500])


def navrhy_dalsi(o: Okno):
    """Návrh dobropisu a návrh faktury na splatnost"""
    spolecne = {"format": "fakturace-navrh/1", "stav": "navrh", "vytvoreno": "2027-01-20T09:00:00"}
    dob = {**spolecne, "druh": "dobropis", "id": "20279999-D1", "k_dokladu": "202701001", "castka": 1210, "duvod": "Sleva po <b>reklamaci</b>", "duzp": "2027-01-19", "vraceno": [{"datum": "2027-01-19", "castka": 1210}]}
    provize = {**spolecne, "id": "20279998-P", "odberatel": {"nazev": "Vzorová firma s.r.o.", "ico": "00000019", "ulice": "Vzorová 1", "mesto": "Praha"}, "polozky": [{"nazev": "Provize", "mnozstvi": 1, "cena": 5000, "typ_ceny": "bez_dph", "sazba": 21}],
               "celkem": 6050, "duzp": "2027-01-18", "splatnost_dni": 14, "vs": "20279998"}
    vloz = "l => { for (const n of l) Store.files['k_vystaveni/' + n.id + '.json'] = n; go('vydane'); }"
    radek = lambda id_: o.s.locator("tr", has_text=id_).first
    o.s.evaluate("A.zNavrhu('20279999', 1)")
    o.uloz("202701001")
    chybne = [{**dob, "id": "X1", "k_dokladu": "202612005"}, {**dob, "id": "X2", "castka": 7000}, {**dob, "id": "X3", "duvod": ""}, {**dob, "id": "X4", "duzp": "2027-02-01"}, {**provize, "id": "X5", "splatnost_dni": 0}, {**provize, "id": "X6", "duzp": ""}]
    o.s.evaluate(vloz, [dob, provize] + chybne)
    for id_, chyba in (("X1", "nevznikl z návrhu"), ("X2", "je vyšší než"), ("X3", "chybí důvod"), ("X4", "chybné datum"), ("X5", "není plně uhrazen"), ("X6", "chybí datum zdanitelného")):
        stejne(f"chybný návrh {id_}", [radek(id_).get_by_role("button", name="Vystavit").is_disabled(), chyba in radek(id_).inner_text()], [True, True])
    stejne("značka nezaplacené faktury", "nezaplaceno" in radek("20279998-P").inner_text(), True)
    radek("20279999-D1").get_by_role("button", name="Vystavit").click()
    o.uloz("202701002")
    d = o.doklad("202701002")
    stejne("dobropis z návrhu", [d["druh"], d["k_dokladu"], d["duvod"], d["soucty"]["zaklad"], d["soucty"]["celkem"], d["duzp"], d["uhrady"], o.stav("202701002")],
           ["dobropis", "202701001", "Sleva po <b>reklamaci</b>", -1000, -1210, "2027-01-19", [{"datum": "2027-01-19", "castka": -1210}], "uhrazeno"])
    stejne("stav návrhu dobropisu", o.s.evaluate("[Store.files['k_vystaveni/20279999-D1.json'].stav, Store.files['k_vystaveni/20279999-D1.json'].cislo]"), ["vystaveno", "202701002"])
    o.jdi("vydane")
    radek("20279998-P").get_by_role("button", name="Vystavit").click()
    if "zatím není zaplacená" not in o.text():
        raise AssertionError("nad formulářem chybí, že faktura není zaplacená")
    o.uloz("202701003")
    d = o.doklad("202701003")
    stejne("faktura na splatnost", [d["soucty"]["celkem"], d["duzp"], d["splatnost"], d["uhrady"], d["vs"], o.stav("202701003"), o.s.locator(".pqr").count()], [6050, "2027-01-18", "2027-02-03", [], "20279998", "neuhrazeno", 1])


def odberatele(o: Okno):
    """Seznam odběratelů: obrat, neuhrazeno, filtry a export"""
    o.jdi("kontakty")
    def seznam(druh):
        o.s.locator("#main select").select_option(druh)
        return [re.sub(r"[\u00a0\u202f]", " ", t).split("\t") for t in o.s.locator("#list tbody tr").all_inner_texts()]
    stejne("odběratelé", [(r[0].split()[0], r[3], r[4], r[5]) for r in seznam("odberatele")],
           [("Eva", "1", "4 958,68 Kč", ""), ("Muster", "1", "98 000,00 Kč", ""), ("Vzorová", "4", "590 000,00 Kč", "121 000,00 Kč")])
    stejne("s neuhrazenou fakturou", [r[0] for r in seznam("dluh")], ["Vzorová firma s.r.o."])
    stejne("dodavatelé bez kontaktu", len(seznam("dodavatele")), 0)
    seznam("odberatele")
    nazev, csv = o.stahni("Export CSV")
    stejne("export", [nazev, csv.decode("utf-8-sig").splitlines()[3].split(";")[8:]], ["odberatele-2027-01-20.csv", ["4", "590000", "121000", "2026-12-22"]])
    # přejmenovaná firma o své doklady nepřijde
    o.s.evaluate("Store.files['kontakty/00000019.json'].nazev = 'Nový název s.r.o.'; A.kontakt('00000019')")
    stejne("detail po přejmenování", [o.karta("Vyfakturováno celkem"), o.karta("Neuhrazeno")], ["590 000,00 Kč", "121 000,00 Kč"])


# Vymyšlený Google Disk v paměti stránky: složky, soubory, vyhledávání, čtení, zápis a koš. Aplikace s ním pracuje stejně jako se skutečným.
DISK = r"""agent => { let n = 0; const S = 'application/vnd.google-apps.folder', D = window.D = {soubory: {}, cteno: [], zapsano: []}, J = x => new Response(JSON.stringify(x)), cas = () => 'c' + ++n;
  D.uloz = (parent, name, body, mimeType = 'application/json', id = 'i' + ++n) => D.soubory[id] = {id, name, parents: [parent], mimeType, body, modifiedTime: cas()};
  D.cesta = f => { const r = D.soubory[f.parents[0]]; return (r ? D.cesta(r) + '/' : '') + f.name; };
  D.cesty = pre => Object.values(D.soubory).filter(f => f.mimeType !== S && !f.trashed).map(D.cesta).filter(c => c.startsWith(pre)).sort();
  D.uloz('nic', '_Fakturace', null, S, 'koren'); D.uloz('koren', 'data', null, S, 'data'); D.uloz('cizi', 'Doklady', null, S, 'slozka-agenta-1');
  for (const [jmeno, obsah] of Object.entries(agent)) D.uloz('slozka-agenta-1', jmeno, typeof obsah === 'string' ? obsah : JSON.stringify(obsah));
  G.token = 'x'; G.exp = Date.now() + 1e9; cfg.clientId = 'x'; cfg.folderId = 'data';
  window.gfetch = async (url, opt = {}) => { const u = new URL(url), id = u.pathname.split('/').pop(), f = D.soubory[id], q = u.searchParams.get('q');
    if (q) { const rodic = (q.match(/^'([^']+)' in parents/) || [])[1], jmeno = (q.match(/name='([^']+)'/) || [])[1]; if (rodic && !D.soubory[rodic]) throw new Error('Google Disk 404: File not found');
      return J({files: Object.values(D.soubory).filter(f => !f.trashed && (!rodic || f.parents[0] === rodic) && (!jmeno || f.name === jmeno) && (!q.includes('mimeType=') || f.mimeType === S)).map(f => ({id: f.id, name: f.name, mimeType: f.mimeType, modifiedTime: f.modifiedTime, size: f.body ? String(f.body.length) : undefined}))}); }
    if (!opt.method) { if (u.searchParams.get('alt')) { D.cteno.push(D.cesta(f)); return new Response(f.body); } return J({parents: f.parents}); }
    if (opt.method === 'POST' && !u.pathname.includes('/upload/')) { const j = JSON.parse(opt.body); return J(D.uloz(j.parents[0], j.name, null, S)); }
    if (opt.method === 'POST') { const t = (opt.body instanceof Blob ? await opt.body.text() : opt.body).split('\r\n\r\n'), j = JSON.parse(t[1].split('\r\n--')[0]), x = D.uloz(j.parents[0], j.name, t[2].split('\r\n--')[0], j.mimeType); D.zapsano.push(D.cesta(x)); return J(x); }
    D.zapsano.push(D.cesta(f)); if (u.pathname.includes('/upload/')) { f.body = opt.body; f.modifiedTime = cas(); } else Object.assign(f, JSON.parse(opt.body)); return J(f); }; }"""


def slozka_agenta(o: Okno):
    """PDF pro agenta: na Disku má zvlášť jen doklady z návrhů, ostatní faktury jen v archivu"""
    o.s.evaluate(DISK, {})
    o.s.evaluate("A.zNavrhu('20279999', 1)")
    o.uloz("202701001")
    o.s.wait_for_function("D.cesty('_Fakturace/Faktury').length >= 2")
    o.s.evaluate("A.kopie('202612005')")
    o.uloz("202701002")
    o.s.wait_for_function("D.cesty('_Fakturace/Faktury').length >= 3")
    o.s.wait_for_timeout(300)
    stejne("uložená PDF", o.s.evaluate("D.cesty('_Fakturace/Faktury')"), [f"_Fakturace/Faktury {x}.pdf" for x in ("pro agenta/2027/202701001", "vydané/2027/202701001", "vydané/2027/202701002")])


def doklad_agenta(id_: str, cislo: str, druh: str, radky: list, **zmeny) -> dict:
    """Doklad ve tvaru, v jakém ho ukládá agent. Řádek: název, množství, cena s DPH, základ, DPH, případně číslo odečteného dokladu."""
    r = [{"nazev": n, "mnozstvi": m, "jednotka": "ks", "cena": c, "typ_ceny": "s_dph", "sazba": 21, "zaklad": z, "dph": d, "celkem": round(z + d, 2), **({"odpocet": x[0]} if x else {})} for n, m, c, z, d, *x in radky]
    s = {k: round(sum(x[k] for x in r), 2) for k in ("zaklad", "dph", "celkem")}
    return {"format": "fakturace-doklad/1", "stav": "vystaveno", "druh": druh, "cislo": cislo, "rok": "2027", "datum_vystaveni": "2027-01-15", "vystavil": "agent", "test": False,
            "dodavatel": {"nazev": "Jan Testovací", "ulice": "Zkušební 1", "mesto": "Vzorov", "psc": "100 00", "ico": "12345679", "dic": "CZ12345679"}, "znacka": "Vzorová zahrada", "email": "info@example.com", "telefon": "",
            "id": id_, "vytvoreno": "2027-01-15T08:00:00+01:00", "objednavka": id_[:8], "vs": id_[:8], "popis": "Vizualizace zahrady " + id_[:8], "text": "Vizualizace zahrady.",
            "odberatel": {"nazev": "Karel Vymyšlený", "ulice": "Zahradní 5", "mesto": "Vzorov", "psc": "10000", "stat": "CZ", "ico": "", "dic": "", "email": "karel@example.com"},
            "ucet": {"cislo": "19-2000145399/0800", "iban": "CZ6508000000192000145399"}, "duzp": "2027-01-12", "mena": "CZK", "radky": r, "soucty": s, "celkem": s["celkem"], "uhrady": [], "splatnost": "2027-01-15", **zmeny}


FIRMA_AGENTA = {"nazev": "Vzorová firma s.r.o.", "ulice": "Jiná 9", "mesto": "Jinov", "psc": "20000", "stat": "CZ", "ico": "00000019", "dic": "CZ00000019", "email": "jiny@example.com"}
FAKTURA_AGENTA = doklad_agenta("20270009", "ZP270001", "faktura", [("Návrh zahrady", 1, 4990, 4123.97, 866.03), ("Další pohled", 1, 1500, 1239.67, 260.33)],
                               uhrady=[{"datum": "2027-01-08", "castka": 1490}, {"datum": "2027-01-12", "castka": 5000}])


def doklady_agenta(o: Okno):
    """Doklady agenta: načtení ze složky jen ke čtení, DPH, ověření plateb výpisem, změněný soubor"""
    zaklad = {m: o.podani(m) for m in ("2026_12", "2027_01")}
    firma = {"odberatel": FIRMA_AGENTA, "datum_vystaveni": "2027-01-04", "splatnost": "2027-01-04"}
    vse = [FAKTURA_AGENTA,
           doklad_agenta("20270008", "ZP270002", "platba", [("Návrh zahrady", 1, 12100, 10000, 2100)], **firma, duzp="2026-12-30", uhrady=[{"datum": "2026-12-30", "castka": 12100}]),
           doklad_agenta("20270008-V1", "ZP270003", "vyuctovani", [("Návrh zahrady", 1, 12100, 10000, 2100), ("Odpočet přijaté platby – daňový doklad č. ZP270002", -1, 12100, -10000, -2100, "ZP270002")], **firma, duzp="2027-01-04", k_dokladum=["ZP270002"]),
           doklad_agenta("20270009-D1", "ZP270004", "dobropis", [("Sleva z reklamace", -1, 649, -536.36, -112.64)], duzp="2027-01-14", k_dokladu="ZP270001", duvod="Sleva z reklamace", uhrady=[{"datum": "2027-01-15", "castka": 649}]),
           doklad_agenta("20270008-P", "ZP270005", "faktura", [("Provize", 1, 6050, 5000, 1050)], odberatel=FIRMA_AGENTA, duzp="2027-01-13", splatnost="2027-02-14", splatnost_dni=30, vs="920270008")]
    o.s.evaluate(DISK, {f"{d['id']}.json": d for d in vse} | {"2027.pdf": "x", "poznamka.txt": "x"})
    o.jdi("nastaveni")
    o.s.locator('#s-agent [data-k="slozka"]').fill("https://drive.google.com/file/d/slozka-agenta-1")
    o.s.locator("#s-agent").get_by_role("button", name="Uložit").click()
    o.hlaska("Vlož odkaz na složku")
    o.s.locator('#s-agent [data-k="slozka"]').fill("https://drive.google.com/drive/folders/slozka-agenta-1?usp=sharing")
    o.s.locator("#s-agent").get_by_role("button", name="Uložit").click()
    o.s.wait_for_function("Store.docs().filter(d => d.zdroj === 'agent').length === 5 && !G.busy && !pdfQ.length", timeout=30000)
    stejne("nic nečeká", o.s.evaluate("[agentCeka(), agentHlasky(), dirty.length]"), [[], [], 0])
    d = o.doklad("ZP270001")
    stejne("faktura", [d["soucty"]["zaklad"], d["soucty"]["dph"], d["soucty"]["celkem"], d["duzp"], d["vs"], [u["castka"] for u in d["uhrady"]], d["partner"]["nazev"], d["znacka"]["nazev"], d["ucet"]["cislo"], o.stav("ZP270001")],
           [5363.64, 1126.36, 6490, "2027-01-12", "20270009", [1490, 5000], "Karel Vymyšlený", "Vzorová zahrada", "19-2000145399/0800", "uhrazeno"])
    stejne("stavy ostatních", [o.stav(f"ZP27000{i}") for i in (2, 3, 4, 5)], ["uhrazeno", "uhrazeno", "uhrazeno", "neuhrazeno"])
    # prosinec: platba od firmy nad 10 000 Kč jmenovitě; leden: 5 363,64 + 5 000 − 536,36 a daň 1 126,36 + 1 050 − 112,64, vyúčtovací faktura se nevykazuje
    Z, a4, _ = o.podani("2026_12")
    stejne("DPH prosinec, přírůstek", [Z["obrat23"] - zaklad["2026_12"][0]["obrat23"], Z["dan23"] - zaklad["2026_12"][0]["dan23"], [x for x in a4 if x not in zaklad["2026_12"][1]]], [10000, 2100, [("ZP270002", "10000.00", "30.12.2026")]])
    Z, a4, a5 = o.podani("2027_01")
    stejne("DPH leden", [zaklad["2027_01"][0]["obrat23"], Z["obrat23"], Z["dan23"], a4, a5], [0, 9827, 2064, [], [("9827.28", "2063.72", "0", "0")]])
    stejne("další číslo vlastní řady", o.s.evaluate("nextNumber(Store.nast().rady.vydane, today(), Store.docs().map(d => d.cislo))"), "202701001")
    # do složky agenta se nezapisuje, PDF je jen v archivu a kontakty se jen zakládají
    stejne("zápisy do cizí složky", o.s.evaluate("D.zapsano.filter(c => !c.startsWith('_Fakturace/'))"), [])
    stejne("přečtené soubory agenta", o.s.evaluate("D.cteno.filter(c => c.startsWith('Doklady/')).length"), 5)
    stejne("PDF", o.s.evaluate("D.cesty('_Fakturace/Faktury')"), [f"_Fakturace/Faktury vydané/2027/ZP27000{i}.pdf" for i in range(1, 6)])
    stejne("kontakty", o.s.evaluate("[Store.kontakt('00000019').ulice, Store.kontakt('Karel Vymyšlený').klic, Store.kontakty().length]"), ["Příkladná 2", "agent-20270009", 4])
    # platby se ověří výpisem z banky, jiný den příchozí platby se ohlásí
    o.s.evaluate("dphMonth = '2026_12'; go('dph')")
    if "Platbu k dokladu agenta ZP270002 jsme zatím nenašli" not in o.text():
        raise AssertionError("v DPH chybí upozornění na neověřenou platbu")
    o.jdi("vydana", "ZP270001")
    stejne("neověřená platba a zamčené úpravy", ["platba neověřená" in o.text(), o.s.get_by_role("button", name="Upravit").count(), "zrušit úhrady" in o.text(), o.s.locator(".pqr").count()], [True, 0, False, 0])
    zkontroluj_text(o, "faktura agenta")
    o.s.evaluate("bankZpracuj([[1490, '2027-01-08', '20270009'], [5000, '2027-01-12', '20270009'], [12100, '2027-01-02', '20270008']].map(([castka, datum, vs], i) => ({id: 'b' + i, castka, datum, vs, mena: 'CZK'})))")
    o.hlaska("Na výpisu jsou i platby k 2 dokladům agenta")
    stejne("ověřené platby", o.s.evaluate("[Store.docs().filter(agentNeoverene).length, Store.get('ZP270001', 'vydana').uhrady.map(u => u.banka_id), bank.map(b => b.stav)]"), [0, ["b0", "b1"], ["hotovo"] * 3])
    o.s.evaluate("bank = null; go('dph')")
    if "Doklad ZP270002 uvádí platbu 30.12.2026, na účet ale přišla 02.01.2027." not in o.text():
        raise AssertionError("v DPH chybí upozornění na jiný den platby")
    # dobropis k dokladu agenta: odběratel z původního dokladu, ne z kontaktu; vyúčtovací faktura odkáže na doklad s daní
    o.s.evaluate("Store.files['kontakty/agent-20270009.json'].ulice = 'Po stěhování 1'; A.dobropis('ZP270001')")
    stejne("dobropis nabízí zbytek ceny", o.s.evaluate("Math.round(formSums()[1].celkem * 100)"), -584100)
    o.vypln(duvod="Odstoupení od smlouvy")
    o.uloz("202701001")
    o.s.wait_for_function("!pdfQ.length")  # hláška o uloženém PDF by přepsala tu následující
    stejne("odběratel dobropisu", o.doklad("202701001")["partner"]["ulice"], "Zahradní 5")
    o.s.evaluate("A.dobropis('ZP270003')")
    o.hlaska("Daň je na dokladu k platbě ZP270002")
    stejne("storno odečtené platby", o.s.evaluate("brzdaStorna(Store.get('ZP270002', 'vydana'))"), "Záloha je už odečtená na konečné faktuře ZP270003. Nejdřív stornuj tu.")
    # den odeslání dobropisu od agenta jde opravit, jiný ne
    o.jdi("vydana", "ZP270004")
    o.tlacitko("Změnit den odeslání")
    o.vypln(odeslano="2027-02-01")
    o.tlacitko("Uložit")
    o.hlaska("Zadej den od vystavení")
    o.vypln(odeslano="2027-01-18")
    o.tlacitko("Uložit")
    o.hlaska("Uloženo")
    stejne("den odeslání", o.doklad("ZP270004")["datum_uplatneni"], "2027-01-18")
    # další synchronizace nic znovu nestahuje; změněný soubor zapsaný doklad nezmění, chybějící číslo se ohlásí
    o.s.evaluate("async () => { D.cteno = []; await sync(); }")
    stejne("opakovaná synchronizace", o.s.evaluate("[D.cteno.filter(c => c.startsWith('Doklady/')), agentHlasky()]"), [[], []])
    o.s.evaluate("""async d => { const f = Object.values(D.soubory).find(f => f.name === '20270009.json'); f.body = f.body.replace('Karel Vymyšlený', 'Někdo Jiný'); f.modifiedTime = 'jindy';
      for (const x of d) D.uloz('slozka-agenta-1', x.id + '.json', JSON.stringify(x)); await sync(); go('vydane'); }""", [{**FAKTURA_AGENTA, "id": "20270011", "cislo": "ZP270007"}, {**vse[2], "id": "20270008-V2", "cislo": "ZP270008"}])
    stejne("platba vyúčtovaná podruhé", o.s.evaluate("agentCeka().map(x => [x.cislo, x.chyby.join()])"), [["ZP270008", "vyúčtování nesouhlasí s dokladem k platbě"]])
    stejne("po změně", [o.doklad("ZP270001")["partner"]["nazev"], o.doklad("ZP270007")["vs"], "Soubor 20270009.json se liší od dokladu ZP270001" in o.text(), "V číselné řadě agenta chybí ZP270006" in o.text()], ["Karel Vymyšlený", "20270009", True, True])


def podvrzene_doklady_agenta(o: Okno):
    """Podvržené a chybné doklady agenta: do evidence se nedostanou, nic nespustí a synchronizaci nezastaví"""
    zle = '<img src=x onerror="window.__cizi=1">'
    f = lambda **z: {**json.loads(json.dumps(FAKTURA_AGENTA)), **z}
    radek = lambda **z: f(radky=[{**FAKTURA_AGENTA["radky"][0], **z}, FAKTURA_AGENTA["radky"][1]])
    vadne = {"IČO nebo DIČ dodavatele": f(dodavatel={"ico": "87654321", "dic": "CZ12345679"}), "účet 1234567890/2010": f(ucet={"cislo": "1234567890/2010", "iban": ""}), "chybí jméno nebo adresa": f(odberatel={"nazev": "X"}),
             "chybné datum": f(duzp="2027-01-19", datum_vystaveni="2027-01-25"), "nepatří do řady agenta": f(cislo="202701001"), "už v evidenci je": f(cislo="202612005"), "jiná měna": f(mena="EUR"), "neplatná sazba": radek(sazba=15),
             "částky na dokladu nesouhlasí": radek(zaklad=100, celkem=966.03), "platba nesouhlasí s dokladem": f(uhrady=[{"datum": "2027-01-12", "castka": 5000}]), "chybně zapsaná platba": f(uhrady=[{"datum": zle, "castka": 6490}]),
             "opravovaný doklad 1 v evidenci není": f(druh="dobropis", k_dokladu="1"), "vyúčtování nesouhlasí": f(druh="vyuctovani"), "neznámý druh": f(druh=zle), "není doklad agenta": f(format="jiny/1")}
    vadne["částky na dokladu nesouhlasí "] = doklad_agenta("", "ZP270001", "faktura", [("Návrh zahrady", 1, 6490, 6300, 190)], uhrady=FAKTURA_AGENTA["uhrady"])  # součty sedí, daň ne
    soubory = {f"{20280000 + i}.json": {**d, "id": str(20280000 + i)} for i, d in enumerate(vadne.values())}
    soubory |= {"20290001.json": '{"id":', "20290002.json": json.dumps(f(id="20290002", text="x" * 30000)), "20290003.json": f(id="20270009"), "__proto__.json": f(id="__proto__"), "20290004.json": "5",
                "20290005.json": {**f(id="20290005", cislo="ZP270002", popis=zle, text=zle, vs=zle, objednavka=zle, znacka=zle, email=zle, telefon=zle, duvod=zle), "odberatel": {k: "=" + zle for k in ("nazev", "ulice", "mesto", "psc", "email", "dic", "stat")}},
                "20290006.json": f(id="20290006", cislo="TEST270001", test=True)}
    o.s.evaluate(DISK, soubory)
    o.s.evaluate("saveNast({agent: {slozka: 'slozka-agenta-1'}}).then(() => sync()).then(() => go('vydane'))")
    o.s.wait_for_function("!G.busy && !pdfQ.length && Store.docs().some(d => d.cislo === 'ZP270002')")
    stejne("zapsané doklady", o.s.evaluate("Store.docs().filter(d => d.zdroj === 'agent').map(d => d.cislo)"), ["ZP270002"])
    duvody = o.s.evaluate("Object.fromEntries(agentCeka().map(x => [x.id, x.chyby.join('; ')]))")
    for i, duvod in enumerate(vadne):
        if duvod.strip() not in duvody.get(str(20280000 + i), ""):
            raise AssertionError(f"chybný doklad „{duvod}“: {duvody.get(str(20280000 + i))}")
    stejne("nečitelné a cizí soubory", [duvody.get(f"2029000{i}", "?")[:18] for i in (1, 2, 3, 4)], ["soubor je poškozen"] * 4)
    stejne("jen ty, co mají čekat", sorted(duvody), sorted([str(20280000 + i) for i in range(len(vadne))] + [f"2029000{i}" for i in (1, 2, 3, 4, 6)]))
    for kam, co in (("prehled", None), ("vydane", None), ("kontakty", None), ("dph", None), ("vydana", "ZP270002")):
        o.jdi(kam, co)
        o.s.wait_for_timeout(100)
        zkontroluj_text(o, kam)
    stejne("spuštěný cizí kód", o.s.evaluate("window.__cizi || 0"), 0)
    o.jdi("vydane")
    _, csv = o.stahni("Export CSV")
    stejne("vzorec v exportu", [x for x in csv.decode("utf-8-sig").splitlines() if x.startswith("ZP270002")][0].split(";")[1][:6], '"\'=<im')
    # zkušební doklad se zapíše až po potvrzení a je označený
    o.s.locator("tr", has_text="TEST270001").get_by_role("button", name="Zapsat zkušební doklad").click()
    o.hlaska("Zkušební doklad zapsán")
    stejne("zkušební doklad", [o.doklad("TEST270001")["test"], "TEST" in o.s.locator("#list tr", has_text="TEST270001").inner_text()], [True, True])
    # nedostupná složka synchronizaci nezastaví, jen se ohlásí
    o.s.evaluate("async () => { delete D.soubory['slozka-agenta-1']; await sync(); go('vydane'); }")
    stejne("nedostupná složka", ["Složku s doklady agenta se nepodařilo načíst" in o.text(), o.doklad("ZP270002")["cislo"]], [True, "ZP270002"])


ZKOUSKY = [(zaloha, 1280), (obrazovky, 1280), (obrazovky, 390), (prehled, 1280), (dph, 1280), (dan_z_prijmu, 1280), (nova_faktura, 1280), (faktura_z_navrhu, 1280), (podvrzeny_navrh, 1280), (znacka, 1280),
           (banka, 1280), (zaloha_cela, 1280), (zaloha_po_castech, 1280), (dobropis_a_storno, 1280), (isdoc_eur, 1280), (okraje, 1280), (texty_emailu, 1280), (vraceni_penez, 1280), (navrhy_dalsi, 1280), (odberatele, 1280), (slozka_agenta, 1280),
           (doklady_agenta, 1280), (podvrzene_doklady_agenta, 1280)]


# ---------- spuštění ----------
def verze() -> str:
    m = re.search(r"const VERZE = '([\d.]+)'", APLIKACE.read_text(encoding="utf-8"))
    return m.group(1) if m else "?"


vlakno = threading.local()


def zkus(ktera) -> tuple[str, str]:
    """Jedna zkouška; vrátí její název a chybu (prázdná = prošla). Každé vlákno má svůj prohlížeč."""
    zkouska, sirka = ktera
    nazev = zkouska.__doc__ + (" – telefon" if sirka < 600 else "")
    if not hasattr(vlakno, "b"):
        vlakno.pw = sync_playwright().start()
        vlakno.b = spust_prohlizec(vlakno.pw, okno=False)
    try:
        o = Okno(vlakno.b, sirka)
        try:
            zkouska(o)
        finally:
            o.zavri()
        return nazev, ""
    except (AssertionError, Error, ET.ParseError, LookupError, TypeError, ValueError) as e:
        return nazev, str(e).split("\nCall log")[0].strip()[:400] or type(e).__name__


def zavri_vlakno(_):
    if hasattr(vlakno, "b"):
        vlakno.b.close()
        vlakno.pw.stop()
        del vlakno.b
    time.sleep(0.2)  # aby úklid připadl na každé vlákno


def automaticky(jen: list[str]) -> int:
    zacatek, chyb, celkem = time.time(), 0, 0
    vybrane = [x for x in ZKOUSKY if not jen or any(j in x[0].__name__ for j in jen)]

    def vysledek(nazev: str, chyba: str = ""):
        nonlocal chyb, celkem
        celkem += 1
        chyb += bool(chyba)
        print(("CHYBA  " if chyba else "OK     ") + nazev + (f"\n         {chyba}" if chyba else ""), flush=True)

    if not vybrane:
        sys.exit("Taková zkouška není. Jsou tu: " + ", ".join(dict.fromkeys(x[0].__name__ for x in ZKOUSKY)))
    print(f"Zkouška Fakturace {verze()} na vymyšlených datech\n")
    vypocty = subprocess.Popen(["uvx", "--from", "nodejs-wheel", "node", "--test", *map(str, sorted(TESTY.glob("*.test.mjs")))],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8")
    with ThreadPoolExecutor(4) as vlakna:
        for nazev, chyba in vlakna.map(zkus, vybrane):
            vysledek(nazev, chyba)
        list(vlakna.map(zavri_vlakno, range(4)))
    cizi = provoz - {"GET accounts.google.com"}  # přihlašovací knihovna Google se načítá vždy
    vysledek("Aplikace se bez připojeného Disku nikam nepřipojuje", "pokus o spojení: " + ", ".join(sorted(cizi)) if cizi else "")
    vystup = vypocty.communicate(timeout=120)[0]
    vysledek("Výpočty daní a návrhů faktur (testy/*.test.mjs)", "" if vypocty.returncode == 0 else vystup[-1500:])
    print(f"\n{'VŠE V POŘÁDKU' if not chyb else 'NENAHRÁVAT'}: {celkem - chyb} z {celkem} zkoušek prošlo ({time.time() - zacatek:.0f} s).")
    return 1 if chyb else 0


def ukaz() -> int:
    slozka = Path(tempfile.mkdtemp(prefix="fakturace-zkouska-"))
    print(f"Fakturace {verze()} s vymyšlenými daty. Zkoušku ukončíte zavřením okna prohlížeče, data tím zmizí.\n"
          "Aplikace si myslí, že je 20. 1. 2027. Internet je vypnutý, takže nejde ARES, kurzy ČNB ani Google Disk.\n\nCo má vyjít:")
    for nadpis, hodnoty in (("Přehled", PREHLED), ("DPH, prosinec 2026", DPH), ("Daň z příjmů, rok 2026", DAN)):
        print(f"  {nadpis}")
        for popis, castka in hodnoty.items():
            print(f"    {popis:<26}{castka:>16}")
    print(f"\nVýpis pro sekci Banka: {VYPIS}\nStažené soubory (PDF, XML): {slozka}\n", flush=True)

    def uloz(d):
        d.save_as(slozka / d.suggested_filename)
        print("  staženo:", d.suggested_filename, flush=True)

    with sync_playwright() as pw:
        b, o = spust_prohlizec(pw, okno=True), None
        try:
            o = Okno(b, None)
            o.s.on("download", uloz)
            o.jdi("prehled")
            while o.ctx.pages:
                o.ctx.pages[0].wait_for_timeout(300)
        except Error:
            if o is None or (b.is_connected() and not o.s.is_closed()):
                raise
        finally:
            if b.is_connected():
                b.close()
    print("Okno je zavřené, zkouška skončila.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if any(a.startswith("-") for a in sys.argv[1:]) and sys.argv[1:] != ["--ukaz"]:
        sys.exit(__doc__)
    sys.exit(ukaz() if sys.argv[1:] == ["--ukaz"] else automaticky(sys.argv[1:]))
