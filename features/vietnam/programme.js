(() => {
  const $ = id => document.getElementById(id);
  const all = selector => [...document.querySelectorAll(selector)];
  const schedule = $('schedule');
  for (const step of Voyage.steps) {
    const card = Voyage.card(step);
    const open = Voyage.element('a', 'Détails privés', 'private');
    open.href = 'prive#' + card.id;
    card.querySelector('.trip-links').append(open);
    schedule.append(card);
  }
  const days = all('.itinerary time');
  const stops = all('.itinerary article').map((article, index) => {
    const id = article.id;
    const card = $('fiche-' + id);
    const photo = card.querySelector('img');
    const name = article.querySelector('h3').textContent;
    const dates = card.querySelector('small').textContent;
    const link = document.createElement('a');
    link.href = '#carte/' + id;
    link.append(photo.cloneNode(), document.createElement('strong'), document.createElement('small'));
    link.querySelector('img').alt = '';
    link.querySelector('strong').textContent = name;
    link.querySelector('small').textContent = dates.split(' · ')[0];
    document.querySelector('.rail').append(link);

    const imageLink = document.createElement('a');
    imageLink.href = link.href;
    imageLink.className = 'stop-title';
    imageLink.append(photo.cloneNode(), article.querySelector('h3'), document.createElement('span'));
    imageLink.querySelector('img').alt = '';
    imageLink.lastChild.className = 'chevron';
    article.prepend(imageLink);

    const maps = document.createElement('a');
    maps.className = 'maps';
    maps.href = 'https://maps.apple.com/?q=' + encodeURIComponent(name + ', Vietnam');
    maps.rel = 'noreferrer';
    maps.textContent = 'Ouvrir dans Plans';
    card.querySelector('.copy').append(maps);
    const trip = Voyage.steps.find(s => s.stop === id);
    const practical = Voyage.element('a', 'Trajets et résas');
    practical.href = '#reservations/' + trip.id;
    card.querySelector('.copy').append(practical);
    const places = $('adresses-' + id);
    if (places) {
      const recos = document.createElement('a');
      recos.href = '#recos/' + id;
      recos.textContent = 'Bonnes adresses';
      card.querySelector('.copy').append(recos);
    }
    return {id, card, photo, name, dates, index};
  });
  const stopById = id => stops.find(s => s.id === id);
  const zones = {vn: 'Asia/Ho_Chi_Minh', paris: 'Europe/Paris'};
  function dateIn(timeZone, now) {
    return new Intl.DateTimeFormat('sv-SE', {timeZone, year:'numeric', month:'2-digit', day:'2-digit'}).format(now);
  }

  // Civil days follow Vietnam, except for departure and return in Paris.
  // Time-stamped legs use the actual UTC offset of each destination.
  let current, lastDate;
  function refreshDay() {
    const now = new Date();
    const vn = dateIn(zones.vn, now);
    const paris = dateIn(zones.paris, now);
    const leg = Voyage.current(now);
    const key = vn + paris + (leg?.id || '');
    if (key === lastDate) return;
    lastDate = key;
    const first = days[0], last = days.at(-1);
    const upcoming = paris < first.dateTime;
    const finished = paris > last.dateTime;
    const today = upcoming ? first : vn >= last.dateTime ? last : days.find(t => t.dateTime === vn) || first;
    const day = today.closest('article');
    current = stopById(day.id);
    for (const t of days) t.removeAttribute('aria-current');
    if (!upcoming && !finished && (today !== last || paris === last.dateTime)) {
      today.setAttribute('aria-current','date');
    }
    $('scene').src = current.photo.getAttribute('src');
    $('scene').alt = current.photo.alt;
    $('when').textContent = finished ? 'Dernière étape' : today === first ? 'Prochaine étape' :
      today === last ? 'Vol retour' : 'Aujourd’hui au Vietnam';
    $('where').textContent = current.name.split(' (')[0];
    $('stay').textContent = current.dates;
    const next = stops[current.index + 1];
    $('next').hidden = !next || today === first;
    if (next) {
      $('next').href = '#carte/' + next.id;
      $('next-stop').textContent = 'Ensuite · ' + next.name + ' · ' + next.dates.split(' · ')[0];
    }
    $('hero').href = '#carte/' + day.id;
    $('day-link').href = '#' + day.id;
    $('day-title').textContent = today.textContent + ' · ' + (finished ? 'Retour à Paris' : 'Au programme');
    $('plan').textContent = today.parentElement.nextElementSibling.textContent;
    const actions = $('day-actions');
    const book = $('day-book');
    const hotel = $('day-hotel');
    const stay = leg && Voyage.steps.find(s => s.stop === leg.stop && !s.site && s.id !== 'baie');
    hotel.hidden = !stay || stay === leg || leg.id === 'retour';
    if (stay) hotel.href = 'prive#trajet-' + stay.id;
    book.querySelector('span').textContent = leg?.type === 'Vol' ? 'Mon vol' :
      leg?.type.startsWith('Train') ? 'Mon train' : stay === leg && leg ? 'Mon hôtel' : 'Mes résas';
    actions.querySelector('.map-link')?.remove();
    const cardId = leg ? 'trajet-' + leg.id : 'reservations';
    book.href = 'prive#' + cardId;
    $('jump').hidden = !leg;
    $('jump').href = leg ? '#reservations/' + leg.id : '#reservations';
    $('jump').textContent = upcoming ? 'Départ ↓' : 'Étape en cours ↓';
    for (const card of schedule.children) {
      if (card.id === cardId) card.setAttribute('aria-current','step');
      else card.removeAttribute('aria-current');
    }
    if (leg) {
      actions.prepend(Voyage.map(Voyage.places[leg.maps[0]]));
      if (leg.site || leg.id === 'baie') {
        $('day-title').textContent = leg.date + ' · ' + leg.title;
        $('plan').textContent = leg.text;
        $('day-link').href = '#reservations/' + leg.id;
      }
    } else {
      $('day-title').textContent = '22 janvier · Retour à Paris';
      $('plan').textContent = finished ? 'Revoir le programme du voyage' : 'Arrivée prévue à 6 h 40, heure de Paris.';
    }
    const flight = ['2027-01-03', '2027-01-09', '2027-01-21', '2027-01-22'].includes(today.dateTime);
    $('day-symbol').setAttribute('href', flight ? '#plane' : '#pin');
  }

  const links = all('.atlas a');
  let chosen;
  function selectStop(stop) {
    chosen = stop;
    for (const s of stops) s.card.hidden = s !== stop;
    for (const a of links) {
      if (a.getAttribute('href') === '#' + stop.id) a.setAttribute('aria-current','location');
      else a.removeAttribute('aria-current');
    }
  }

  function navigate(moveFocus) {
    refreshDay();
    const [key, detail] = location.hash.slice(1).split('/');
    const day = stopById(key);
    const view = day ? 'programme' : ['carte','recos','programme','reservations'].includes(key) ? key : 'voyage';
    for (const section of all('.view')) section.hidden = section.id !== view;
    for (const tab of all('.tabs a')) {
      if (tab.hash === '#' + (view === 'recos' ? 'carte' : view)) tab.setAttribute('aria-current','page');
      else tab.removeAttribute('aria-current');
    }
    if (view === 'carte') selectStop(stopById(detail) || chosen || current);
    const place = view === 'recos' && stopById(detail) && $('adresses-' + detail);
    if (place) place.open = true;
    const showCard = view === 'carte' && stopById(detail) && matchMedia('(max-width:760px)').matches;
    const help = view === 'reservations' && detail === 'acces' && $('access');
    if (help) help.open = true;
    const trip = view === 'reservations' && Voyage.steps.some(s => s.id === detail) && $('trajet-' + detail);
    const target = help || trip || place || (day ? $(day.id) : showCard ? chosen.card : $(view));
    target.tabIndex = -1;
    if (moveFocus) target.focus({preventScroll:true});
    if (help || trip || day || place || showCard) target.scrollIntoView({block:'start'});
    else window.scrollTo(0,0);
  }
  for (const a of links) {
    a.addEventListener('click', event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const stop = stopById(a.getAttribute('href').slice(1));
      selectStop(stop);
      history.replaceState(null, '', '#carte/' + stop.id);
      stop.card.querySelector('h3').focus({preventScroll:true});
      if (matchMedia('(max-width: 760px)').matches) stop.card.scrollIntoView({block:'start'});
    });
  }
  for (const tab of all('.tabs a')) {
    tab.addEventListener('click', () => { if (location.hash === tab.hash) navigate(true); });
  }
  window.addEventListener('hashchange', () => navigate(true));
  navigate(false);
  setInterval(refreshDay, 60000);

  const dialog = $('panel');
  $('exchange').onclick = () => {
    $('drawer').append($('change'));
    dialog.showModal();
  };
  dialog.addEventListener('close', () => $('change-dock').append($('change')));
  for (const close of all('dialog .dismiss')) close.onclick = () => close.closest('dialog').close();
  for (const link of all('.private')) {
    link.addEventListener('click', e => {
      if (!navigator.onLine) { e.preventDefault(); $('guide').showModal(); }
    });
  }

  // A registered worker alone does not guarantee that all resources are on disk.
  function status(label) {
    $('ready').textContent = label;
    $('cache-state').textContent = label;
  }
  $('help').onclick = $('ready').onclick = () => $('guide').showModal();
  function connection() {
    $('offline').hidden = navigator.onLine;
    document.body.classList.toggle('offline', !navigator.onLine);
    $('open-book').textContent = navigator.onLine ? 'Mes vols, hôtels et liens Booking' : 'Carnet indisponible hors ligne';
  }
  connection();
  window.addEventListener('offline', connection);
  window.addEventListener('online', connection);
  const failure = 'Hors ligne non garanti';
  const sw = navigator.serviceWorker;
  async function checkCache() {
    if (!sw) return status(failure);
    try {
      const registration = await sw.getRegistration('/voyage/');
      const worker = registration?.active;
      if (!worker || registration.scope !== location.origin + '/voyage/') return status(failure);
      const channel = new MessageChannel();
      const timer = setTimeout(() => { channel.port1.close(); status(failure); }, 15000);
      channel.port1.onmessage = ({data}) => {
        clearTimeout(timer);
        channel.port1.close();
        status(data?.type === 'VOYAGE_STATUS' && data.ready ? 'Prêt hors ligne' : failure);
      };
      worker.postMessage({type:'VOYAGE_STATUS', repair:navigator.onLine}, [channel.port2]);
    } catch { status(failure); }
  }
  async function prepare() {
    if (!sw) return status(failure);
    try {
      const existing = await sw.getRegistration('/voyage/');
      if (existing?.active && existing.scope === location.origin + '/voyage/') checkCache();
      if (!navigator.onLine) return;
      const registration = await sw.register('/voyage/sw.js', {scope:'/voyage/', updateViaCache:'none'});
      const worker = registration.installing;
      worker?.addEventListener('statechange', () => {
        if (worker.state === 'redundant' && !registration.active) status(failure);
      });
      if (registration.active) checkCache();
      else if (!worker && !registration.waiting) status(failure);
    } catch { checkCache(); }
  }
  sw?.addEventListener('controllerchange', checkCache);
  window.addEventListener('online', prepare);
  window.addEventListener('pageshow', event => {
    refreshDay();
    connection();
    if (event.persisted) checkCache();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) { refreshDay(); connection(); checkCache(); }
  });
  prepare();
})();
