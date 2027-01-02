(() => {
  // Clear the fragment before loading assets. A link preview never redeems it.
  const hash = location.hash;
  const direct = location.pathname === '/voyage/activer';
  const destination = !direct && /^#(?:reservations|parcours|recos|retours|trajet-[a-z-]+)$/.test(hash)
    ? hash : '#reservations';
  if (hash || location.search) history.replaceState(null, '', location.pathname);
  const pattern = /^[A-Za-z0-9_-]{43}$/;
  let invite = direct && pattern.test(hash.slice(1)) ? hash.slice(1) : '';

  document.addEventListener('DOMContentLoaded', () => {
    const input = document.getElementById('invitation');
    const activate = document.getElementById('activate');
    const paste = document.getElementById('paste');
    const status = document.getElementById('feedback');
    const received = document.getElementById('received');
    function show() {
      paste.hidden = !!invite;
      received.hidden = !invite;
      activate.disabled = !invite || !navigator.onLine;
      if (!navigator.onLine) status.textContent = 'Reconnectez-vous pour activer le carnet.';
    }
    function read(text) {
      const prefix = location.origin + '/voyage/activer#';
      text = text.trim();
      invite = text.startsWith(prefix) && pattern.test(text.slice(prefix.length)) ? text.slice(prefix.length) : '';
      input.value = '';
      status.textContent = invite ? '' : 'Copiez le lien complet reçu pour ce voyage.';
      if (invite) {
        received.textContent = 'Lien reçu. Confirmez pour ouvrir le carnet sur cet appareil.';
        input.blur();
      }
      show();
    }
    // Opening another invitation in the same tab may change only the fragment.
    window.addEventListener('hashchange', () => {
      if (!direct || !location.hash) return;
      const link = location.href;
      history.replaceState(null, '', location.pathname);
      read(link);
    });
    input.addEventListener('paste', e => {
      if (!e.clipboardData) return;
      e.preventDefault();
      read(e.clipboardData.getData('text/plain'));
    });
    input.addEventListener('input', () => read(input.value));
    activate.addEventListener('click', async () => {
      if (!invite || activate.disabled) return;
      activate.disabled = true;
      status.textContent = 'Activation en cours…';
      try {
        const response = await fetch('/voyage/activer', {
          method:'POST', credentials:'same-origin', cache:'no-store', redirect:'error',
          referrerPolicy:'no-referrer', headers:{'Content-Type':'text/plain'}, body:invite
        });
        if (response.status === 204) {
          invite = '';
          // A fragment change alone would leave the anonymous document on screen.
          history.replaceState(null, '', '/voyage/prive' + destination);
          location.reload();
          return;
        }
        if (response.status === 401) {
          invite = '';
          status.textContent = 'Lien déjà utilisé ou expiré. Rouvrez le carnet sur l’appareil activé ou demandez un nouveau lien.';
        } else {
          status.textContent = 'Activation indisponible. Réessayez avec une connexion stable.';
        }
      } catch {
        status.textContent = 'Vérifiez votre connexion, puis rouvrez le carnet.';
      }
      show();
    });
    window.addEventListener('pagehide', () => { invite = ''; input.value = ''; show(); });
    window.addEventListener('offline', show);
    window.addEventListener('online', () => { status.textContent = ''; show(); });
    show();
  });
})();
