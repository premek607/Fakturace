# Fakturace

Popis fungování souboru `index.html` (verze aplikace 2.15.0).

## Co to je

Fakturace je webová aplikace pro vedení vydaných faktur a přijatých dokladů OSVČ – plátce DPH v České republice. Celá aplikace je v jediném souboru `index.html`. Nemá vlastní server ani databázi, nic se nesestavuje a neinstaluje. Běží v prohlížeči na Windows i iOS.

Data se ukládají v prohlížeči daného zařízení a synchronizují se přes Google Disk uživatele.

## Spuštění a první nastavení

1. Soubor `index.html` zpřístupněte na adrese s `https://` (například přes GitHub Pages). Přihlášení ke Google účtu z lokálního souboru nefunguje.
2. V Google Cloud Console zapněte Google Drive API a vytvořte OAuth Client ID typu „Web application“. Do povolených zdrojů JavaScriptu přidejte adresu, na které aplikace běží.
3. V aplikaci otevřete **Nastavení → Google Disk**, vložte Client ID a zvolte **Uložit a připojit**.
4. Vyplňte údaje o firmě, bankovní účty, číselné řady, texty faktur a údaje pro finanční úřad.

Na iOS lze stránku přidat na plochu (Sdílet → Přidat na plochu) a otevírat ji jako aplikaci. Na Windows lze v Edge nebo Chrome vytvořit zástupce či stránku nainstalovat jako aplikaci.

Nastavení Client ID a tokenů banky se ukládá jen v zařízení, proto je potřeba ho zadat na každém zařízení zvlášť.

## Části aplikace

| Sekce | K čemu slouží |
|---|---|
| Přehled | Fakturováno za rok, neuhrazené a prošlé faktury, DPH za minulý měsíc, odhad daně a pojistného, graf za 12 měsíců, úkoly a největší odběratelé |
| Vydané faktury | Seznam s hledáním a filtry, export do CSV, vystavování a správa faktur, dobropisy, daňové doklady k platbě, návrhy k vystavení, doklady agenta |
| Zálohové faktury | Výzvy k platbě předem (proforma), jejich zaplacení a vyúčtování |
| Přijaté doklady | Evidence nákladových dokladů, import ISDOC, export do CSV |
| Banka | Načtení pohybů z Fio banky a párování plateb |
| Kontakty | Odběratelé a dodavatelé s předvolbami pro fakturaci, obratem a neuhrazenou částkou; filtry a export do CSV |
| Ceník | Položky nabízené při psaní faktury |
| Šablony | Předvyplněné pravidelné faktury |
| DPH | Přiznání, kontrolní a souhrnné hlášení |
| Daň z příjmů | Roční výpočet daně, sociálního a zdravotního pojištění |
| Nastavení | Firma, hlavní účty v CZK, EUR a USD a další účty, řady, vzhled faktury, daňové údaje, údaje pro finanční úřad, banka, Google Disk, záloha |

Nahoře je hledání napříč doklady a kontakty. Na úzkém displeji se boční menu změní na spodní lištu.

## Vydané faktury

### Vystavení

- Odběratel se vybírá z kontaktů; převezme se jeho režim DPH, měna, jazyk, splatnost, text a číslo objednávky.
- Číslo se doplní podle číselné řady, lze ho i zadat ručně. Duplicitní číslo aplikace odmítne.
- Variabilní symbol se tvoří z číslic čísla faktury (nejvýše 10). Faktura ze zálohy nebo z návrhu má symbol, se kterým klient platil.
- Bankovní účet se vybírá u každé faktury v poli **Bankovní účet**. Nabízí se hlavní účet měny faktury a další účty v téže měně, například samostatný účet pro jednu činnost (**Nastavení → Další účty**). Údaje účtu se uloží do faktury, takže pozdější změna v Nastavení vystavenou fakturu nezmění. IBAN českého účtu se dopočítá z čísla účtu ve tvaru `123456789/2010` a zkontroluje se.
- Měny: CZK, EUR, USD. Pro každou použitou měnu musí být v Nastavení zadaný alespoň jeden bankovní účet. U cizí měny je nutný kurz ČNB k datu uskutečnění zdanitelného plnění (DUZP); aplikace ho umí načíst.
- Jazyk faktury: čeština, angličtina, němčina.
- Položky lze zadat s DPH i bez DPH (sazby 21, 12 a 0 %).
- **Faktura po zaplacení**: pole **Zaplaceno dne** vyplňte, když fakturu vystavujete až po přijetí platby.
  - Při uložení se zapíše úhrada; její částka musí odpovídat faktuře.
  - Na faktuře je místo „K úhradě“ „Uhrazeno“, věta „Uhrazeno dne … – neplaťte.“ a žádný QR kód k platbě.
  - U platby předem je DUZP den přijetí platby a fakturu je potřeba vystavit do 15 dnů.

### Značka

Kdo podniká pod svým jménem, ale zákazníci ho znají pod značkou, vyplní ji v **Nastavení → Značka** (název, e-mail, případně telefon a logo).

- Dodavatelem na faktuře zůstává jméno, sídlo, IČO a DIČ z Nastavení → Firma. Pod jméno se přidá řádek „provozovatel značky …“ a místo obecného e-mailu, telefonu a loga jsou tam údaje značky. Když značka nemá e-mail, zůstane obecný; telefon ani logo se nedoplní.
- U faktury z návrhu (**K vystavení**) se značka uvede sama. U ostatních faktur a šablon ji zapnete přepínačem **Uvést značku**. Kopie, dobropis a šablona z hotové faktury ji převezmou.
- Název a kontakt značky se uloží do faktury (`znacka`), takže pozdější změna nebo zrušení značky vystavenou fakturu nezmění. Logo se bere vždy aktuální z Nastavení.
- ISDOC uvádí jako kontakt e-mail a telefon značky, dodavatele nemění. V předvyplněném e-mailu je značka v podpisu; aplikace připomene, ze které schránky zprávu poslat.
- Značka se ukládá do `firma.json` jako položka `znacka`. Daňová podání dál používají údaje firmy.

### Režimy DPH

| Režim | Sazba | Kontrola |
|---|---|---|
| Tuzemsko | 21, 12 nebo 0 % | Nelze použít pro odběratele se zahraničním DIČ |
| Služba do EU (přenesení daňové povinnosti) | 0 % | Odběratel musí mít VAT ID státu EU |
| Služba mimo EU | 0 % | – |

U režimů se zahraničním odběratelem se na fakturu doplní příslušný právní text.

### Práce s hotovou fakturou

- **Stáhnout PDF** a **Tisk**
- **Zapsat úhradu** – i částečnou; u cizí měny se k úhradě ukládá kurz ke dni platby
- **E-mail** a **Upomínka** – otevře předvyplněnou zprávu v poštovním programu, PDF je nutné přiložit ručně
- **ISDOC** – export elektronické faktury
- **Upravit**, **Kopie**, **Jako šablonu**
- **Dobropis** – opravný daňový doklad, viz níže
- **Storno** – číslo zůstane v řadě, doklad se nepočítá do DPH ani příjmů. Je jen pro doklad, který odběratel nedostal; jinak patří dobropis. Doklad, ke kterému existuje dobropis nebo vyúčtování, stornovat nejde.

Faktura má stav neuhrazeno, částečně uhrazeno, uhrazeno, po splatnosti, k vrácení nebo storno. Související doklady (záloha, dobropis, původní faktura) jsou na detailu jako odkazy. Přepínačem lze doklad vyřadit z daně z příjmů.

### Dobropis

Tlačítko **Dobropis** u faktury nebo daňového dokladu k platbě předvyplní vrácení celé zbývající ceny. Při snížení jen o část zadejte částku včetně DPH a zvolte **Snížit jen o tuto částku**; rozdělí se podle sazeb původního dokladu.

- Povinný je důvod opravy; vytiskne se na dokladu. Dobropis se vystavuje do 15 dnů ode dne, kdy důvod nastal.
- **Odesláno odběrateli** určuje měsíc, do kterého dobropis patří v DPH a kontrolním hlášení.
- Dobropisy nesmějí přesáhnout cenu dokladu a musí mít stejnou sazbu. U cizí měny zůstává kurz původního dokladu.
- Není-li faktura zaplacená, dobropis se s ní započte (jde vypnout). Zápočet se zapíše na oba doklady a při stornu nebo zrušení úhrad zase zmizí.
- Zbytek je **k vrácení**: aplikace ho drží mezi úkoly, dokud vrácení nezapíšete ručně nebo z Banky. Příjem pro daň z příjmů se sníží až dnem vrácení.

### Zálohové faktury

Zálohová faktura (proforma) je výzva k platbě předem. Není to daňový doklad: nepočítá se do DPH ani do příjmů a má vlastní číselnou řadu. Její číslo je zároveň variabilní symbol.

Po zaplacení (zapsaném ručně nebo z Banky) je potřeba do 15 dnů vystavit daňový doklad. Aplikace lhůtu hlídá v Přehledu a na chybějící doklad upozorní v DPH i v dani z příjmů. Na detailu zálohy jsou dvě cesty:

1. **Vystavit fakturu na celou částku** – když je záloha celá zaplacená v jednom měsíci a cena se už nezmění. DUZP je den platby, faktura je uhrazená.
2. **Daňový doklad k platbě** ke každé platbě a po dokončení práce **Vyúčtovat konečnou fakturou**. Do položek konečné faktury se píše celá cena, zálohy se odečtou samy podle daňových dokladů. Výsledkem je doplatek, nula („neplaťte“), nebo přeplatek k vrácení.

Daňový doklad k platbě umí aplikace jen v tuzemském režimu DPH. Přeplatek zálohy v cizí měně vyúčtovat neumí. Dobropisy a daňové doklady k platbě se číslují v řadě vydaných faktur.

### PDF a QR kód

PDF se vytváří přímo v prohlížeči podle náhledu faktury, s vloženým písmem a vektorovým textem. U faktur v CZK je na faktuře QR Platba, u faktur v EUR SEPA QR (lze vypnout). Faktury v USD, faktury vystavené po zaplacení a dobropisy QR kód nemají. PDF zálohové faktury se na Disk neukládá, jde kdykoli stáhnout.

Po uložení faktury se PDF automaticky nahraje na Google Disk. Již uložené PDF se nepřepisuje; po úpravě faktury vznikne nový soubor s označením verze.

### Doklady agenta – hotové doklady z jiného programu

Agent, který vyřizuje zakázky, může doklady vystavovat úplně sám ve vlastní číselné řadě (například `ZP270001`). Fakturace si je jen načte. Nic se nepotvrzuje a agent nemá na váš Google Disk žádný přístup.

**Nastavení:** agent ukládá doklady do složky na svém Google Disku. Složku nasdílejte svému účtu **jen jako Čtenář** a odkaz na ni vložte v **Nastavení → Doklady agenta**. Odkaz se uloží do `nastaveni.json`, takže platí na všech zařízeních.

**Co se děje při synchronizaci:**

- Aplikace ze složky přečte nové soubory `<id>.json` (nejvýš 20 kB každý). PDF ani jiné soubory nestahuje, nic nespouští a do složky nic nezapisuje.
- Každý doklad zkontroluje: dodavatel je firma z Nastavení, účet je váš, číslo patří do řady agenta a v evidenci ještě není, data jsou platná, daň i součty vycházejí a platby odpovídají částce. Dobropis nesmí překročit původní doklad a vyúčtování musí přesně odečíst doklad k platbě.
- Co projde, zapíše se mezi vydané doklady s označením **agent** a počítá se do DPH, kontrolního hlášení i daně z příjmů. PDF si aplikace vytvoří vlastní; to, které dostal zákazník, zůstává ve složce agenta. Chybějící kontakt se založí, existující se nemění.
- Co neprojde, čeká v kartě **Doklady agenta k vyřešení** i s důvodem. Jakmile důvod pomine, doklad se zapíše sám.

**Co aplikace hlídá:**

- **Platby.** Úhrada převzatá z dokladu se porovná s vaším vlastním výpisem v sekci Banka. Dokud se nenajde, je u dokladu „platba neověřená“ a upozorní na ni DPH za daný měsíc. Platbu lze potvrdit i ručně. Přišly-li peníze jiný den, než doklad uvádí, DPH to ohlásí.
- **Číselnou řadu.** Chybí-li v ní číslo, aplikace na něj upozorní.
- **Změny.** Změní-li se soubor už zapsaného dokladu, evidence zůstane beze změny a aplikace to ohlásí.

Doklad agenta tu nejde upravit, protože ho zákazník už má. Chybu opraví **Dobropis**. U dobropisu od agenta jde změnit jen den odeslání, který určuje měsíc v DPH. Zkušební doklady (`test: true`) se zapíšou jen po potvrzení; potvrzujte je pouze v testovací evidenci.

Formát souboru je `fakturace-doklad/1`: `id`, `stav: "vystaveno"`, `vystavil: "agent"`, `druh` (`faktura`, `platba`, `vyuctovani`, `dobropis`), `cislo`, `datum_vystaveni`, `duzp`, `splatnost`, `den_plneni` (liší-li se ode dne platby), `dodavatel`, `odberatel`, `ucet`, `vs`, `radky` (`nazev`, `mnozstvi`, `jednotka`, `cena`, `typ_ceny`, `sazba`, `zaklad`, `dph`, `celkem`, u odečtené platby `odpocet` s číslem dokladu), `soucty`, `celkem`, `uhrady`, u dobropisu `k_dokladu` a `duvod`. Nezaplacená faktura má `splatnost_dni`.

### K vystavení – návrhy faktur z jiného programu

Starší způsob pro toho, kdo chce každý doklad před vystavením potvrdit.


Jiný program (například agent, který vyřizuje zakázky) může připravit návrh faktury nebo dobropisu. Doklad ale vždy vystaví člověk ve Fakturaci: otevře předvyplněný návrh, zkontroluje ho a uloží. Číslo přiděluje jen Fakturace.

- Návrh je soubor `data/k_vystaveni/<id>.json` na Google Disku. Program ho tam zapíše například přes synchronizovanou složku Google Drive pro počítače. Bez přístupu k Disku lze návrh načíst ze souboru tlačítkem **Načíst návrh faktury** ve Vydaných fakturách.
- Návrhy ve stavu `navrh` jsou v sekci Vydané faktury v kartě **K vystavení** a mezi úkoly v Přehledu. U každého je lhůta pro vystavení: 15 dnů od DUZP, u více plateb od první z nich.
- Faktura klientovi se vystavuje až po zaplacení: návrh musí být **plně uhrazený** a DUZP je den přijetí platby. Výjimkou je faktura na splatnost a dobropis, viz níže.
- **Vystavit** založí nebo aktualizuje kontakt odběratele podle návrhu a otevře předvyplněnou fakturu. Předvyplní se položky, DUZP, úhrady, číslo objednávky a účet, na který klient platil. Uložením se faktura vystaví a PDF se uloží do `Faktury vydané/<rok>/<číslo>.pdf` a navíc do `Faktury pro agenta/<rok>/<číslo>.pdf`. V druhé složce jsou jen doklady z návrhů. Programu, který návrhy připravuje, proto stačí zpřístupnit ji a složku `data/k_vystaveni`; ostatní faktury ani data vidět nemusí.
- Do návrhu se pak zapíše `stav: "vystaveno"`, číslo faktury, rok a cesta k PDF. Faktura nese `navrh_id`. Podle něj aplikace pozná vystavený návrh, i kdyby se zápis stavu ztratil, a druhou fakturu ze stejného návrhu nevystaví.
- **Zamítnout** zapíše `stav: "zamitnuto"` s důvodem.
- Návrh označený `"test": true` pochází z testovacího provozu. Před vystavením si aplikace vyžádá potvrzení, protože v ostré evidenci by spotřeboval číslo faktury.
- Program, který návrhy zapisuje, nesmí přepsat návrh ve stavu `vystaveno` ani `zamitnuto`. Návrh ve stavu `navrh` smí vzít zpět zápisem `stav: "stazeno"` (například po zrušení zakázky). Z karty K vystavení tím zmizí a fakturu z něj vystavit nejde.

Formát návrhu (hodnoty jsou jen ukázka):

```json
{
  "format": "fakturace-navrh/1",
  "id": "20270001",
  "stav": "navrh",
  "vytvoreno": "2027-01-10T10:00:00",
  "zdroj": "zahradni-projekty",
  "test": false,
  "odberatel": {"nazev": "Jméno Příjmení", "ulice": "Ulice 1", "mesto": "Obec", "psc": "100 00", "stat": "CZ", "ico": "", "dic": "", "email": "klient@example.com"},
  "mena": "CZK",
  "polozky": [
    {"nazev": "Zahradní projekt", "mnozstvi": 1, "jednotka": "ks", "cena": 23800, "typ_ceny": "s_dph", "sazba": 21},
    {"nazev": "Sleva 50 %", "mnozstvi": 1, "cena": -11900, "typ_ceny": "s_dph", "sazba": 21}
  ],
  "celkem": 11900,
  "uhrady": [{"datum": "2027-01-09", "castka": 11900}],
  "duzp": "2027-01-09",
  "ucet": {"cislo": "123456789/2010", "iban": ""},
  "objednavka": "20270001",
  "popis": "Zahradní projekt 20270001",
  "text": "Děkuji za objednávku."
}
```

- `id` smí obsahovat jen písmena bez diakritiky, číslice, `-` a `_` a musí být shodné s názvem souboru.
- `typ_ceny` je `s_dph` (cena včetně DPH) nebo `bez_dph`. Sazba je 21, 12 nebo 0.
- Součet položek musí být shodný s `celkem` a u zaplacené faktury i se součtem `uhrady`. Datum úhrady nesmí být v budoucnosti.
- `poznamka` (nepovinná) je upozornění pro toho, kdo fakturu vystavuje, například že klient platil vícekrát. Ukáže se v kartě K vystavení a nad formulářem, na fakturu se netiskne.
- Účet se na faktuře vybere podle čísla účtu nebo IBAN v `ucet`. Když účet v Nastavení není, aplikace na to upozorní.
- Variabilní symbol faktury je `vs` z návrhu (nepovinné pole), jinak číslice z `objednavka`. Je to symbol, se kterým klient platil, takže sekce Banka pozná jeho platbu jako už zapsanou a nenabízí ji k párování.
- Aplikace návrhům nevěří: neplatné hodnoty odmítne, text zobrazí jen jako text a poškozený soubor přeskočí.

**Faktura na splatnost** (například provize od firmy) nemá `uhrady` a má navíc `splatnost_dni` (celé číslo 1–90). `duzp` je povinné. V kartě je označená „nezaplaceno“.

**Dobropis** má vlastní `id` a tyto údaje:

```json
{
  "format": "fakturace-navrh/1", "druh": "dobropis", "id": "20270001-D1", "stav": "navrh", "vytvoreno": "2027-02-10T10:00:00",
  "k_dokladu": "202701001", "castka": 1500, "duvod": "Sleva po reklamaci", "duzp": "2027-02-09",
  "vraceno": [{"datum": "2027-02-10", "castka": 1500}]
}
```

- `k_dokladu` je číslo faktury, která sama vznikla z návrhu. K jiné faktuře dobropis z návrhu vystavit nejde.
- `castka` je kladná, včetně DPH, a nejvýše zbývající cena faktury. `duzp` je den, kdy nastal důvod opravy.
- `vraceno` je nepovinné. Když chybí, aplikace vrácení peněz drží mezi úkoly.

## Přijaté doklady

- Zadávají se ručně nebo se načtou ze souboru ISDOC.
- Dodavatele lze vybrat z kontaktů; údaje o kontaktech lze doplnit z registru ARES podle IČO.
- Každá položka má členění DPH (tuzemský odpočet, majetek, služba nebo zboží z EU, služba ze třetí země, tuzemské přenesení daňové povinnosti, bez vlivu na DPH).
- Aplikace hlídá, aby stejný doklad od stejného dodavatele nebyl zadán dvakrát.
- Číslo se přiděluje podle řady a data uplatnění DPH.

## Banka

Výpis z Fio banky lze nahrát jako CSV nebo JSON. Příchozí platby se párují s neuhrazenými fakturami a zálohovými fakturami, odchozí s přijatými doklady a s dobropisy k vrácení, v tomto pořadí:

1. podle variabilního symbolu,
2. podle čísla faktury v textu platby (typicky SEPA platby),
3. podle shodné částky a měny, případně i názvu plátce.

Předem zaškrtnuté jsou jen jisté shody. Úhrady se zapíšou až po potvrzení a již zpracované pohyby se nezapočítají znovu.

Odchozí platby, ke kterým se nenašel neuhrazený přijatý doklad ani dobropis, jsou vidět v samostatné tabulce pod platbami k zápisu. Když k některé doklad patří, lze ho vybrat ručně a platba se přesune mezi úhrady k zápisu.

Platby převzaté z dokladů agenta se na výpisu jen vyhledají a označí jako ověřené.

### Automatické stahování (volitelné)

Fio nedovoluje volat své API přímo z webové stránky, proto je potřeba prostředník ve vlastním účtu Cloudflare Workers. Jeho kód je připraven v **Nastavení → Banka**. Pro každý účet, včetně dalších účtů, se používá vlastní token s oprávněním pouze ke čtení. Platby ze všech účtů se párují společně.

## DPH

Pro zvolený měsíc aplikace spočítá a vytvoří soubory XML pro portál MOJE daně:

- přiznání k DPH (DPHDP3),
- kontrolní hlášení (DPHKH1),
- souhrnné hlášení (DPHSHV), pokud je potřeba.

Zobrazí řádky přiznání, seznam zahrnutých dokladů, upozornění a QR kód pro platbu daně.

### Souhrnné hlášení

Souhrnné hlášení vznikne automaticky za měsíc, ve kterém je faktura v režimu Služba do EU (datum uskutečnění plnění v daném měsíci).

- Plnění se sečtou podle odběratele. Sekce DPH je ukáže v tabulce: stát, DIČ odběratele, kód plnění, počet plnění a hodnota v celých korunách.
- Podává se za měsíc, do 25. dne následujícího měsíce, spolu s přiznáním.
- Odběratel musí mít v kontaktu i na faktuře DIČ (VAT ID) z jiného státu EU, jinak aplikace upozorní.
- Mezi úkoly v Přehledu se v takovém měsíci objeví „DPH a souhrnné hlášení“.
- Struktura XML odpovídá exportu, který portál MOJE daně dříve přijímal z iDokladu.

Omezení:

- Podporováno je měsíční řádné podání.
- Oddíly kontrolního hlášení pro tuzemské přenesení daňové povinnosti a služby ze třetích zemí (členění 10-11, 12-13, 25) se doplňují ručně.
- Hranice 10 000 Kč v kontrolním hlášení se posuzuje podle částky samotného dokladu, tedy u dobropisu podle opravy a u vyúčtování zálohy podle doplatku. Zkontrolujte, že datum odeslání dobropisu odpovídá skutečnosti.
- Aplikace vytváří jen řádné souhrnné hlášení. Následné (opravné) souhrnné hlášení je potřeba vyplnit přímo v EPO.

## Údaje pro finanční úřad

V **Nastavení → Údaje pro finanční úřad (EPO)** se zadává finanční úřad, kód územního pracoviště, DIČ, jméno, adresa, kontakt a kód činnosti CZ-NACE. Tyto údaje tvoří hlavičku všech XML pro EPO (DPH i daň z příjmů) a přehledu pro ČSSZ.

- Dokud nejsou uložené, předvyplní se z údajů o firmě. Před uložením je zkontrolujte.
- Ukládají se do `firma.json` jako položka `epo_profil`, takže se synchronizují na všechna zařízení.
- Položky profilu, které formulář nezobrazuje (například převzaté ze starší evidence), zůstávají při uložení beze změny.
- Pokud údaje chybí, sekce DPH a Daň z příjmů na to upozorní a nabídnou odkaz do Nastavení.

## Daň z příjmů a pojistné

- Příjmy se počítají podle data úhrady, bez DPH. U cizí měny se používá kurz ke dni úhrady.
- Výdaje se uplatňují paušálem 80, 60, 40 nebo 30 % včetně zákonných stropů.
- Výsledkem je daň po slevě na poplatníka, sociální a zdravotní pojištění, doplatky či přeplatky a nové zálohy.
- Lze stáhnout XML přiznání (DPFDP7) a XML přehledu pro ČSSZ. Údaje pro zdravotní pojišťovnu se opisují do jejího formuláře.
- Úřední parametry jsou v aplikaci pro roky 2023–2027. Pro další roky je nutné je zadat v Nastavení.

Výpočet pokrývá jen jednoduchý případ (příjmy podle § 7 s paušálem, případně základ podle § 8, a základní sleva). Výstupy před podáním zkontrolujte.

### Postup při podání

1. V Nastavení vyplňte údaje pro finanční úřad. V kartě Daň z příjmů a pojistné zkontrolujte paušál a doplňte rodné číslo, datum narození, variabilní symbol ČSSZ, kód OSSZ a zdravotní pojišťovnu.
2. Zkontrolujte, že jsou zapsané všechny úhrady faktur za daný rok. Příjmy se počítají podle data úhrady, neuhrazené faktury se nezapočítají.
3. V sekci Daň z příjmů vyberte rok, doplňte zaplacené zálohy a případný základ podle § 8 a zvolte **Uložit a přepočítat**. U úhrad v cizí měně bez kurzu použijte **Doplnit kurzy ke dni úhrady**.
4. Stáhněte XML přiznání a načtěte ho na portálu MOJE daně (EPO → Načíst ze souboru). Portál ho zkontroluje; doplňte případné další slevy a odpočty a přiznání odešlete.
5. Stáhněte XML přehledu pro ČSSZ a nahrajte ho na ePortálu ČSSZ. Hodnoty pro zdravotní pojišťovnu opište do jejího online formuláře.

## Ukládání dat a synchronizace

### Struktura na Google Disku

```
_Fakturace/
  data/
    firma.json
    nastaveni.json
    kontakty/<klíč>.json
    cenik/<id>.json
    sablony/<id>.json
    vydane/<rok>/<číslo>.json
    zalohy/<rok>/<číslo>.json  (zálohové faktury)
    prijate/<rok_měsíc>/<číslo>.json
    k_vystaveni/<id>.json      (návrhy faktur z jiného programu)
  Faktury vydané/
    <rok>/<číslo>.pdf
  Faktury pro agenta/          (jen doklady vystavené z návrhů)
    <rok>/<číslo>.pdf
```

Složka `data/import/` může navíc obsahovat hromadně převzaté doklady ze starší evidence.

### Jak synchronizace probíhá

- Každá změna se nejprve uloží v prohlížeči a pak se odešle na Disk.
- Synchronizace se spouští po otevření, po návratu do aplikace a každé 2 minuty.
- Bez připojení k Disku zůstávají změny ve frontě a aplikace na to upozorní.
- Nejdříve se odešlou místní změny, potom se stáhnou novější soubory. Soubory, které na Disku už nejsou, se odstraní i ze zařízení.
- Při současné úpravě stejného dokladu na dvou zařízeních platí naposledy odeslaná verze. Aplikace konflikty neslučuje.
- Nahrazené soubory se přesouvají do koše Google Disku.
- Nakonec se načtou nové doklady ze složky agenta, je-li nastavená. Když není dostupná, synchronizace proběhne a aplikace na to upozorní.

### Záloha

V **Nastavení → Záloha** lze stáhnout všechna data jako jeden soubor JSON a znovu je nahrát. Tokeny banky a Client ID v záloze nejsou.

## Externí služby

| Služba | Účel |
|---|---|
| Google Identity Services a Drive API | Přihlášení a ukládání dat |
| ARES | Údaje o firmách podle IČO |
| data.kurzy.cz, záložně cnb.cz přes api.allorigins.win | Kurzy ČNB |
| Vlastní prostředník a Fio API | Stahování bankovních pohybů (volitelné) |

## Bezpečnost a soukromí

- Kód v repozitáři neobsahuje data evidence. Ta jsou jen v zařízení a na Google Disku uživatele.
- **Do veřejného repozitáře nikdy nenahrávejte** zálohy JSON, soubory ze složky `_Fakturace`, bankovní výpisy, PDF faktur, exporty XML ani tokeny. Výjimkou jsou `testy/vzorova-data.json` a `testy/vzorovy-vypis.json`, kde je všechno vymyšlené.
- Aplikace žádá o plný přístup ke Google Disku. Používejte ji jen z adresy, které důvěřujete, a hlídejte, kdo může kód v repozitáři měnit.
- Jinému programu nikdy nesdílejte složku na svém Disku k zápisu. Kdo do ní smí zapisovat, může do ní dát jakýkoli soubor a ten se přes Google Drive pro počítače objeví i ve vašem počítači. Doklady agenta proto jdou opačně: složka je jeho a vy z ní jen čtete. Nepřidávejte si ji jako zástupce do Mého disku, ať se do počítače nestahuje.
- Text z cizího zdroje se zobrazí jen jako text. V exportu CSV má hodnota, která začíná jako vzorec, na začátku apostrof, aby ji tabulkový program nespustil.
- Data i tokeny banky jsou v úložišti prohlížeče nešifrované. Zařízení chraňte heslem a aplikaci neotevírejte na cizím počítači.

## Technické informace

- Čistý JavaScript, HTML a CSS v jednom souboru.
- Vložené knihovny: generátor QR kódů (Kazuhiko Arase), jsPDF a písmo pro PDF. Z internetu se načítá jen přihlašovací knihovna Google.
- Logické části skriptu: knihovny, jádro (data, výpočty, DPH), jazyky, daně, ISDOC a banka, uživatelské rozhraní, generování PDF, start aplikace.
- Rozhraní verze 2 přepisuje některé funkce staršího rozhraní, které v souboru zůstávají. Platí vždy pozdější definice.
- Číselné řady používají značky `RRRR`, `RR`, `MM` a `NNN` (pořadí v roce). Výchozí je `RRRRMMNNN` pro vydané, `8RRRRNNN` pro zálohové a `DFRRRRNNNN` pro přijaté doklady.
- Dobropis má `druh: "dobropis"`, `k_dokladu` a `duvod`, daňový doklad k platbě `druh: "platba"`. Ten i konečná faktura nesou číslo zálohy v `k_zaloze`; odečtené zálohy jsou položky s `odpocet`.
- Nová verze se zjišťuje porovnáním konstanty `VERZE` na serveru a stránka se sama znovu načte. Při vydání změny je potřeba tuto konstantu zvýšit.
- Výpočet daně a pojistného hlídá test `testy/dane.test.mjs` s vymyšlenými čísly: `uvx --from nodejs-wheel node --test testy/dane.test.mjs`. Při doplnění parametrů nového roku doplňte i jeho řádek v testu.
- Aplikace nemá režim offline; k načtení stránky je potřeba připojení.

### Zkouška před nahráním

Zkouška projde celou aplikaci ve skutečném prohlížeči (Edge nebo Chrome) na vymyšlených datech. Potřebuje jen `uv`. Vaše data ani Google Disk nepoužívá: prohlížeč je dočasný a internet má vypnutý.

- `uv run --script testy/zkouska.py` všechno zkontroluje samo a na konci napíše „VŠE V POŘÁDKU“, nebo „NENAHRÁVAT“ a co nevyšlo. Trvá zhruba 15 sekund, napoprvé déle, protože si `uv` stáhne potřebné součásti. Přidáním slova (`zkouska.py dobropis`) spustíte jen odpovídající část.
- `uv run --script testy/zkouska.py --ukaz` otevře aplikaci s vymyšlenými daty k vyzkoušení rukou a vypíše částky, které mají vyjít. Zavřením okna data zmizí.
- Kontroluje zálohu, všechny obrazovky na počítači i telefonu, DPH s XML, daň z příjmů a pojistné, vystavení faktury s PDF a ISDOC, návrhy včetně podvržených, značku na faktuře, výpis z banky, zálohy s vyúčtováním, dobropis, vrácení peněz a storno, seznam odběratelů, doklady agenta včetně podvržených a synchronizaci s vymyšleným Diskem v paměti. Nakonec spustí i testy výpočtů `testy/*.test.mjs`.
- Nekontroluje skutečný Google Disk a přihlášení, ARES, kurzy ČNB ani stahování z Fio, protože potřebují internet.
- Aplikace si při zkoušce myslí, že je 20. 1. 2027, aby výsledky vycházely stejně. Očekávané částky jsou na začátku `testy/zkouska.py`.
- Automatické spuštění před každým nahráním větve `main` se zapíná jednou na každém počítači (Git Bash): `cp testy/pre-push .git/hooks/pre-push`. Když zkouška neprojde, nahrání se zastaví.
- Vzorová data jsou běžná záloha aplikace. Změníte je tak, že je v režimu `--ukaz` upravíte, stáhnete zálohu a nahradíte jí `testy/vzorova-data.json`. Pak upravte i očekávané částky.

### Známá omezení

- Finanční správa a ČSSZ mohou každý rok změnit strukturu formulářů. Přehled pro ČSSZ odpovídá formuláři za rok 2025. Pokud portál XML za nový rok odmítne, je potřeba upravit jeho generování v aplikaci.
- Úřední parametry pro daň a pojistné je pro každý nový rok potřeba doplnit, dokud nejsou v aplikaci.
