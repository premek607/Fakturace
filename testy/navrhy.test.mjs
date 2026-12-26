// Fronta K vystavení. Spuštění: uvx --from nodejs-wheel node --test testy/navrhy.test.mjs
// Jména a částky jsou vymyšlené.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const zacatek = html.indexOf("const NAVRH_FORMAT = "), konec = html.indexOf('A.zNavrhu = async');
assert.ok(zacatek > 0 && konec > zacatek, 'V index.html se nenašla fronta návrhů.');

const POZNAMKA = 'Klient platil vícekrát <1000 Kč>.';
const navrh = zmeny => ({format: 'fakturace-navrh/1', id: '20270001', stav: 'navrh', odberatel: {nazev: 'Jan Vzorový', ulice: 'Ulice 1', mesto: 'Obec'},
  polozky: [{nazev: 'Projekt', mnozstvi: 1, cena: 3000, typ_ceny: 's_dph', sazba: 21}], celkem: 3000,
  uhrady: [{datum: '2027-01-20', castka: 2000}, {datum: '2027-01-08', castka: 1000}], duzp: '2027-01-20', ...zmeny});

const FAKTURA = {typ: 'vydana', cislo: '202701001', navrh_id: '20270009', duzp: '2027-01-08', soucty: {celkem: 3000}};
const dobropis = zmeny => ({format: 'fakturace-navrh/1', id: '20270009-D1', stav: 'navrh', druh: 'dobropis', k_dokladu: '202701001', castka: 1000, duvod: 'Sleva <b>', duzp: '2027-01-19', ...zmeny});

function fronta(n, F = null) {
  const Store = {files: {['k_vystaveni/' + n.id + '.json']: n}, docs: () => [FAKTURA, {...FAKTURA, cislo: '202612009', navrh_id: undefined}]};
  const esc = s => String(s ?? '').replace(/[&<>]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;'}[c]));
  const addDays = (d, k) => { const x = new Date(d + 'T00:00:00Z'); x.setUTCDate(x.getUTCDate() + k); return x.toISOString().slice(0, 10); };
  const pomocne = {Store, F, esc, addDays, r2: x => Math.round(x * 100) / 100, kc: x => x + ' Kč', fd: d => d, today: () => '2027-01-21',
    SAZBY: [21, 12, 0], calcItems: p => [p, {celkem: p.reduce((s, x) => s + x.mnozstvi * x.cena, 0)}], pdfRok: () => '2027', save: async () => {}, ARCH: 'archiv',
    ks: (k, a, b, c) => k + ' ' + (k === 1 ? a : k < 5 ? b : c), zbyvaOpravit: d => d.soucty.celkem};
  return new Function(...Object.keys(pomocne), html.slice(zacatek, konec) + '\nreturn {frontaKarta, navrhHint, navrhLhuta, navrhChyby};')(...Object.values(pomocne));
}

test('poznámka z návrhu je vidět v kartě i nad formulářem', () => {
  assert.ok(fronta(navrh({poznamka: POZNAMKA})).frontaKarta().includes('Klient platil vícekrát &lt;1000 Kč&gt;.'));
  assert.ok(fronta(navrh(), {_navrh: '20270001', _poznamka: POZNAMKA}).navrhHint().includes('Klient platil vícekrát &lt;1000 Kč&gt;.'));
  assert.ok(!/undefined|null/.test(fronta(navrh()).frontaKarta() + fronta(navrh(), {_navrh: '20270001'}).navrhHint()));
});

test('lhůta běží od první platby', () => {
  assert.equal(fronta(navrh()).navrhLhuta(navrh()), '2027-01-23');
  assert.equal(fronta(navrh()).navrhLhuta(navrh({uhrady: [{datum: '2027-01-20', castka: 3000}]})), '2027-02-04');
});

test('návrh vzatý zpět v kartě není', () => {
  assert.ok(fronta(navrh()).frontaKarta().includes('20270001'));
  assert.equal(fronta(navrh({stav: 'stazeno'})).frontaKarta(), '');
});

test('dobropis jde navrhnout jen k faktuře z návrhu, s důvodem a do výše ceny', () => {
  const chyby = z => fronta(dobropis(z)).navrhChyby(dobropis(z)).join('; ');
  assert.equal(chyby(), '');
  assert.match(chyby({k_dokladu: '202612009'}), /nevznikl z návrhu/);
  assert.match(chyby({k_dokladu: '1'}), /v evidenci není/);
  assert.match(chyby({castka: 3000.5}), /vyšší než/);
  assert.match(chyby({castka: -5}), /chybí částka/);
  assert.match(chyby({duvod: ' '}), /chybí důvod/);
  assert.match(chyby({duzp: '2027-01-22'}), /chybné datum/);
  assert.match(chyby({duzp: '2027-01-07'}), /chybné datum/);
  assert.match(chyby({vraceno: [{datum: '2027-01-20', castka: 1001}]}), /vrácení peněz/);
  assert.ok(fronta(dobropis()).frontaKarta().includes('K dokladu 202701001: Sleva &lt;b&gt;'));
  assert.equal(fronta(dobropis()).navrhLhuta(dobropis({vraceno: [{datum: '2027-01-02', castka: 5}]})), '2027-02-03');
});

test('nezaplacená faktura potřebuje splatnost a datum plnění, jinak se vystavuje jen po zaplacení', () => {
  const z = {uhrady: undefined, splatnost_dni: 14}, chyby = x => fronta(navrh(x)).navrhChyby(navrh(x)).join('; ');
  assert.equal(chyby(z), '');
  assert.ok(fronta(navrh(z)).frontaKarta().includes('nezaplaceno'));
  assert.match(chyby({...z, duzp: undefined}), /chybí datum zdanitelného plnění/);
  assert.match(chyby({...z, duzp: '2027-01-22'}), /chybí datum zdanitelného plnění/);
  for (const splatnost_dni of [undefined, 0, 91, '14', 1.5]) assert.match(chyby({...z, splatnost_dni}), /není plně uhrazen/);
  assert.match(chyby({splatnost_dni: 14, uhrady: [{datum: '2027-01-08', castka: 1000}]}), /není plně uhrazen/);
});
