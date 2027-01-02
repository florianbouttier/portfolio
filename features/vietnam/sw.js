/* VERSION and FILES (public paths with their integrity hashes) come from server.py. */
const prefix = 'alpharank-voyage-public-';
const current = prefix + VERSION;

async function download([path, integrity]) {
  const response = await fetch(path, {
    integrity, mode: 'same-origin', credentials: 'omit', redirect: 'error',
    cache: 'no-store', referrerPolicy: 'no-referrer'
  });
  const control = response.headers.get('Cache-Control') || '';
  if (response.status !== 200 || response.redirected || response.url !== self.location.origin + path ||
      !/\bpublic\b/i.test(control) || /\b(private|no-store)\b/i.test(control)) {
    throw new Error('Ressource publique indisponible : ' + path);
  }

  // Rebuild a response with only the headers needed to serve the programme.
  const headers = new Headers();
  for (const name of ['Content-Type', 'Content-Security-Policy', 'Referrer-Policy',
                      'X-Frame-Options', 'X-Content-Type-Options', 'X-Robots-Tag']) {
    if (response.headers.has(name)) headers.set(name, response.headers.get(name));
  }
  return [path, new Response(await response.arrayBuffer(), {headers})];
}

async function install() {
  // Verify the whole itinerary before touching storage. Keep the last working version on failure.
  const files = await Promise.all(Object.entries(FILES).map(download));
  const cache = await caches.open(current);
  try {
    for (const [path, response] of files) await cache.put(path, response);
  } catch (error) {
    await caches.delete(current);
    throw error;
  }
  await self.skipWaiting();
}

self.addEventListener('install', event => event.waitUntil(install()));

self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const name of await caches.keys()) {
    if (name.startsWith(prefix) && name !== current) await caches.delete(name);
  }
  await self.clients.claim();
})()));

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || request.headers.has('authorization') ||
      request.headers.has('cookie') || request.headers.has('range')) return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.search ||
      !Object.prototype.hasOwnProperty.call(FILES, url.pathname)) return;

  // No catch-all HTML fallback, no write on navigation, no external or private content.
  event.respondWith(caches.match(url.pathname, {cacheName: current})
    .then(hit => hit || fetch(request)));
});

let repairing;
async function checkCache(repair) {
  const cache = await caches.open(current);
  const urls = new Set((await cache.keys()).map(key => key.url));
  const missing = Object.entries(FILES).filter(([path]) => !urls.has(self.location.origin + path));
  if (missing.length && repair) {
    // At most one explicit repair in flight. Never discard usable files if the network fails.
    if (!repairing) {
      repairing = Promise.all(missing.map(download)).then(async files => {
        for (const [path, response] of files) await cache.put(path, response);
      }).finally(() => { repairing = null; });
    }
    await repairing;
    return checkCache(false);
  }
  return !missing.length && urls.size === Object.keys(FILES).length;
}

self.addEventListener('message', event => {
  const port = event.ports[0];
  if (event.data?.type !== 'VOYAGE_STATUS' || !port || event.source?.type !== 'window') return;
  const client = new URL(event.source.url);
  if (client.origin !== self.location.origin || client.pathname !== '/voyage/' || client.search) return;
  event.waitUntil(checkCache(event.data.repair === true).catch(() => false).then(ready => {
    port.postMessage({type: 'VOYAGE_STATUS', ready, version: VERSION});
  }));
});
