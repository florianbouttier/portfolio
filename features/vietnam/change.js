(() => {
  const panel = document.getElementById('change');
  if (!panel) return;

  const endpoint = 'https://open.er-api.com/v6/latest/EUR';
  // Saved from this endpoint on 2 Jan 2027, 00:02:31 UTC. Never re-date the fallback.
  const snapshot = {rate: 27487.443439, time: 1798848151000};
  const day = 86400000;
  const key = 'voyage.eur-vnd.v1';
  const dong = new Intl.NumberFormat('fr-FR', {maximumFractionDigits: 0});
  const euro = new Intl.NumberFormat('fr-FR', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const stamp = new Intl.DateTimeFormat('fr-FR', {
    day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
    timeZone: 'Asia/Ho_Chi_Minh'
  });

  // Dots and commas in VND are grouping separators only. Don't silently turn
  // a malformed price, a decimal or a pasted abbreviation into another amount.
  function parse(text, vnd) {
    const raw = text.trim().replace(/[\u00a0\u202f]/g, ' ');
    const grouped = vnd ? /^\d{1,3}([., ])\d{3}(?:\1\d{3})*$/ : /^\d{1,3}( \d{3})+([,.]\d{0,2})?$/;
    if (grouped.test(raw)) return Number(vnd ? raw.replace(/[., ]/g, '') : raw.replaceAll(' ', '').replace(',', '.'));
    if ((vnd ? /^\d+$/ : /^\d+([.,]\d{0,2})?$/).test(raw)) return Number(raw.replace(',', '.'));
    return null;
  }

  function valid(quote) {
    return Number.isFinite(quote?.rate) && quote.rate >= 1000 && quote.rate <= 1000000 &&
      Number.isSafeInteger(quote.time) && quote.time > 0 && quote.time <= Date.now();
  }

  function read(name) {
    try {
      const quote = JSON.parse(localStorage.getItem(key + name));
      if (valid(quote)) return quote;
    } catch { /* An unavailable local store must not prevent use in memory. */ }
    return null;
  }

  function save(name, quote) {
    try {
      if (quote) localStorage.setItem(key + name, JSON.stringify(quote));
      else localStorage.removeItem(key + name);
    } catch {
      find('#fx-storage').textContent = 'Taux non enregistré sur cet appareil.';
    }
  }

  let reference = read('.reference');
  if (valid(snapshot) && (!reference || snapshot.time > reference.time)) reference = snapshot;
  let manual = read('.manual');
  let vnd = true;
  let amount = 100000;
  let busy = false;
  let failed = false;
  let fetchedAt = 0;
  const find = selector => panel.querySelector(selector);
  panel.innerHTML = `
    <div class="fx-heading">
      <h2 id="fx-title">Convertisseur</h2>
      <button id="fx-edit" type="button" aria-expanded="false" aria-controls="fx-form">Modifier le taux</button>
    </div>
    <div class="fx-pair">
      <label class="fx-field"><span id="fx-from"></span>
        <input id="fx-amount" type="text" inputmode="numeric" enterkeyhint="done" autocomplete="off" placeholder="0" aria-describedby="fx-error">
      </label>
      <button id="fx-swap" type="button" aria-label="Inverser les devises">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h16l-4-4M20 16H4l4 4"/></svg>
      </button>
      <div class="fx-field"><span id="fx-to"></span><output id="fx-result" for="fx-amount" aria-labelledby="fx-to"></output></div>
    </div>
    <div class="fx-presets"></div>
    <p id="fx-error" role="alert"></p>
    <p class="fx-info"><span id="fx-rate"></span> <span id="fx-source"></span>
      <a href="https://www.exchangerate-api.com" target="_blank" rel="noopener noreferrer" aria-label="Rates By Exchange Rate API">ExchangeRate-API</a>
      <br><span id="fx-date"></span>Estimation hors frais</p>
    <p id="fx-status" role="status"></p><p id="fx-storage" role="status"></p>
    <form id="fx-form" hidden>
      <label for="fx-manual">Taux manuel · nombre de ₫ pour 1 €</label>
      <div><input id="fx-manual" type="text" inputmode="decimal" autocomplete="off" required>
        <button type="submit">Appliquer</button></div>
      <button id="fx-auto" type="button">Revenir au taux de référence</button>
    </form>`;
  panel.setAttribute('aria-labelledby', 'fx-title');
  const input = find('#fx-amount');
  const result = find('#fx-result');
  const edit = find('#fx-manual');

  function update() {
    const quote = manual || reference;
    const invalid = amount === null && input.value.trim() !== '';
    input.setAttribute('aria-invalid', String(invalid));
    const hint = vnd ? 'Entrez un montant entier en ₫ (1 000 milliards maximum).'
      : 'Entrez un montant en € (100 millions maximum, 2 décimales).';
    find('#fx-error').textContent = invalid ? hint : '';
    const value = amount !== null && quote ? (vnd ? amount / quote.rate : amount * quote.rate) : null;
    result.value = value === null ? '—' : (vnd ? euro.format(value) + ' €' : dong.format(value) + ' ₫');
    find('.fx-pair').classList.toggle('fx-wide', input.value.length > 9 || result.value.length > 11);

    find('#fx-rate').textContent = quote ? '1 € ≈ ' + euro.format(quote.rate) + ' ₫ ·' : '';
    find('#fx-source').textContent = manual ? 'Saisie manuelle' : '';
    find('.fx-info a').hidden = !!manual || !quote;
    find('#fx-date').textContent = quote ? stamp.format(quote.time) + ' (VN) · ' : '';
    let status = '';
    if (!quote) status = busy ? 'Recherche du taux…' : 'Taux indisponible. Saisissez un taux manuel.';
    else if (Date.now() - quote.time >= 2 * day) status = 'Taux de plus de 48 h. Vérifiez ou modifiez le taux.';
    else if (!manual && failed) status = 'Actualisation impossible. Dernier taux connu affiché.';
    find('#fx-status').textContent = status;
  }

  function showAmount() {
    input.value = amount === null ? '' : (vnd ? dong : euro).format(amount);
    update();
  }

  function direction() {
    find('#fx-from').textContent = vnd ? 'VND · ₫' : 'EUR · €';
    find('#fx-to').textContent = vnd ? 'EUR' : 'VND';
    input.inputMode = vnd ? 'numeric' : 'decimal';
    const presets = vnd ? [50000, 100000, 200000, 500000, 1000000] : [5, 10, 20, 50];
    find('.fx-presets').replaceChildren(...presets.map(n => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = vnd ? (n === 1000000 ? '1 M' : n / 1000 + ' k') : n + ' €';
      button.setAttribute('aria-label', dong.format(n) + (vnd ? ' ₫' : ' €'));
      button.onclick = () => { amount = n; showAmount(); };
      return button;
    }));
    showAmount();
  }

  input.onfocus = () => {
    if (amount !== null) input.value = vnd ? String(Math.round(amount)) : amount.toFixed(2).replace('.', ',');
    input.select();
  };
  input.oninput = () => {
    amount = parse(input.value, vnd);
    if (amount !== null && amount > (vnd ? 1e12 : 1e8)) amount = null;
    update();
  };
  input.onblur = () => { if (amount !== null) showAmount(); };
  input.onkeydown = event => { if (event.key === 'Enter') input.blur(); };
  find('#fx-swap').onclick = () => {
    const quote = manual || reference;
    // Keep full precision across repeated swaps, only round for display.
    amount = amount === null || !quote ? null : (vnd ? amount / quote.rate : amount * quote.rate);
    vnd = !vnd;
    direction();
  };

  function editor(open) {
    find('#fx-form').hidden = !open;
    find('#fx-edit').setAttribute('aria-expanded', String(open));
    find('#fx-edit').textContent = open ? 'Fermer' : 'Modifier le taux';
    if (open) {
      edit.value = (manual || reference)?.rate.toFixed(2).replace('.', ',') ?? '';
      edit.setCustomValidity('');
      edit.focus();
      edit.select();
    }
  }

  find('#fx-edit').onclick = () => editor(find('#fx-form').hidden);
  edit.oninput = () => edit.setCustomValidity('');
  find('#fx-form').onsubmit = event => {
    event.preventDefault();
    const quote = {rate: parse(edit.value, false), time: Date.now()};
    if (!valid(quote)) {
      edit.setCustomValidity('Indiquez le nombre de dôngs pour 1 €, de 1 000 à 1 000 000, sans abréviation.');
      edit.reportValidity();
      return;
    }
    manual = quote;
    save('.manual', manual);
    editor(false);
    update();
  };
  find('#fx-auto').onclick = () => {
    manual = null;
    save('.manual', null);
    editor(false);
    refresh();
  };

  async function refresh() {
    update();
    if (location.pathname !== '/voyage/' || busy || !navigator.onLine) return;
    if (reference && reference !== snapshot && Date.now() - reference.time < day) return;
    if (Date.now() - fetchedAt < 3600000) return;
    busy = true;
    update();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 6000);
    try {
      const response = await fetch(endpoint, {credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer',
        redirect: 'error', signal: controller.signal});
      if (!response.ok) throw Error();
      const data = await response.json();
      const quote = {rate: data.rates?.VND, time: data.time_last_update_unix * 1000};
      if (data.result !== 'success' || data.base_code !== 'EUR' || !valid(quote) ||
          (reference && quote.time < reference.time)) throw Error();
      fetchedAt = Date.now();
      reference = quote;
      save('.reference', reference);
      failed = false;
    } catch {
      failed = true;
    } finally {
      clearTimeout(timer);
      busy = false;
      update();
    }
  }

  direction();
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 3600000);
  window.addEventListener('online', refresh);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
