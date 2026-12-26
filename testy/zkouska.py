# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.58.0"]
# ///
"""Zkouška celé aplikace na vymyšlených datech ve skutečném prohlížeči (Edge, případně Chrome).

  uv run --script testy/zkouska.py          projde aplikaci sama a vypíše, co vyšlo
  uv run --script testy/zkouska.py --ukaz   otevře okno s vymyšlenými daty k vyzkoušení rukou

Data prohlížeče jsou dočasná a po zavření zmizí. Přístup na internet je vypnutý, takže se nic nedostane na Google Disk.
Aplikace si při zkoušce myslí, že je 20. 1. 2027, aby výsledky vycházely pořád stejně. Očekávané částky jsou spočítané
ručně z testy/vzorova-data.json, ne opsané z aplikace.
"""
import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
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
        self.chyby: list[str] = []
        self.s.on("pageerror", lambda e: self.chyby.append(str(e)))
        self.s.goto(APLIKACE.as_uri() + "#nastaveni")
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
        return self.s.evaluate("c => Store.docs().find(d => d.cislo === c) || {}", cislo)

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


def dobropis_a_storno(o: Okno):
    """Dobropis a storno"""
    o.jdi("vydana", "202612003")
    o.tlacitko("Dobropis")
    o.tlacitko("Uložit doklad")
    o.hlaska("Doklad 202701001 uložen")
    d = o.doklad("202701001")
    stejne("dobropis", [d["druh"], d["k_dokladu"], d["soucty"]["celkem"]], ["dobropis", "202612003", -121000])
    o.jdi("vydana", "202612003")
    o.tlacitko("Storno")
    o.s.locator("#ask button").first.click()
    o.hlaska("Doklad stornován")
    stejne("storno", o.doklad("202612003").get("storno"), True)


ZKOUSKY = [(zaloha, 1280), (obrazovky, 1280), (obrazovky, 390), (prehled, 1280), (dph, 1280), (dan_z_prijmu, 1280), (nova_faktura, 1280), (faktura_z_navrhu, 1280), (podvrzeny_navrh, 1280), (znacka, 1280),
           (banka, 1280), (dobropis_a_storno, 1280)]


# ---------- spuštění ----------
def verze() -> str:
    m = re.search(r"const VERZE = '([\d.]+)'", APLIKACE.read_text(encoding="utf-8"))
    return m.group(1) if m else "?"


def automaticky() -> int:
    zacatek, chyb, celkem = time.time(), 0, 0

    def vysledek(nazev: str, chyba: str = ""):
        nonlocal chyb, celkem
        celkem += 1
        chyb += bool(chyba)
        print(("CHYBA  " if chyba else "OK     ") + nazev + (f"\n         {chyba}" if chyba else ""), flush=True)

    print(f"Zkouška Fakturace {verze()} na vymyšlených datech\n")
    vypocty = subprocess.Popen(["uvx", "--from", "nodejs-wheel", "node", "--test", *map(str, sorted(TESTY.glob("*.test.mjs")))],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, encoding="utf-8")
    with sync_playwright() as pw:
        b = spust_prohlizec(pw, okno=False)
        for zkouska, sirka in ZKOUSKY:
            nazev = zkouska.__doc__ + (" – telefon" if sirka < 600 else "")
            try:
                o = Okno(b, sirka)
                zkouska(o)
                o.zavri()
                vysledek(nazev)
            except (AssertionError, Error, ET.ParseError, LookupError, TypeError, ValueError) as e:
                vysledek(nazev, str(e).split("\nCall log")[0].strip()[:400] or type(e).__name__)
        b.close()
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
    if sys.argv[1:] not in ([], ["--ukaz"]):
        sys.exit(__doc__)
    sys.exit(ukaz() if sys.argv[1:] else automaticky())
