// Isolated synthetic exchange data. Uses Playwright Core and local Chrome like check.cjs.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const path = require('node:path');
const origin = 'https://voyage.test';
const service = 'https://open.er-api.com/v6/latest/EUR';

async function run() {
  const browser = await chromium.launch({executablePath: process.env.CHROME});
  try {
    const context = await browser.newContext({
      viewport: {width: 320, height: 640}, isMobile: true, hasTouch: true, locale: 'fr-FR'
    });
    let requests = 0;
    let quote = {result: 'success', base_code: 'EUR', rates: {VND: 25000},
      time_last_update_unix: Date.parse('2027-01-03T00:02Z') / 1000};
    await context.route('**/*', route => {
      const url = route.request().url();
      if (url === service) {
        requests++;
        assert.equal(route.request().headers().referer, undefined);
        return route.fulfill({json: quote, headers: {'Access-Control-Allow-Origin': '*'}});
      }
      if ([origin + '/voyage/', origin + '/voyage/prive'].includes(url)) {
        return route.fulfill({contentType: 'text/html', body: `
          <!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
          <style>body{margin:0 20px;font:16px system-ui;--ink:#102f32;--accent:#006d62;--muted:#516968;--wash:#edf5f2;--paper:#fff}</style>
          <link rel="stylesheet" href="change.css"><section id="change"></section><script src="change.js"></script>`});
      }
      if (url === origin + '/voyage/change.js' || url === origin + '/voyage/change.css') {
        return route.fulfill({path: path.join(__dirname, path.basename(url))});
      }
      return route.abort();
    });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', err => errors.push(err.message));
    const input = page.locator('#fx-amount');
    const result = page.locator('#fx-result');
    const tap = id => page.locator(id).tap();
    const compact = text => text.replace(/\s/g, '');
    const amount = async (from, to) => {
      assert.equal(compact(await input.inputValue()), from);
      assert.equal(compact(await result.innerText()), to);
      assert.ok(await page.evaluate(() => [document.documentElement, document.getElementById('fx-result'),
        document.getElementById('fx-amount')].every(el => el.scrollWidth <= el.clientWidth + 1)));
    };
    await page.clock.setFixedTime(new Date('2027-01-03T06:00Z'));
    await page.goto(origin + '/voyage/');
    await page.getByText('1 € ≈ 25 000,00 ₫ ·').waitFor();
    assert.match(await page.locator('#fx-date').innerText(), /03\/01\/2027.*07:02/);
    await amount('100000', '4,00€');
    for (const [i, n] of [50000, 100000, 200000, 500000, 1000000].entries()) {
      await page.locator('.fx-presets button').nth(i).tap();
      await amount(String(n), n / 25000 + ',00€');
    }
    await tap('#fx-swap');
    await amount('40,00', '1000000₫');
    for (const [i, n] of [5, 10, 20, 50].entries()) {
      await page.locator('.fx-presets button').nth(i).tap();
      await amount(n + ',00', n * 25000 + '₫');
    }
    await input.fill('99,99');
    await amount('99,99', '2499750₫');
    await input.fill('1234567.89');
    await amount('1234567.89', '30864197250₫');
    await tap('#fx-swap');
    await amount('30864197250', '1234567,89€');
    for (const value of ['1 000 000', '1.000.000', '1,000,000']) {
      await input.fill(value);
      await amount(value.replace(/ /g, ''), '40,00€');
    }
    for (const value of ['10,2', '1M', '-100', '99 0', '']) {
      await input.fill(value);
      assert.equal(await result.innerText(), '—');
    }
    await context.setOffline(true);
    await input.fill('900000');
    await amount('900000', '36,00€');
    await tap('#fx-edit');
    await page.fill('#fx-manual', '30 000');
    await tap('#fx-form button[type=submit]');
    await amount('900000', '30,00€');
    // Browser routing supplies the page shell only. The quote must survive a cold reload.
    await page.clock.setFixedTime(new Date('2027-01-06T06:00Z'));
    await page.reload();
    await amount('100000', '3,33€');
    assert.match(await page.locator('#fx-status').innerText(), /48 h/);
    await tap('#fx-edit');
    await tap('#fx-auto');
    await amount('100000', '4,00€');
    assert.equal(requests, 1);
    quote = {...quote, time_last_update_unix: Date.parse('2027-01-06T00:01Z') / 1000, rates: {VND: 20000}};
    await context.setOffline(false);
    await page.getByText('1 € ≈ 20 000,00 ₫ ·').waitFor();
    await amount('100000', '5,00€');
    assert.equal(await page.locator('#fx-status').innerText(), '');
    await page.clock.setFixedTime(new Date('2027-01-09T06:00Z'));
    quote = {...quote, base_code: 'USD', rates: {VND: 99999}};
    await page.reload();
    await page.waitForLoadState('networkidle');
    await amount('100000', '5,00€');
    assert.equal(requests, 3);
    await page.goto(origin + '/voyage/prive');
    await page.waitForLoadState('networkidle');
    assert.equal(requests, 3, 'No external calls from the private page');
    await amount('100000', '5,00€');
    await context.setOffline(true);
    await page.evaluate(() => localStorage.clear()); // synthetic voyage.test only
    await page.reload();
    await amount('100000', '3,64€');
    assert.match(await page.locator('#fx-status').innerText(), /48 h/);
    // Even the embedded quote must be rejected when it is dated in the future.
    await page.clock.setFixedTime(new Date('2027-01-01T06:00Z'));
    await page.reload();
    await amount('100000', '—');
    assert.match(await page.locator('#fx-status').innerText(), /indisponible/);
    await tap('#fx-edit');
    await page.fill('#fx-manual', '27,5');
    await tap('#fx-form button[type=submit]');
    await amount('100000', '—');
    await page.fill('#fx-manual', '27500');
    await tap('#fx-form button[type=submit]');
    await amount('100000', '3,64€');
    assert.deepEqual(errors, []);
    console.log('PASS · change, raccourcis, grands nombres, saisie manuelle, hors ligne, reprise, privé');
  } finally { await browser.close(); }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
