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
// Heatmap colours: the blue ramp, near-zero -> dense. Dense ends dark on the light
// map and light on the dark map, so hot spots stand out against either basemap.
const HEAT_GRADIENT = {
  light: { 0.2: '#cce3fd', 0.4: '#84b9f3', 0.6: '#338ced', 0.8: '#1b64be', 1: '#0e3d7e' },
  dark: { 0.2: '#0f4a96', 0.4: '#1b64be', 0.6: '#338ced', 0.8: '#84b9f3', 1: '#cce3fd' },
};
// Contours: levels as fractions of the peak density, spaced roughly geometrically
// because paper density is heavy-tailed; one ramp colour per level, outer -> inner.
const CONTOUR_LEVELS = [0.03, 0.08, 0.16, 0.3, 0.5, 0.75];
const CONTOUR_COLORS = {
  light: ['#9dc8f7', '#6aabf1', '#338ced', '#2370cd', '#1757ac', '#0e3d7e'],
  dark: ['#1757ac', '#2370cd', '#338ced', '#6aabf1', '#9dc8f7', '#cce3fd'],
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
// maxZoom: 0 turns off Leaflet.heat's zoom scaling (it otherwise divides intensity
// by 2^(maxZoom - zoom)), so a paper weighs the same at every zoom level.
const heat = L.heatLayer([], { maxZoom: 0, minOpacity: 0.15 });
const contours = new (contourLayerClass())();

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
  drawHeat(insts);
  drawContours(insts);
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

function drawHeat(insts) {
  const gradient = dark ? HEAT_GRADIENT.dark : HEAT_GRADIENT.light;
  const radius = +$('smooth').value;
  const points = insts.map((i) => [i.lat, i.lon, i.n]);
  heat.setOptions({ radius, blur: Math.round(radius * 0.8), max: densestCell(points, radius), gradient });
  heat.setLatLngs(points);
  const stops = Object.entries(gradient).map(([p, c]) => `${c} ${p * 100}%`);
  $('heat-ramp').style.background = `linear-gradient(to right, transparent 0%, ${stops.join(', ')})`;
}

// Papers in the densest screen cell at the current zoom, binned the way Leaflet.heat
// bins (cells of radius/2 px). Used as the heat scale's max, so the hottest spot just
// reaches full colour at every zoom and the rest reads relative to it.
function densestCell(points, radius) {
  const cell = radius / 2;
  const sums = new Map();
  for (const [lat, lon, n] of points) {
    const p = map.latLngToContainerPoint([lat, lon]);
    const key = `${Math.floor(p.x / cell)}:${Math.floor(p.y / cell)}`;
    sums.set(key, (sums.get(key) || 0) + n);
  }
  return Math.max(1, ...sums.values());
}

// Show the layers the View control asks for: heat underneath, circles on top.
function applyView() {
  const view = $('view').value;
  const layers = { circles: cluster, heat, contours };
  for (const [name, layer] of Object.entries(layers)) {
    if (name === view) map.addLayer(layer);
    else map.removeLayer(layer);
  }
  $('smooth-wrap').hidden = view === 'circles';
  $('heat-legend').hidden = view === 'circles';
}

function drawContours(insts) {
  contours.setData(insts.map((i) => [i.lat, i.lon, i.n]), {
    sigma: +$('smooth').value / 2,
    colors: dark ? CONTOUR_COLORS.dark : CONTOUR_COLORS.light,
  });
}

// ---- contour layer ---------------------------------------------------------
// Density = sum over institutions of papers x Gaussian(distance in screen px), on a
// 4 px grid covering the view; isolines by marching squares. Levels are fractions
// of the peak density over all points at this zoom, so they don't shift on pan.

function contourLayerClass() {
  const CELL = 4;
  return L.Layer.extend({
    initialize() { this._points = []; this._opts = {}; },
    setData(points, opts) { this._points = points; this._opts = opts; this._redraw(); },
    onAdd(m) {
      this._canvas = L.DomUtil.create('canvas', 'contour-layer leaflet-zoom-hide');
      m.getPanes().overlayPane.appendChild(this._canvas);
      m.on('moveend resize', this._redraw, this);
      this._redraw();
    },
    onRemove(m) {
      this._canvas.remove();
      m.off('moveend resize', this._redraw, this);
    },
    _redraw() {
      if (!this._map) return;
      const m = this._map;
      const size = m.getSize();
      const cv = this._canvas;
      const dpr = window.devicePixelRatio || 1;
      L.DomUtil.setPosition(cv, m.containerPointToLayerPoint([0, 0]));
      cv.width = size.x * dpr;
      cv.height = size.y * dpr;
      cv.style.width = `${size.x}px`;
      cv.style.height = `${size.y}px`;
      const ctx = cv.getContext('2d');
      ctx.scale(dpr, dpr);
      const { sigma, colors } = this._opts;
      if (!this._points.length || !sigma) return;

      const k = 1 / (2 * sigma * sigma);
      const pts = this._points.map(([lat, lon, n]) => [m.latLngToContainerPoint([lat, lon]), n]);
      let peak = 0;
      for (const [p] of pts) {
        let d = 0;
        for (const [q, n] of pts) d += n * Math.exp(-((p.x - q.x) ** 2 + (p.y - q.y) ** 2) * k);
        peak = Math.max(peak, d);
      }

      const nx = Math.ceil(size.x / CELL) + 1;
      const ny = Math.ceil(size.y / CELL) + 1;
      const grid = new Float32Array(nx * ny);
      const reach = 3 * sigma;
      const rc = Math.ceil(reach / CELL);
      for (const [p, n] of pts) {
        if (p.x < -reach || p.y < -reach || p.x > size.x + reach || p.y > size.y + reach) continue;
        const ci = Math.round(p.x / CELL);
        const cj = Math.round(p.y / CELL);
        for (let j = Math.max(0, cj - rc); j <= Math.min(ny - 1, cj + rc); j++) {
          for (let i = Math.max(0, ci - rc); i <= Math.min(nx - 1, ci + rc); i++) {
            const dx = i * CELL - p.x;
            const dy = j * CELL - p.y;
            grid[j * nx + i] += n * Math.exp(-(dx * dx + dy * dy) * k);
          }
        }
      }

      ctx.lineJoin = 'round';
      CONTOUR_LEVELS.forEach((f, li) => {
        ctx.strokeStyle = colors[li];
        ctx.lineWidth = li === CONTOUR_LEVELS.length - 1 ? 2.5 : 1.5;
        ctx.beginPath();
        isoline(grid, nx, ny, f * peak, (x1, y1, x2, y2) => {
          ctx.moveTo(x1 * CELL, y1 * CELL);
          ctx.lineTo(x2 * CELL, y2 * CELL);
        });
        ctx.stroke();
      });
    },
  });
}

// Marching squares: call seg(x1, y1, x2, y2) in grid units for every piece of the
// isoline at threshold t. Corner bits: a=top-left 8, b=top-right 4, c=bottom-right 2,
// d=bottom-left 1. Saddles (5, 10) are resolved by the cell's mean value.
function isoline(g, nx, ny, t, seg) {
  for (let j = 0; j < ny - 1; j++) {
    for (let i = 0; i < nx - 1; i++) {
      const a = g[j * nx + i];
      const b = g[j * nx + i + 1];
      const c = g[(j + 1) * nx + i + 1];
      const d = g[(j + 1) * nx + i];
      const idx = (a >= t ? 8 : 0) | (b >= t ? 4 : 0) | (c >= t ? 2 : 0) | (d >= t ? 1 : 0);
      if (idx === 0 || idx === 15) continue;
      const top = () => [i + (t - a) / (b - a), j];
      const right = () => [i + 1, j + (t - b) / (c - b)];
      const bottom = () => [i + (t - d) / (c - d), j + 1];
      const left = () => [i, j + (t - a) / (d - a)];
      const s = (p, q) => seg(p[0], p[1], q[0], q[1]);
      switch (idx) {
        case 1: case 14: s(left(), bottom()); break;
        case 2: case 13: s(bottom(), right()); break;
        case 3: case 12: s(left(), right()); break;
        case 4: case 11: s(top(), right()); break;
        case 6: case 9: s(top(), bottom()); break;
        case 7: case 8: s(left(), top()); break;
        default: { // 5 or 10
          const centreHigh = (a + b + c + d) / 4 >= t;
          if ((idx === 5) === centreHigh) { s(left(), top()); s(bottom(), right()); }
          else { s(top(), right()); s(left(), bottom()); }
        }
      }
    }
  }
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
  if (!zoom || !m) return;
  if (map.hasLayer(cluster)) cluster.zoomToShowLayer(m, () => m.openTooltip());
  else map.setView(m.getLatLng(), Math.max(map.getZoom(), 7)); // heatmap only: no marker to open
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
  $('view').addEventListener('change', applyView);
  $('smooth').addEventListener('input', render);
  map.on('zoomend', () => { if (map.hasLayer(heat) || map.hasLayer(contours)) render(); });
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
