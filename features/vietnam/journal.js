// Positions schématiques. Chaque étape garde le même numéro sur la carte et dans la liste.
const stops = [
  ["Saïgon", 115, 252, [
    [3,"Départ de Paris","Départ prévu de Paris-CDG, heure de Paris. Nuit en vol."],
    [4,"Arrivée à Saïgon","Arrivée prévue à SGN à 10 h 40, heure du Vietnam. Installation et repos."],
    [5,"Chợ Lớn","Explorer le marché et les rues de Chợ Lớn."],
    [6,"Musée et pause piscine","Une visite puis un après-midi au calme."]]],
  ["Bến Tre", 89, 278, [[7,"Le delta","Rejoindre Bến Tre et découvrir ses canaux."],[8,"Les cocoteraies","Parcourir le delta à vélo."]]],
  ["Hội An",178,161,[[9,"Du delta à Hội An","Après le transfert vers SGN, vol pour Đà Nẵng puis route vers Hội An."],[10,"La vieille ville","Parcourir la vieille ville de Hội An."],[11,"Plage ou sanctuaire","An Bàng si le temps le permet, ou excursion à Mỹ Sơn."]]],
  ["Huế",151,129,[[12,"Le train du col des Nuages","Rejoindre la gare de Đà Nẵng. HĐ4 de 15 h 20 à 18 h 15."],[13,"Huế impériale","Cité impériale et tombeau Minh Mạng. SE20 de nuit de 20 h 44 à 8 h 00 le lendemain."]]],
  ["Ninh Bình (Tam Cốc)",106,79,[[14,"Au pied des pitons","Arrivée du train, transfert vers Tam Cốc et visite de Bích Động."],[15,"Tràng An en barque","Barque à Tràng An entre grottes et pitons calcaires."],[16,"Hang Múa ou Hoa Lư","Choisir entre le panorama de Hang Múa et l’ancienne capitale de Hoa Lư."]]],
  ["Hạ Long",139,48,[[17,"Une nuit dans la baie","Route vers Tuần Châu. Parcours dans la baie à vérifier."]]],
  ["Hanoï",88,40,[[18,"Du bateau au vieux quartier","Débarquement puis transfert vers Hanoï. Balade dans le vieux quartier."],[19,"Hoàn Kiếm","Faire le tour du lac et explorer les rues voisines."],[20,"Le Temple de la Littérature","Visite du temple et temps libre dans le vieux quartier."],[21,"Dernière balade","Dernière balade et départ pour Paris via Canton."],[22,"Retour à Paris","Arrivée prévue à 6 h 40, heure de Paris."]]]
];
const el = id => document.getElementById(id);
// Local, private content is data, never HTML. Keep the built-in fallback when
// a section is absent or invalid; never copy arbitrary attributes or markup.
function readPrivateNotes() {
  const book = el("book");
  const raw = book.dataset.notes;
  book.removeAttribute("data-notes");
  let data;
  try { data = JSON.parse(raw); } catch { return {}; }
  const tags = new Set(["h2","h3","summary","details","p","strong","a"]);
  function node(item, depth = 0) {
    if (typeof item === "string") return document.createTextNode(item);
    if (depth > 6 || !tags.has(item?.tag) || !Array.isArray(item.children)) throw Error();
    const element = document.createElement(item.tag);
    const id = item.attrs?.id;
    if ((item.tag === "details" && /^recos-[a-z-]+$/.test(id) && id !== "recos-title") ||
        (item.tag === "h2" && id === "recos-title")) element.id = id;
    if (item.tag === "a") {
      const url = new URL(item.attrs?.href);
      if (url.protocol !== "https:" || url.username || url.password) throw Error();
      element.href = url.href;
      element.rel = "noopener noreferrer";
    }
    for (const child of item.children) element.append(node(child, depth + 1));
    return element;
  }
  for (const section of ["options","recos"]) {
    const items = data?.[section];
    if (!Array.isArray(items) || !items.length) continue;
    try { el(section).replaceChildren(...items.map(item => node(item))); }
    catch { /* Leave this section's fallback intact. */ }
  }
  return data?.days || {};
}
const privateDays = readPrivateNotes();
const svg = tag => document.createElementNS("http://www.w3.org/2000/svg",tag);
const path = svg("polyline");
path.setAttribute("points",stops.map(([,x,y]) => [x,y].join(",")).join(" "));
el("map").append(path);
let selected;
let notes = [];
let loaded = false;
function button(label, action, active) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = label;
  b.onclick = action;
  b.setAttribute("aria-pressed", String(active));
  return b;
}
const markers = stops.map(([label,x,y,days],i) => {
  const g = svg("g");
  g.setAttribute("transform","translate("+x+" "+y+")");
  g.setAttribute("role","button");
  g.setAttribute("tabindex","0");
  g.setAttribute("aria-label",label);
  g.onclick = () => select(days[0][0]);
  g.onkeydown = e => {
    if (["Enter"," "].includes(e.key)) { e.preventDefault(); g.onclick(); }
  };
  const circle = svg("circle");
  circle.setAttribute("r","13");
  const number = svg("text");
  number.setAttribute("text-anchor","middle");
  number.setAttribute("y","4");
  number.textContent = String(i+1);
  g.append(circle,number);
  el("map").append(g);
  return g;
});
function select(day) {
  selected = day;
  const [label,,,days] = stops.find(s => s[3].some(d => d[0] === day));
  const [,title,detail] = days.find(d => d[0] === day);
  el("stops").replaceChildren(...stops.map(([name,,,items],i) => {
    markers[i].setAttribute("aria-pressed",String(label === name));
    return button((i+1)+" · "+name,() => select(items[0][0]),label === name);
  }));
  el("location").textContent = label;
  const cards = {"Saïgon":"recos-saigon", "Ninh Bình (Tam Cốc)":"recos-tam-coc", "Hanoï":"recos-hanoi"};
  const card = document.getElementById(cards[label]);
  const link = el("step-recos");
  link.hidden = !card;
  if (card) {
    link.href = "#" + card.id;
    link.textContent = "Les recos à " + label;
    link.onclick = () => { card.open = true; };
  }
  el("dates").replaceChildren(...days.map(([d]) => button(d+" jan.",() => select(d),d === day)));
  el("date").textContent = day+" JANVIER 2027";
  el("title").textContent = title;
  el("detail").textContent = typeof privateDays[day] === "string" ? privateDays[day] : detail;
  const target = day === 22 ? Voyage.steps.at(-1) :
    Voyage.current(new Date("2027-01-"+String(day).padStart(2,"0")+"T12:00:00+07:00"));
  el("step-book").href = target ? "#trajet-" + target.id : "#reservations";
  el("idea").value = "";
  showNotes();
}
let expired = false;
function hideBook() {
  el("panel").close();
  document.body.hidden = true;
}
// A restored document can belong to a revoked or replaced session. Require
// a fresh authenticated document before displaying any part of it again.
window.addEventListener("pagehide", event => { if (event.persisted) hideBook(); });
window.addEventListener("pageshow", event => {
  if (event.persisted) {
    hideBook();
    location.reload();
  }
});
async function api(url, method, payload) {
  const response = await fetch("retours"+url,{method,cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
  if (response.status === 401) {
    if (!expired) {
      expired = true;
      hideBook();
      location.replace("/voyage/prive");
    }
    throw Error("Accès au carnet expiré.");
  }
  if (!response.ok) throw Error("Impossible de joindre le carnet partagé.");
  return response.json();
}
// Favourites are a view of existing accepted proposals. Keep the same
// authenticated API and decision states, without a second copy on disk.
function showSaved() {
  const saved = el("saved");
  const kept = notes.filter(row => row.state === "Retenue");
  saved.replaceChildren(...kept.map(row => button(row.day+" jan. · "+row.text, () => {
    select(row.day);
    el("location").scrollIntoView();
  }, selected === row.day)));
  if (!kept.length) saved.textContent = loaded ? "Les propositions retenues apparaîtront ici." : "Chargement…";
}
function showNotes() {
  showSaved();
  const list = el("notes");
  list.replaceChildren();
  const current = notes.filter(row => row.day === selected);
  if (!current.length) list.textContent = loaded ? "Aucune proposition pour cette journée." : "Chargement des propositions…";
  for (const row of current) {
    const p = document.createElement("p");
    p.textContent = row.author+" · "+row.text;
    const state = document.createElement("select");
    state.setAttribute("aria-label","État de la proposition de "+row.author);
    for (const option of ["À discuter","Retenue","Écartée"]) state.add(new Option(option,option,false,option === row.state));
    state.disabled = !navigator.onLine;
    state.onchange = async () => {
      try { await api("/"+row.id,"PATCH",{state:state.value}); await refresh(); }
      catch(e) { state.value = row.state; el("message").textContent = e.message; }
    };
    list.append(p,state);
  }
}
async function refresh() {
  if (!navigator.onLine || expired) return;
  try {notes = await api("","GET"); loaded = true; showNotes();}
  catch(e) {el("message").textContent = e.message;}
}
el("idea").form.onsubmit = async e => {
  e.preventDefault();
  const submit = e.currentTarget.querySelector("button");
  submit.disabled = true;
  const day = selected;
  try {
    await api("","POST",{day,text:el("idea").value});
    if (day === selected) el("idea").value = "";
    el("message").textContent = "Proposition enregistrée.";
    await refresh();
  } catch(e) {el("message").textContent = e.message;}
  finally {submit.disabled = !navigator.onLine;}
};
const date = new Intl.DateTimeFormat("sv-SE", {timeZone:"Asia/Ho_Chi_Minh"}).format(new Date());
select(date < "2027-01-03" ? 3 : date > "2027-01-22" ? 22 : Number(date.slice(-2)));
el("exchange").onclick = () => el("panel").showModal();
el("close").onclick = () => el("panel").close();
function network() {
  el("network").hidden = navigator.onLine;
  document.body.classList.toggle("offline", !navigator.onLine);
  for (const field of document.querySelectorAll("#notes select, #idea, #idea + button")) {
    field.disabled = !navigator.onLine;
  }
  if (navigator.onLine) refresh();
}
window.addEventListener("offline",network);
window.addEventListener("online",network);
network();
window.addEventListener("focus",refresh);
setInterval(() => {if (!document.hidden) refresh();},15000);

// Called only inside the protected document. Provider links never carry a passenger,
// reservation number, ticket or PIN. The public timeline knows none of these links.
function renderBook() {
  const book = el("book");
  const records = JSON.parse(book.dataset.records);
  book.removeAttribute("data-records");
  el("unavailable").hidden = Object.keys(records).length !== 0;
  const focus = Voyage.current();
  el("now").hidden = !focus;
  if (focus) el("now").href = "#trajet-" + focus.id;
  for (const step of Voyage.steps) {
    const row = Voyage.card(step);
    const record = records[step.id] || {};
    const confirmed = record.status === "confirmed";
    const status = confirmed ? "Confirmé" : record.status === "flight" ? "Vol renseigné" : "À confirmer";
    row.querySelector(".trip-date").append(Voyage.element("span", status, confirmed ? "flag ok" : "flag"));
    if (step === focus) row.setAttribute("aria-current","step");
    const actions = row.querySelector(".trip-links");
    function action(label, href) {
      const link = Voyage.external(label, href);
      link.classList.add("primary");
      actions.prepend(link);
    }
    function note(text, style) {
      if (text) actions.before(Voyage.element("p",text,style));
    }
    if (record.title) note(record.title,"specific");
    note(record.note);
    if (record.address) {
      note(record.address,"specific");
      actions.prepend(Voyage.map(["Hôtel", record.title+", "+record.address]));
    }
    if (record.hotel) {
      action("Fiche Booking", "https://www.booking.com/hotel/vn/" + record.hotel + ".html");
      action("Mes réservations Booking", "https://secure.booking.com/myreservations.fr.html");
      note("Utilisez le compte Booking ayant réservé ou l’e-mail de confirmation. Le PIN éventuel se saisit sur Booking.");
    }
    if (step.site === "china") {
      action("Gérer le vol et s’enregistrer", "https://extint.csair.com/content/TravelCenter/login.html?country=eu&lang=fr&subsite=EU_FR");
      note("China Southern demande le numéro de billet ou de document, le nom, le prénom et les détails du vol.");
    } else if (step.site === "vietjet") {
      action("Enregistrement", "https://www.vietjetair.com/en/checkin");
      action("Gérer le vol et les bagages", "https://www.vietjetair.com/en/my/search-booking");
      note("Sur Vietjet, utilisez le code de réservation et le nom du billet. Les prénoms peuvent aussi être demandés.");
    } else if (step.site === "lotus") {
      action("Guide d’embarquement", "https://lotustrain.vn/essential-guide-for-your-lotus-train-journey-8939.html");
    }
    if (step.site === "rail" || step.site === "lotus") {
      note("Présentez le billet reçu lors de la réservation. Les liens ci-dessous sont informatifs.");
    }
    if (step.id === "baie") {
      const option = Voyage.element("a","Voir les options");
      option.href = "#options";
      option.onclick = () => { el("options").open = true; };
      actions.append(option);
    }
    book.append(row);
  }
  const jump = location.hash.slice(1);
  if (jump.startsWith("trajet-") || jump === "reservations") el(jump)?.scrollIntoView();
}
renderBook();
