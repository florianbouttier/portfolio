// Pass the Voyage URL. Only anonymous GET requests, with a disposable browser profile.
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const {mkdtempSync, rmSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const url = new URL(process.argv[2] || 'http://127.0.0.1:17649/voyage/');
assert.equal(url.pathname, '/voyage/');
const profile = mkdtempSync(join(tmpdir(), 'voyage-offline-'));
const errors = [];
let context;
async function launch(offline) {
  context = await chromium.launchPersistentContext(profile, {
    executablePath:process.env.CHROME, offline, headless:true, locale:'fr-FR',
    viewport:{width:390,height:844}, hasTouch:true, isMobile:true,
    args:['--disable-background-networking']
  });
  const page = context.pages()[0] || await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', e => errors.push(e.message));
  page.on('request', request => {
    const target = new URL(request.url());
    if (target.origin === url.origin && !target.pathname.startsWith('/voyage/')) errors.push(target.pathname);
  });
  const entry = await page.goto(url.href);
  assert.equal(entry.status(), 200);
  assert.equal(entry.fromServiceWorker(), offline);
  await page.waitForFunction(()=>document.querySelector('#ready')?.textContent === 'Prêt hors ligne');
  assert.equal(await page.locator('#offline').isVisible(), offline);
  assert.equal(await page.locator('#change').isVisible(), true);
  assert.equal(await page.locator('.itinerary time').count(), 20);
  assert.equal(await page.locator('.rail a').count(), 7);
  const scopes = await page.evaluate(async () => (await navigator.serviceWorker.getRegistrations()).map(r=>r.scope));
  assert.deepEqual(scopes, [url.href]);
  return page;
}

async function cache(page) {
  const {keys, dirty, bytes} = await page.evaluate(async () => {
    const names = await caches.keys();
    if (names.length !== 1 || !names[0].startsWith('alpharank-voyage-public-')) throw Error('Cache inattendu');
    const cache = await caches.open(names[0]);
    const requests = await cache.keys();
    const keys = [], dirty = [];
    let bytes = 0;
    for (const r of requests) {
      const url = new URL(r.url);
      const response = await cache.match(r);
      if (r.method!=='GET'||url.origin!==location.origin||url.search||r.headers.has('authorization')||
          r.headers.has('cookie')||response.headers.has('set-cookie')) dirty.push(url.pathname);
      if (/text|javascript|json/.test(response.headers.get('content-type'))) {
        const content = await response.clone().text();
        if (/booking[.]com|TravelCenter|search-booking|[\/]checkin|data-records|reservations[.]local[.]json|20 h 48|7 h 59/i.test(content)) {
          dirty.push(url.pathname);
        }
      }
      bytes += (await response.blob()).size;
      keys.push(url.pathname);
    }
    return {keys,dirty,bytes};
  });
  const allowed = ['', 'programme.js','programme.css','trajets.js','trajets.css','change.js','change.css','manifest.webmanifest',
    'icon-180.png','icon-192.png','icon-512.png',
    ...['saigon','ben-tre','hoi-an','hue','ninh-binh','ha-long','hanoi'].map(name=>'photo-'+name+'.jpg')];
  assert.deepEqual(dirty, []);
  assert.deepEqual(keys.sort(),allowed.map(x=>'/voyage/'+x).sort());
  assert.ok(bytes < 2200000);
  return bytes;
}

async function check() {
  let page = await launch(false);
  const bytes = await cache(page);
  // The reference request may finish after the (smaller) local cache.
  await page.waitForLoadState('networkidle');
  const rate = await page.locator('#fx-rate').textContent();
  assert.match(rate,/₫/);
  const exchange = Number(rate.replace(/^.*≈/,'').replace(/[^0-9,]/g,'').replace(',','.'));
  for (const path of ['prive','retours','journal.js','journal.css']) {
    assert.equal((await context.request.get(new URL(path,url).href)).status(),401);
  }
  assert.equal(await page.evaluate(async ()=>(await navigator.serviceWorker.getRegistration('/')) === undefined), true);
  await context.close();
  context = null;

  // New process, same disk, network disabled before opening the first page.
  page = await launch(true);
  assert.equal(await cache(page), bytes);
  assert.equal(await page.locator('#fx-rate').textContent(), rate);
  await page.locator('.fx-presets button').last().tap();
  const number = async () => Number((await page.locator('#fx-result').innerText()).replace(/[^0-9,]/g,'').replace(',','.'));
  assert.ok(Math.abs(await number()-1e6/exchange) < .01);
  await page.locator('#fx-swap').tap();
  await page.locator('#fx-amount').fill('20');
  assert.ok(Math.abs(await number()-20*exchange)<1);
  await page.locator('.tabs [href="#carte"]').tap();
  for (const id of ['saigon','ben-tre','hoi-an','hue','ha-long','hanoi','ninh-binh']) {
    await page.locator('.atlas svg a[href="#'+id+'"]').tap();
    const photo = page.locator('#fiche-'+id+' img');
    await photo.waitFor({state:'visible'});
    await photo.scrollIntoViewIfNeeded();
    await page.waitForFunction(id => document.querySelector('#fiche-'+id+' img').naturalWidth > 0, id);
    await photo.evaluate(img => img.decode());
  }
  await page.reload();
  await page.locator('#fiche-ninh-binh').waitFor();
  await page.locator('#fiche-ninh-binh a[href="#ninh-binh"]').tap();
  await page.locator('#ninh-binh').waitFor();
  await page.locator('#programme [href="#recos"]').tap();
  await page.locator('.places summary').first().tap();
  await page.locator('.places details[open] p').first().waitFor();
  await page.locator('.tabs [href="#reservations"]').tap();
  assert.equal(await page.locator('#schedule article').count(),13);
  assert.match(await page.locator('#trajet-nuit p').textContent(),/20 h 44.*8 h 00/);
  assert.equal(await page.locator('#schedule .outside:visible').count(),0);
  await page.locator('.action.private').tap();
  await page.locator('#guide[open] .dismiss').tap();
  await page.locator('#exchange').tap();
  await page.locator('#panel[open] #fx-swap').tap();
  await page.locator('#panel .dismiss').tap();
  await page.locator('.tabs [href="#voyage"]').tap();
  await page.locator('#change-dock #fx-result').waitFor();
  for (const width of [320,375,430,1024]) {
    await page.setViewportSize({width,height:800});
    for (const hash of ['voyage','programme','carte','recos','reservations']) {
      await page.evaluate(hash => {location.hash=hash;},hash);
      await page.locator('#'+hash).waitFor();
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth), hash + ' · ' + width);
    }
  }
  // At midnight in Vietnam it is still the previous day in Paris.
  for (const [iso, name, day] of [
    ['2027-01-02T18:00Z','Saïgon',0], ['2027-01-02T23:00Z','Saïgon',3],
    ['2027-01-06T16:59Z','Saïgon',6], ['2027-01-06T17:00Z','Bến Tre',7],
    ['2027-01-13T17:00Z','Ninh Bình',14], ['2027-01-17T17:00Z','Hanoï',18],
    ['2027-01-21T18:00Z','Hanoï',0], ['2027-01-21T23:00Z','Hanoï',22]
  ]) {
    await page.clock.setFixedTime(new Date(iso));
    await page.reload();
    assert.equal(await page.locator('#where').textContent(),name);
    assert.equal(await page.evaluate(()=>parseInt(document.querySelector('time[aria-current]')?.textContent)||0),day);
  }
  for (const [iso,id,place] of [
    ['2027-01-03T08:30Z','depart','CDG T1'],['2027-01-03T21:26Z','escale','CAN T2'],
    ['2027-01-04T03:41Z','sejour-sud','Bến Thành'],['2027-01-12T08:00Z','patrimoine','Gare de Đà Nẵng'],
    ['2027-01-14T00:55Z','nuit','Gare de Huế'],['2027-01-14T01:01Z','sejour-nord','Tam Cốc']
  ]) {
    await page.clock.setFixedTime(new Date(iso));
    await page.reload();
    assert.equal(await page.locator('#day-book').getAttribute('href'),'prive#trajet-'+id);
    assert.equal(await page.locator('#day-actions .map-link').textContent(),'Maps · '+place);
  }
  await page.clock.setFixedTime(new Date());
  await context.setOffline(false);
  await page.locator('#offline').waitFor({state:'hidden'});
  await page.reload();
  await page.locator('#reservations').waitFor();
  assert.equal(await cache(page), bytes);
  assert.deepEqual(errors,[]);
  console.log('PASS · démarrage à froid sans réseau, 18 fichiers publics ('+bytes+' octets), 2 sens, lieux, 4 largeurs, reconnexion');
}
check().catch(error=>{console.error(error);process.exitCode=1;}).finally(async()=>{
  if (context) await context.close();
  rmSync(profile,{recursive:true,force:true});
});
