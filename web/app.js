'use strict';
// Static map of data.json. All data text goes in through textContent, never innerHTML.

// CARTO basemap key, set in web/config.js (git-ignored; see web/config.example.js).
const CARTO_KEY = window.CARTO_KEY || '';
const TOP_N = 10;
const PLAY_MS = 900;
const TILES = {
  light: 'https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png',
  dark: 'https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
};
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> ' +
  'contributors &copy; <a href="https://carto.com/attributions">CARTO</a>';

const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
};
const fmt = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(1));

let records = [];
let selected = null; // ror_id shown in the side panel
let playTimer = null;
let dark = window.matchMedia('(prefers-color-scheme: dark)').matches;

const map = L.map('map', { worldCopyJump: true, maxZoom: 19 }).setView([25, 10], 2);
let tiles = null;
setTheme(); // tiles before the cluster layer, which needs the map's zoom range
const cluster = L.markerClusterGroup({
  maxClusterRadius: 45,
  showCoverageOnHover: false,
  iconCreateFunction: clusterIcon,
});
map.addLayer(cluster);
const markers = new Map(); // ror_id -> circle marker

function markColor() {
  return getComputedStyle(document.body).getPropertyValue('--mark').trim();
}

function setTheme() {
  document.body.classList.toggle('dark', dark);
  $('theme').textContent = dark ? 'Light map' : 'Dark map';
  if (tiles) map.removeLayer(tiles);
  const url = (dark ? TILES.dark : TILES.light) + (CARTO_KEY ? `?key=${encodeURIComponent(CARTO_KEY)}` : '');
  tiles = L.tileLayer(url, {
    attribution: ATTRIBUTION, subdomains: 'abcd', maxZoom: 19,
  }).addTo(map);
}

function radius(n) {
  return 4 + 3 * Math.sqrt(n); // area grows linearly with paper count
}

function clusterIcon(c) {
  const n = c.getAllChildMarkers().reduce((s, m) => s + m.options.papers, 0);
  const size = Math.max(26, Math.round(2 * radius(n)));
  const label = el('span', fmt(n));
  return L.divIcon({ html: label, className: 'cluster', iconSize: L.point(size, size) });
}

// ---- filtering -------------------------------------------------------------

function filters() {
  let y0 = +$('year-from').value;
  let y1 = +$('year-to').value;
  if (y0 > y1) [y0, y1] = [y1, y0];
  return {
    topic: $('topic').value,
    y0, y1,
    minN: Math.max(0, +$('min-n').value || 0),
    search: $('search').value.trim().toLowerCase(),
  };
}

// Institutions passing the filters: [{ror_id, name, country, lat, lon, n, papers:[{bibcode, year}]}]
function institutions(f) {
  const byId = new Map();
  for (const r of records) {
    if (r.topic !== f.topic || r.year < f.y0 || r.year > f.y1) continue;
    let inst = byId.get(r.ror_id);
    if (!inst) {
      inst = { ror_id: r.ror_id, name: r.name, country: r.country || 'Unknown',
               lat: r.lat, lon: r.lon, n: 0, papers: [] };
      byId.set(r.ror_id, inst);
    }
    inst.n += r.n;
    for (const b of r.bibcodes) inst.papers.push({ bibcode: b, year: r.year });
  }
  return [...byId.values()]
    .filter((i) => i.n >= f.minN && (!f.search || i.name.toLowerCase().includes(f.search)))
    .sort((a, b) => b.n - a.n || a.name.localeCompare(b.name));
}

// ---- rendering -------------------------------------------------------------

function render() {
  const f = filters();
  $('year-label').textContent = f.y0 === f.y1 ? String(f.y0) : `${f.y0}–${f.y1}`;
  const insts = institutions(f);
  drawMarkers(insts);
  drawTop(insts);
  drawCountries(insts);
  drawPanel(insts.find((i) => i.ror_id === selected));
  const total = insts.reduce((s, i) => s + i.n, 0);
  $('status').textContent = `${insts.length} institutions, ${fmt(total)} papers` +
    (CARTO_KEY ? '' : '. Basemap needs a CARTO key: set it in web/config.js.');
}

function drawMarkers(insts) {
  cluster.clearLayers();
  markers.clear();
  const color = markColor();
  for (const i of insts) {
    const m = L.circleMarker([i.lat, i.lon], {
      radius: radius(i.n), color: getComputedStyle(document.body).getPropertyValue('--surface').trim(),
      weight: 2, fillColor: color, fillOpacity: 0.7, papers: i.n,
    });
    m.bindTooltip(el('span', `${i.name}: ${fmt(i.n)}`));
    m.on('click', () => select(i.ror_id));
    markers.set(i.ror_id, m);
  }
  cluster.addLayers([...markers.values()]);
}

function drawTop(insts) {
  const body = $('top').tBodies[0];
  body.replaceChildren();
  insts.slice(0, TOP_N).forEach((i, k) => {
    const tr = document.createElement('tr');
    const nameCell = document.createElement('td');
    const btn = el('button', i.name, 'link');
    btn.type = 'button';
    btn.addEventListener('click', () => select(i.ror_id, true));
    nameCell.append(btn);
    tr.append(el('td', String(k + 1)), nameCell, el('td', i.country), el('td', fmt(i.n), 'num'));
    body.append(tr);
  });
  if (!insts.length) {
    const tr = document.createElement('tr');
    const td = el('td', 'No institutions match the filters.', 'muted');
    td.colSpan = 4;
    tr.append(td);
    body.append(tr);
  }
}

function drawCountries(insts) {
  const totals = new Map();
  for (const i of insts) totals.set(i.country, (totals.get(i.country) || 0) + i.n);
  const rows = [...totals].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const max = rows.length ? rows[0][1] : 1;
  const list = $('countries');
  list.replaceChildren();
  for (const [country, n] of rows) {
    const li = document.createElement('li');
    const bar = el('span', null, 'bar');
    bar.style.width = `${(100 * n) / max}%`;
    const track = el('span', null, 'track');
    track.append(bar);
    li.append(el('span', country, 'label'), track, el('span', fmt(n), 'num'));
    li.title = `${country}: ${fmt(n)} papers`;
    list.append(li);
  }
}

function drawPanel(inst) {
  const panel = $('panel');
  if (!selected) { panel.hidden = true; return; }
  panel.hidden = false;
  const list = $('panel-papers');
  list.replaceChildren();
  if (!inst) {
    $('panel-meta').textContent = 'No papers under the current filters.';
    return;
  }
  $('panel-name').textContent = inst.name;
  $('panel-meta').textContent = `${inst.country} · ${fmt(inst.n)} paper${inst.n === 1 ? '' : 's'}`;
  const papers = [...inst.papers].sort((a, b) => b.year - a.year || a.bibcode.localeCompare(b.bibcode));
  for (const p of papers) {
    const li = document.createElement('li');
    const a = el('a', p.bibcode);
    a.href = `https://scixplorer.org/abs/${encodeURIComponent(p.bibcode)}`;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    li.append(el('span', String(p.year), 'muted'), a);
    list.append(li);
  }
}

function select(rorId, zoom) {
  selected = rorId;
  render();
  const m = markers.get(rorId);
  if (zoom && m) cluster.zoomToShowLayer(m, () => m.openTooltip());
}

// ---- playback --------------------------------------------------------------

function stopPlay(restore) {
  clearInterval(playTimer.id);
  if (restore) {
    $('year-from').value = playTimer.saved[0];
    $('year-to').value = playTimer.saved[1];
  }
  playTimer = null;
  $('play').textContent = 'Play years';
  render();
}

function togglePlay() {
  if (playTimer) { stopPlay(false); return; }
  const from = $('year-from');
  const to = $('year-to');
  const saved = [from.value, to.value];
  let year = +from.min;
  const step = () => {
    if (year > +from.max) { stopPlay(true); return; }
    from.value = year;
    to.value = year;
    render();
    year += 1;
  };
  playTimer = { id: setInterval(step, PLAY_MS), saved };
  $('play').textContent = 'Stop';
  step();
}

// ---- setup -----------------------------------------------------------------

function init(data) {
  records = data;
  const topics = [...new Set(data.map((r) => r.topic))].sort();
  const years = data.map((r) => r.year);
  if (!topics.length) {
    $('status').textContent = 'data.json is empty: run fetch.py and export.py first.';
    return;
  }
  for (const t of topics) $('topic').append(new Option(t, t));
  const lo = Math.min(...years);
  const hi = Math.max(...years);
  for (const [id, v] of [['year-from', lo], ['year-to', hi]]) {
    Object.assign($(id), { min: lo, max: hi, step: 1, value: v });
  }
  for (const id of ['topic', 'year-from', 'year-to', 'min-n', 'search']) {
    $(id).addEventListener('input', () => { if (playTimer && id.startsWith('year')) stopPlay(false); render(); });
  }
  $('play').addEventListener('click', togglePlay);
  $('panel-close').addEventListener('click', () => { selected = null; render(); });
  render();
}

$('theme').addEventListener('click', () => { dark = !dark; setTheme(); render(); });

fetch('data.json')
  .then((r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  })
  .then(init)
  .catch((e) => {
    $('status').textContent = `Could not load data.json (${e.message}). ` +
      'Run export.py, then serve with: python -m http.server -d web';
  });
