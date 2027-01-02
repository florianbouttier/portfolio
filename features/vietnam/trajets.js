// Only the public programme belongs here. Dates are local to each airport or station.
// The same stages are used for the home shortcut, the public list and the private book.
const Voyage = (() => {
  const places = {
    cdg: ['CDG T1', 'Aéroport Paris-Charles de Gaulle Terminal 1, Roissy-en-France'],
    can: ['CAN T2', 'Guangzhou Baiyun International Airport Terminal 2, Guangzhou, China'],
    sgn: ['SGN T2', 'Tan Son Nhat International Airport Terminal 2, Ho Chi Minh City, Vietnam'],
    domestic: ['SGN T1', 'Tan Son Nhat Airport Domestic Terminal 1, Ho Chi Minh City, Vietnam'],
    dad: ['DAD T1', 'Da Nang International Airport Domestic Terminal 1, Đà Nẵng, Vietnam'],
    han: ['HAN', 'Noi Bai International Airport, Hanoi, Vietnam'],
    returnCan: ['CAN', 'Guangzhou Baiyun International Airport, China'],
    returnCdg: ['CDG', 'Aéroport Paris-Charles de Gaulle, France'],
    danang: ['Gare de Đà Nẵng', 'Ga Đà Nẵng, 202 Hải Phòng, Thanh Khê, Đà Nẵng, Vietnam'],
    hue: ['Gare de Huế', 'Ga Huế, Bùi Thị Xuân, Huế, Vietnam'],
    ninh: ['Gare de Ninh Bình', 'Ga Ninh Bình, Ngô Gia Tự, Hoa Lư, Ninh Bình, Vietnam'],
    port: ['Port de Tuần Châu', 'Tuan Chau International Marina, Hạ Long, Vietnam'],
    saigon: ['Bến Thành', 'Chợ Bến Thành, Quận 1, Thành phố Hồ Chí Minh, Vietnam'],
    delta: ['Bến Tre', 'Bến Tre, Vietnam'],
    hoi: ['Vieille ville', 'Phố cổ Hội An, Quảng Nam, Vietnam'],
    imperial: ['Cité impériale', 'Đại Nội Huế, Vietnam'],
    tam: ['Tam Cốc', 'Bến thuyền Tam Cốc, Ninh Bình, Vietnam'],
    hanoi: ['Hoàn Kiếm', 'Hồ Hoàn Kiếm, Hà Nội, Vietnam']
  };
  const sites = {
    china: ['China Southern', 'https://www.csair.com/eu/fr/index.shtml'],
    vietjet: ['Vietjet', 'https://www.vietjetair.com/en'],
    rail: ['Vietnam Railways', 'https://ketnoidisan.dsvn.vn/'],
    lotus: ['Lotus Train', 'https://lotustrain.vn/hue-to-ninh-binh-lotus-train']
  };
  // 'until' selects the useful card, never a promised transfer or check-out time.
  const steps = [
    {id:'depart', stop:'saigon', date:'3 → 4 janv.', title:'Paris → Canton', type:'Vol', site:'china',
      text:'10 h 40 · Paris CDG T1 → 5 h 25 le 4 · Canton CAN T2', maps:['cdg','can'],
      until:'2027-01-04T05:25:00+08:00'},
    {id:'escale', stop:'saigon', date:'4 janv.', title:'Canton → Saïgon', type:'Vol', site:'china',
      text:'8 h 45 · Canton CAN T2 → 10 h 40 · Saïgon SGN T2', maps:['can','sgn'],
      until:'2027-01-04T10:40:00+07:00'},
    {id:'sejour-sud', stop:'saigon', date:'4–7 janv.', title:'Saïgon', type:'Hébergement',
      text:'3 nuits · District 1 et Chợ Lớn au programme.', maps:['saigon'], until:'2027-01-07T00:00:00+07:00'},
    {id:'delta', stop:'ben-tre', date:'7–9 janv.', title:'Saïgon → Bến Tre', type:'Route et séjour',
      text:'2 nuits dans le delta. Départ et prise en charge à préciser.', maps:['delta'], until:'2027-01-09T00:00:00+07:00'},
    {id:'interieur', stop:'hoi-an', date:'9 janv.', title:'Saïgon → Đà Nẵng', type:'Vol', site:'vietjet',
      text:'18 h 30 · SGN T1 → 19 h 50 · DAD T1. Depuis Bến Tre, prévoir la route vers l’aéroport. Vérifier les terminaux le jour du vol.',
      maps:['domestic','dad'], until:'2027-01-09T19:50:00+07:00'},
    {id:'sejour-centre', stop:'hoi-an', date:'9–12 janv.', title:'Đà Nẵng → Hội An', type:'Route et séjour',
      text:'Transfert après le vol et 3 nuits à Hội An.', maps:['hoi'], until:'2027-01-12T00:00:00+07:00'},
    {id:'patrimoine', stop:'hue', date:'12 janv.', title:'Đà Nẵng → Huế', type:'Train HĐ4', site:'rail',
      text:'15 h 20 → 18 h 15 · Depuis Hội An, rejoindre la gare de Đà Nẵng, 202 Hải Phòng.',
      maps:['danang','hue'], until:'2027-01-12T18:15:00+07:00'},
    {id:'sejour-hue', stop:'hue', date:'12–13 janv.', title:'Huế', type:'Hébergement',
      text:'1 nuit avant la visite de la cité impériale.', maps:['imperial'], until:'2027-01-13T00:00:00+07:00'},
    {id:'nuit', stop:'ninh-binh', date:'13 → 14 janv.', title:'Huế → Ninh Bình', type:'Train SE20', site:'lotus',
      text:'20 h 44 · Gare de Huế, Bùi Thị Xuân → 8 h 00 le 14 · Gare de Ninh Bình, Ngô Gia Tự.',
      maps:['hue','ninh'], until:'2027-01-14T08:00:00+07:00'},
    {id:'sejour-nord', stop:'ninh-binh', date:'14–17 janv.', title:'Ninh Bình → Tam Cốc', type:'Route et séjour',
      text:'Transfert depuis la gare et 3 nuits à Tam Cốc.', maps:['tam'], until:'2027-01-17T00:00:00+07:00'},
    {id:'baie', stop:'ha-long', date:'17–18 janv.', title:'Tam Cốc → baie d’Hạ Long', type:'Croisière',
      text:'Départ envisagé vers 7 h. Une nuit à bord. Vérifier le port et le point de rendez-vous avant le trajet.',
      maps:['port'], until:'2027-01-18T00:00:00+07:00'},
    {id:'capitale', stop:'hanoi', date:'18–21 janv.', title:'Baie → Hanoï', type:'Route et séjour',
      text:'Transfert après le débarquement et 3 nuits à Hanoï.', maps:['hanoi'], until:'2027-01-21T00:00:00+07:00'},
    {id:'retour', stop:'hanoi', date:'21 → 22 janv.', title:'Hanoï → Canton → Paris', type:'Vol', site:'china',
      text:'19 h 45 · Hanoï HAN → correspondance à Canton CAN → 6 h 40 le 22 · Paris CDG. Vérifier les terminaux et l’escale.',
      maps:['han','returnCan','returnCdg'], until:'2027-01-22T06:40:00+01:00'}
  ];

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }
  function external(label, href) {
    const a = element('a', label, 'outside');
    a.href = href;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    return a;
  }
  function map([label, query]) {
    const a = external('Maps · ' + label, 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(query));
    a.classList.add('map-link');
    return a;
  }
  const current = (now = new Date()) => steps.find(s => now.getTime() < Date.parse(s.until));
  function card(step) {
    const article = element('article', '', 'trip');
    article.id = 'trajet-' + step.id;
    const line = element('div', '', 'trip-date');
    line.append(element('strong',step.date), element('span',step.type));
    const actions = element('div', '', 'trip-links');
    for (const id of step.maps) actions.append(map(places[id]));
    if (step.site) actions.append(external(...sites[step.site]));
    article.append(line, element('h3',step.title), element('p',step.text), actions);
    return article;
  }
  return {steps, current, card, map, places, external, element};
})();
