// Výpočet daně a pojistného. Spuštění: uvx --from nodejs-wheel node --test testy/dane.test.mjs
// Čísla jsou vymyšlená, očekávané výsledky jsou spočítané mimo aplikaci podle úředních parametrů.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
const zacatek = html.indexOf('function danPrijmy('), konec = html.indexOf('/* ---------- ISDOC');
assert.ok(zacatek > 0 && konec > zacatek, 'V index.html se nenašel výpočet daně.');

function dane({rok, prijmy, parametry = {}}) {
  const nast = {dan_prijmy: {pausal: 60, rucne: {[rok]: prijmy}}, parametry, osoba: {}};
  const Store = {nast: () => nast, docs: () => [], firma: () => ({})};
  const r2 = x => Math.round(x * 100) / 100, digits = s => String(s ?? '').replace(/\D/g, '');
  return new Function('Store', 'r2', 'digits', html.slice(zacatek, konec) + '\nreturn Dane;')(Store, r2, digits);
}
const vypocet = o => dane(o).vypocet(o.rok);

test('parametry roku vycházejí z průměrné mzdy', () => {
  const {PARAM} = dane({rok: 2026, prijmy: 0});
  const podil = {2024: 0.30, 2025: 0.35, 2026: 0.35, 2027: 0.35}, mzda = {2024: 43967, 2025: 46557, 2026: 48967, 2027: 51663};
  for (const rok of Object.keys(podil)) {
    const p = PARAM[rok];
    assert.equal(p.prum, mzda[rok], `průměrná mzda ${rok}`);
    assert.equal(p.soc_min, Math.ceil(mzda[rok] * podil[rok] - 1e-6), `sociální minimum ${rok}`);
    assert.equal(p.soc_max, mzda[rok] * 48, `sociální maximum ${rok}`);
    assert.equal(p.zdr_min, mzda[rok] / 2, `zdravotní minimum ${rok}`);
    assert.equal(p.hran23, mzda[rok] * 36, `hranice 23 % ${rok}`);
  }
});

test('rok 2026: nízký příjem platí snížené sociální minimum a zálohy podle roku 2027', () => {
  const v = vypocet({rok: 2026, prijmy: 500000});
  assert.equal(v.zd7, 200000);
  assert.equal(v.soc.min, 205668);      // 12 × 17 139
  assert.equal(v.soc.poj, 60056);       // o 8 577 Kč méně než při 40 %, stejně uvádí ČSSZ
  assert.equal(v.zdr.poj, 39664);       // 12 × 24 483,50 × 13,5 %
  assert.equal(v.soc.novaZal, 5281);    // minimální záloha 2027
  assert.equal(v.zdr.novaZal, 3488);    // minimální záloha 2027
  assert.equal(v.poSleve, 0);
});

test('rok 2026: nad minimem se pojistné opravou nemění', () => {
  const v = vypocet({rok: 2026, prijmy: 1500000});
  assert.equal(v.zd7, 600000);
  assert.equal(v.soc.poj, 96360);       // 600 000 × 55 % × 29,2 %
  assert.equal(v.zdr.poj, 40500);       // 600 000 × 50 % × 13,5 %
  assert.equal(v.poSleve, 59160);       // 600 000 × 15 % − 30 840
});

test('rok 2027 má úřední parametry, sazbu 23 % a strop paušálu i pojistného', () => {
  const nizky = vypocet({rok: 2027, prijmy: 500000});
  assert.equal(nizky.p.odhad, false);
  assert.equal(nizky.soc.poj, 63363);   // 12 × 18 083 × 29,2 %
  assert.equal(nizky.zdr.poj, 41848);   // 12 × 25 831,50 × 13,5 %
  const vysoky = vypocet({rok: 2027, prijmy: 6000000});
  assert.equal(vysoky.vydaje, 1200000);
  assert.equal(vysoky.zd7, 4800000);
  assert.equal(vysoky.dan, 955211);     // 1 859 868 × 15 % + 2 940 132 × 23 %
  assert.equal(vysoky.soc.poj, 724109); // strop 2 479 824 × 29,2 %
});

test('hodnota zadaná v Nastavení má přednost a neznámý rok je označený jako odhad', () => {
  assert.equal(vypocet({rok: 2026, prijmy: 500000, parametry: {2026: {soc_min: 20000}}}).soc.min, 240000);
  const p = dane({rok: 2028, prijmy: 0}).param(2028);
  assert.equal(p.odhad, true);
  assert.equal(p.prum, 51663);
});
