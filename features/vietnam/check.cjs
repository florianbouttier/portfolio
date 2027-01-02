// Test only the Voyage service, with two disposable identities and a real browser restart.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const {spawn,execFileSync} = require("node:child_process");
const {once} = require("node:events");
const {mkdtempSync, rmSync} = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const temp = mkdtempSync(path.join(os.tmpdir(),"vietnam-test-"));
const python = process.env.PYTHON || "python3";
const testEnv = {...process.env, TEST_DB:path.join(temp,"journal.sqlite")};
const program = `import os, json, socket, time, uvicorn
from pathlib import Path
from server import create_app
import access

db = Path(os.environ["TEST_DB"])
db.with_name("reservations.local.json").write_text(json.dumps({
    "sejour-sud": {"status":"confirmed", "title":"Hôtel test local", "address":"Rue synthétique", "hotel":"sample-test"},
    "depart": {"status":"flight", "title":"Vol de test"}
}))
with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    origin = "http://localhost:" + str(sock.getsockname()[1])
    app = create_app(db,origin=origin)
    # Keep the synthetic trip open even when testing after the real trip.
    access.END = int(time.time()) + 7 * 86400
    devices = access.Access(db)
    # Pass test values via a dedicated anonymous pipe only, never stdout or stderr.
    os.write(3, json.dumps([origin, devices.issue("alice-test"), devices.issue("bob-test")]).encode())
    os.close(3)
    uvicorn.Server(uvicorn.Config(app,access_log=False)).run(sockets=[sock])`;

const idea = "Je préfère Hoa Lư à Hang Múa.";
let step = "démarrage du serveur isolé";

async function openProfile(name) {
  const context = await chromium.launchPersistentContext(path.join(temp,name),{
    executablePath:process.env.CHROME, headless:true, viewport:{width:390,height:844},
    isMobile:true, hasTouch:true, locale:"fr-FR", args:["--disable-background-networking"]
  });
  context.setDefaultTimeout(10000);
  await context.route("https://**", route=>route.abort()); // Keep the synthetic test local.
  return context;
}

async function checkSession(page, root, forbidden) {
  const context = page.context();
  const cookie = (await context.cookies()).find(c=>c.name === "__Secure-voyage");
  assert.ok(cookie?.secure && cookie.httpOnly && ["Lax","Strict"].includes(cookie.sameSite));
  assert.equal(cookie.path,"/voyage/");
  assert.ok(cookie.expires > Date.now()/1000);
  assert.ok(!(await context.cookies(root+"/")).some(c=>c.name===cookie.name));
  const clean = await page.evaluate(async sensitive => {
    if (document.cookie.includes("__Secure-voyage")) return false;
    const containsPrivate = s => sensitive.some(value => s.includes(value));
    if (containsPrivate(JSON.stringify([localStorage,sessionStorage]))) return false;
    for (const name of await caches.keys()) {
      const cache = await caches.open(name);
      for (const req of await cache.keys()) {
        const response = await cache.match(req);
        if (/prive|retours|journal|activer|activat|api/.test(req.url)) return false;
        if (req.headers.has("cookie") || response.headers.has("set-cookie")) return false;
        if (/text|javascript|json/.test(response.headers.get("content-type")) && containsPrivate(await response.text())) return false;
      }
    }
    return true;
  }, [...forbidden, cookie.value, idea,"Hôtel test local","alice-test","bob-test","sample-test"]);
  assert.ok(clean,"Le stockage public doit rester anonyme");
  for (const route of ["prive","retours","journal.js","journal.css"]) {
    const ok = await page.evaluate(async route=>{
      const response = await fetch("/voyage/"+route);
      return response.ok && response.headers.get("cache-control")?.includes("no-store");
    },route);
    assert.ok(ok,"Lecture privée en ligne sans cache");
  }
}

async function tamCoc(page) {
  await page.locator("svg").getByRole("button",{name:"Ninh Bình (Tam Cốc)"}).click();
  await page.getByRole("button",{name:"16 jan.",exact:true}).click();
}

async function check() {
  const server = spawn(python,["-c",program],{
    cwd:__dirname,env:testEnv,
    stdio:["ignore","ignore","pipe","pipe"]
  });
  let first, second;
  try {
    let setup = "";
    server.stdio[3].on("data",b=>{setup+=b;});
    await Promise.all([once(server.stdio[3],"end"), new Promise((resolve,reject) => {
      server.stderr.on("data",b=>{if (String(b).includes("Application startup complete")) resolve();});
      server.once("exit",()=>reject(Error("Preview startup failed")));
      server.once("error",reject);
    })]);
    const [root,alice,bob] = JSON.parse(setup);
    const link = token => root+"/voyage/activer#"+token;
    const secrets = [alice,bob];
    let leaked = false;
    function observe(context) {
      context.on("request", r=>{
        if (secrets.some(t=>r.url().includes(t) || r.headers().referer?.includes(t))) leaked = true;
      });
    }
    step = "entrée publique et refus sans invite";
    first = await openProfile("first");
    observe(first);
    for (const route of ["prive","retours","journal.js","journal.css"]) {
      const r = await fetch(root+"/voyage/"+route);
      assert.equal(r.status,401);
      assert.equal(r.headers.has("www-authenticate"),false);
      assert.match(r.headers.get("cache-control"),/no-store/);
    }

    step = "collage sur le téléphone déjà installé";
    const a = first.pages()[0];
    await a.goto(root+"/voyage/");
    await a.getByText("Prêt hors ligne",{exact:true}).first().waitFor();
    await a.locator('.tabs [href="#reservations"]').click();
    await a.locator('#access summary').click();
    assert.ok(await a.locator('#access[open]').isVisible());
    assert.equal(await a.locator('a[href*="booking.com"],a[href*="checkin"],a[href*="TravelCenter"]').count(),0);
    await a.locator('#trajet-sejour-sud .private').click();
    await a.locator("#invitation").evaluate((input, value) => {
      const clipboardData = new DataTransfer();
      clipboardData.setData("text/plain", value);
      input.dispatchEvent(new ClipboardEvent("paste",{clipboardData, cancelable:true, bubbles:true}));
    }, link(alice));
    assert.ok(await a.locator("#invitation").evaluate(input=>!input.value));
    await a.locator("#activate").click();
    await a.getByText("Hôtel test local",{exact:true}).waitFor();
    assert.ok(a.url()===root+"/voyage/prive#trajet-sejour-sud","Ouverture de la fiche demandée");
    await checkSession(a,root,secrets);
    step = "fiches privées, mobile et change";
    assert.ok(await a.locator('#trajet-sejour-sud .flag.ok').isVisible());
    const links = a.locator('#trajet-sejour-sud a');
    assert.equal(await links.filter({hasText:'Fiche Booking'}).getAttribute('href'),'https://www.booking.com/hotel/vn/sample-test.html');
    assert.match(await links.filter({hasText:'Maps · Hôtel'}).getAttribute('href'), /synth%C3%A9tique/);
    assert.equal(await a.locator('a[href*="search-booking"],a[href*="checkin"]').count(),2);
    assert.equal(await a.locator('#trajet-depart a[href*="TravelCenter"]').count(),1);
    assert.equal(await a.locator('#trajet-baie .flag').textContent(),"À confirmer");
    await a.setViewportSize({width:320,height:680});
    assert.ok(await a.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await a.setViewportSize({width:390,height:844});
    await a.locator('.tools a[href="#parcours"]').click();
    await a.locator("#exchange").click();
    await a.locator("#fx-result").waitFor();
    await a.locator("#close").click();
    await tamCoc(a);
    assert.ok(await a.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await a.getByLabel("Que voudrais-tu changer ?").fill(idea);
    await a.getByRole("button",{name:"Proposer",exact:true}).click();
    await a.getByText("Proposition enregistrée.").waitFor();
    await first.close();
    first = null;

    step = "réutilisation refusée, second téléphone et geste explicite";
    second = await openProfile("second");
    observe(second);
    const b = second.pages()[0];
    let submitted = 0;
    b.on("request",r=>{if (r.method()==="POST") submitted++;});
    for (const token of secrets) {
      await b.goto("about:blank"); // Fresh navigation from a message, even after a failed attempt.
      const before = submitted;
      const response = await b.goto(link(token));
      assert.equal(response.status(),200);
      assert.equal(response.fromServiceWorker(),false);
      assert.match(response.headers()["cache-control"],/no-store/);
      await b.locator("#activate").waitFor();
      assert.ok(!b.url().includes("#"));
      assert.equal(submitted,before);
      const [activation] = await Promise.all([
        b.waitForResponse(r=>r.request().method()==="POST"), b.locator("#activate").click()
      ]);
      assert.match(activation.headers()["cache-control"],/no-store/);
      if (token===alice) {
        assert.ok(activation.status()>=400 && activation.status()<500);
        assert.equal((await second.request.get(root+"/voyage/prive")).status(),401);
      } else assert.equal(activation.status(),204);
    }
    step = "partage entre les deux comptes";
    await b.getByText("Hôtel test local",{exact:true}).waitFor();
    await checkSession(b,root,secrets);
    await tamCoc(b);
    await b.getByText("alice-test · "+idea).waitFor();
    await Promise.all([b.waitForResponse(r => r.request().method()==="PATCH" && r.status()===200), b.getByRole("combobox").selectOption("Retenue")]);
    const forged = await b.request.post(root+"/voyage/retours",{headers:{Origin:"https://example.invalid"},data:{day:16,text:"Non autorisé"}});
    assert.equal(forged.status(),403);

    step = "redémarrage complet, accès conservé et cache propre";
    first = await openProfile("first");
    observe(first);
    const reopened = first.pages()[0];
    await reopened.goto(root+"/voyage/");
    await reopened.locator(".mast .private").click();
    await tamCoc(reopened);
    await reopened.waitForFunction(() => document.querySelector("select")?.value === "Retenue");
    await reopened.locator("#saved").getByRole("button",{name:/Hoa Lư/}).waitFor();
    await checkSession(reopened,root,secrets);
    step = "révocation du deuxième appareil uniquement";
    execFileSync(python,["-c",'import os; from access import Access; Access(os.environ["TEST_DB"]).revoke("bob-test")'],
      {cwd:__dirname,env:testEnv,stdio:"ignore"});
    const revoked = await b.goto(root+"/voyage/prive");
    assert.equal(revoked.status(),401);
    await b.locator("#invitation").waitFor();
    assert.equal(await b.locator("#book").count(),0);
    assert.equal(await b.evaluate(async ()=>(await fetch("/voyage/retours")).status),401);
    await checkSession(reopened,root,secrets);
    assert.ok(!leaked);
    console.log("PASS · activation par collage et lien, usage unique, deux comptes, session après relance, favoris, cache, accès anonyme et révocation");
  } finally {
    if (first) await first.close();
    if (second) await second.close();
    if (server.exitCode === null && server.pid) {const stopped = once(server,"exit"); server.kill(); await stopped;}
    rmSync(temp,{recursive:true,force:true});
  }
}
// Do not log Playwright traces, request bodies or URLs, even for disposable invitations.
check().catch(error=>{
  const line = error.stack?.match(/check\.cjs:(\d+)/)?.[1];
  console.error("Échec du test · "+step+" · ligne "+(line||"?"));
  process.exitCode=1;
});
