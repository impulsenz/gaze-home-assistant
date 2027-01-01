// GAZE in Home Assistant's pages: the page in the sidebar, which fills itself (an ordinary dashboard: "Take control"
// makes it yours to change), and cards for any dashboard:
//
//   gaze-group-card    a group of cameras live; a click opens one of them, and back
//   gaze-alerts-card   the newest alerts with their pictures; a click plays one
//   gaze-table-card    every camera's states or statistics, a line each
//
// Names come from GAZE and from people: they are only ever put in as text.

const el = (tag, set = {}, ...inside) => {
  const { data, ...rest } = set, e = Object.assign(document.createElement(tag), rest);
  if (data) Object.assign(e.dataset, data);
  e.append(...inside.filter((x) => x != null && x !== false));
  return e;
};
const icon = (name) => el('ha-icon', { icon: name });
const go = (path) => { history.pushState(null, '', path); window.dispatchEvent(new CustomEvent('location-changed', { detail: { replace: false } })); };
const more = (from, entityId) => from.dispatchEvent(new CustomEvent('hass-more-info', { bubbles: true, composed: true, detail: { entityId } }));

/** What there is, from the integration: asked once for all cards, and anew after a minute. */
let asked = null, at = 0;
const ask = (hass) => {
  if (!asked || Date.now() - at > 60000) {
    at = Date.now();
    asked = hass.callWS({ type: 'gaze/dashboard' }).catch((e) => { asked = null; throw e; });
  }
  return asked;
};
const ALL = '*';
/** AI boxes on live video: on or off for every card, remembered in this browser. */
const BOXES = 'gaze-ai-boxes', GLIDE = 0.3;
let boxesOn = false;
try { boxesOn = localStorage.getItem(BOXES) === 'on'; } catch { /* (A browser that keeps nothing.) */ }
const COLOURS = { person: '#4caf50', vehicle: '#2196f3', plate: '#ffc107' };
// (Number plates and known people only where GAZE looks for them: not a page of "Unknown".)
const known = (hass, e) => e.part !== 'statistics' || (hass.states[e.entity] || {}).state !== 'unknown';
const ICONS = { motion: 'mdi:motion-sensor', person: 'mdi:walk', vehicle: 'mdi:car', unknown: 'mdi:account-alert', parcel: 'mdi:package-variant-closed', private: 'mdi:cctv-off',
  dog: 'mdi:dog', cat: 'mdi:cat', alerts_today: 'mdi:bell', alerts_week: 'mdi:bell-outline', people_today: 'mdi:walk', vehicles_today: 'mdi:car', motion_today: 'mdi:motion-sensor',
  known_people_today: 'mdi:account-group', plates_today: 'mdi:car-multiple', last_person: 'mdi:account-clock', last_plate: 'mdi:car-clock' };
/** Every group of every GAZE, "All cameras" first. */
const groups = (now) => now.servers.flatMap((s) => {
  const many = now.servers.length > 1 ? `${s.name}: ` : '';
  return [{ id: `${s.id}/${ALL}`, name: `${many}All cameras`, tiles: s.tiles, cameras: s.cameras, server: s },
    ...s.groups.map((g) => ({ id: `${s.id}/${g.id}`, name: many + g.name, tiles: g.tiles, cameras: g.cameras.map((c) => s.cameras.find((x) => x.id === c)).filter(Boolean), server: s }))];
}).filter((g) => g.cameras.length);

/** Each camera's place as GAZE's own Live page has it (in twelfths of the width), those without one below. None: it was never arranged there. */
const places = (group) => {
  const has = (group.tiles || []).filter((t) => group.cameras.some((c) => c.id === t.camera));
  if (!has.length) return null;
  let y = Math.max(...has.map((t) => t.y + t.h));
  const rest = group.cameras.filter((c) => !has.some((t) => t.camera === c.id)).map((c, i) => ({ camera: c.id, x: (i % 3) * 4, y: y + Math.floor(i / 3) * 4, w: 4, h: 4 }));
  return new Map([...has, ...rest].map((t) => [t.camera, t]));
};

const STYLE = `
  :host { display: block; }
  [hidden] { display: none !important; }
  ha-card { overflow: hidden; padding: 12px; container-type: inline-size; }
  .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
  .bar:empty { display: none; }
  .bar b { flex: 1; font-size: 1.1em; font-weight: 500; color: var(--primary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button { font: inherit; cursor: pointer; }
  .chip { min-height: 36px; padding: 0 14px; border-radius: 18px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); display: inline-flex; align-items: center; gap: 6px; }
  .chip.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color); }
  .chip ha-icon { --mdc-icon-size: 20px; }
  .grid { display: grid; gap: 8px; }
  .tile { position: relative; border-radius: 8px; overflow: hidden; background: var(--secondary-background-color); aspect-ratio: 16 / 9; }
  .grid.placed { position: relative; display: block; }
  .grid.placed > .tile { position: absolute; aspect-ratio: auto; }
  .tile > .video { position: absolute; inset: 0; }
  .tile > .open { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; background: none; z-index: 2; }
  .tile > .name { position: absolute; left: 0; right: 0; bottom: 0; padding: 16px 10px 6px; z-index: 1; color: #fff; font-size: .9em; background: linear-gradient(transparent, rgba(0, 0, 0, .6)); pointer-events: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile > .off { position: absolute; inset: 0; padding: 8px; display: grid; place-content: center; text-align: center; color: var(--secondary-text-color); }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .table { overflow-x: auto; margin: -4px; }
  table { width: 100%; border-collapse: collapse; font-size: .95em; color: var(--primary-text-color); }
  th, td { padding: 4px 10px; height: 44px; box-sizing: border-box; text-align: left; white-space: nowrap; border-bottom: 1px solid var(--divider-color); }
  tbody tr:last-child > * { border-bottom: 0; }
  thead th { height: 36px; font-weight: 500; font-size: .85em; color: var(--secondary-text-color); }
  thead ha-icon { --mdc-icon-size: 18px; margin-right: 4px; vertical-align: -4px; }
  tbody th { font-weight: 500; }
  tbody tr:hover { background: var(--secondary-background-color); }
  tfoot td, tfoot th { font-weight: 600; border-top: 2px solid var(--divider-color); border-bottom: 0; }
  td button, th button { border: 0; background: none; color: inherit; padding: 4px 0; text-align: inherit; }
  .number { text-align: right; font-variant-numeric: tabular-nums; }
  .pill { padding: 3px 10px; border-radius: 12px; color: var(--secondary-text-color); }
  .pill.on { background: var(--state-active-color, #ffc107); color: #000; font-weight: 500; }
  .pill.more { margin-right: 6px; background: var(--secondary-background-color); color: var(--primary-text-color); }
  @container (max-width: 560px) { th, td { padding: 4px 6px; } thead .label { display: none; } .pill { padding: 3px 7px; } }
  .alerts { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr)); }
  .alert { padding: 0; border: 0; border-radius: 8px; overflow: hidden; text-align: left; background: var(--secondary-background-color); color: var(--primary-text-color); }
  .alert img { display: block; width: 100%; aspect-ratio: 16 / 9; object-fit: cover; }
  .alert span { display: block; padding: 0 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .alert span:first-of-type { padding-top: 8px; font-weight: 500; }
  .alert span:last-of-type { padding-bottom: 8px; color: var(--secondary-text-color); font-size: .9em; }
  .none { color: var(--secondary-text-color); margin: 0; }
  .none a { color: var(--primary-color); }
  .missing { margin-top: 12px; }
  .boxes { position: absolute; inset: 0; z-index: 1; pointer-events: none; overflow: hidden; }
  .boxes > div { position: absolute; box-sizing: border-box; border: 2px solid var(--box); border-radius: 4px; transition: left .3s linear, top .3s linear, width .3s linear, height .3s linear; }
  .boxes span { position: absolute; left: -2px; top: -2px; padding: 1px 6px; border-radius: 4px 0 4px 0; background: var(--box); color: #000; font-size: 12px; line-height: 16px; white-space: nowrap; }
  .gap { flex: 1; }
  .alerts.row { display: flex; overflow-x: auto; }
  .alerts.row > .alert { flex: 0 0 190px; }
  :host(.camera) ha-card { padding: 0; position: relative; }
  :host(.camera) .tile { border-radius: 0; }
  :host(.camera) .bar { position: absolute; z-index: 3; top: 10px; right: 10px; margin: 0; }
  :host(.camera) .bar .chip { border-color: transparent; background: rgba(0, 0, 0, .55); color: #fff; }
  :host(.camera) .bar .chip.on { background: var(--primary-color); color: var(--text-primary-color); }
  .grid.one { justify-items: center; }
  .grid.one > .tile { width: 100%; }
  dialog { border: 0; border-radius: 12px; padding: 12px; width: min(96vw, 1100px); box-sizing: border-box; background: var(--card-background-color); color: var(--primary-text-color); }
  dialog::backdrop { background: rgba(0, 0, 0, .7); }
  dialog video { display: block; width: 100%; aspect-ratio: auto 16 / 9; max-height: 80vh; background: #000; border-radius: 8px; }`;

/** What both cards share: a card with a line of buttons, drawn when there is something to draw. */
class GazeCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this.bar = el('div', { className: 'bar' }); this.body = el('div');
    this.shadowRoot.append(el('style', { textContent: STYLE }), el('ha-card', {}, this.bar, this.body));
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first && this.isConnected) this.start();
    this.follow();
  }

  connectedCallback() { if (this._hass) this.start(); }

  disconnectedCallback() { clearInterval(this.timer); this.stop(); }

  start() { clearInterval(this.timer); this.timer = setInterval(() => { if (!document.hidden) this.load(); }, this.every); this.load(); }

  async load() {
    try { await this.fetch(); } catch (e) { this.say(e.code === 'unknown_command' ? 'GAZE isn’t connected.' : `GAZE can’t be asked: ${e.message || e.code}`); }
  }

  say(text) { this.bar.replaceChildren(); this.body.replaceChildren(el('p', { className: 'none', textContent: text })); }

  follow() {}

  stop() {}

  getCardSize() { return 6; }

  getGridOptions() { return { columns: 'full', min_columns: 6 }; }
}

class GazeGroupCard extends GazeCard {
  every = 60000;

  shown = [];

  setConfig(config) { this.config = config; this.opened = null; this.key = ''; if (this._hass) this.load(); }

  static getStubConfig() { return {}; }

  static async getConfigForm() {
    const now = await asked;
    const quality = { select: { mode: 'dropdown', options: [{ value: 'sd', label: 'Standard' }, { value: 'hd', label: 'High (HD)' }] } };
    const names = { group: 'Group (empty: choose on the card)', columns: 'Cameras side by side (empty: as fits)', grid_quality: 'Video of the group', open_quality: 'Video of one camera' };
    return {
      schema: [
        { name: 'group', selector: { select: { mode: 'dropdown', options: now ? groups(now).map((g) => ({ value: g.id, label: g.name })) : [] } } },
        { name: 'columns', selector: { number: { min: 1, max: 8, mode: 'box' } } },
        { name: 'grid_quality', selector: quality }, { name: 'open_quality', selector: quality },
      ],
      computeLabel: (s) => names[s.name],
    };
  }

  async fetch() {
    this.now = await ask(this._hass);
    this.draw();
  }

  /** Draws, if something else is to be seen than before: live video isn't interrupted for nothing. */
  async draw(force = false) {
    const all = groups(this.now), want = this.config.group || this.chosen;
    const group = all.find((g) => g.id === want) || (this.config.group ? null : all[0]);
    if (!group) { this.key = ''; return this.say(this.config.group && all.length ? 'This group is no longer in GAZE.' : 'No cameras yet.'); }
    const one = group.cameras.find((c) => c.id === this.opened) || null, server = group.server;
    const quality = one ? this.quality || this.config.open_quality || server.open_quality : this.config.grid_quality || server.grid_quality;
    const cameras = one ? [one] : group.cameras;
    const key = JSON.stringify([group.id, one && one.id, quality, cameras.map((c) => [c.id, c.name, c.hd, c.sd, c.without, c.shape]), group.tiles, this.narrow, all.map((g) => [g.id, g.name]), this.config.columns, server.missing]);
    if (key === this.key && !force) return undefined;
    this.key = key;
    const helpers = await window.loadCardHelpers();
    if (key !== this.key) return undefined;  // (Something else was chosen meanwhile.)
    const title = one ? this.single(group, one, quality) : this.config.group ? [el('b', { textContent: group.name })] : [...(all.length > 1 ? all.map((g) => this.chip(g.name, g === group, () => { this.chosen = g.id; this.draw(); })) : []), el('span', { className: 'gap' })];
    this.boxer = this.chip('AI boxes', boxesOn, () => this.switchBoxes());
    this.boxer.title = 'A box around each person, vehicle or animal the AI sees';
    this.bar.replaceChildren(...title, this.boxer);
    this.server = server.id;
    const n = one ? 1 : +this.config.columns || 0, side = Math.ceil(Math.sqrt(cameras.length));
    const grid = el('div', { className: one ? 'grid one' : 'grid' }), at = one || n || this.narrow ? null : places(group);
    // (As many side by side as make a square, fewer where they would be too small to see.)
    grid.style.gridTemplateColumns = n ? `repeat(${n}, minmax(0, 1fr))` : `repeat(auto-fit, minmax(max(min(100%, 240px), calc((100% - ${(side - 1) * 8}px) / ${side})), 1fr))`;
    const high = at && Math.max(...[...at.values()].map((t) => t.y + t.h));
    if (at) { grid.classList.add('placed'); grid.style.aspectRatio = `${12 * 16} / ${high * 9}`; }
    // (The picture fills its place, as in GAZE: no black bars. One camera alone has its own shape, as high as there is room for.)
    const put = (c, ...inside) => {
      const box = el('div', { className: 'tile' }, ...inside), t = at && at.get(c.id);
      if (t) Object.assign(box.style, { left: `${(t.x / 12) * 100}%`, top: `${(t.y / high) * 100}%`, width: `calc(${(t.w / 12) * 100}% - 4px)`, height: `calc(${(t.h / high) * 100}% - 4px)` });
      if (one && c.shape) { const r = c.shape[0] / c.shape[1]; box.style.aspectRatio = r; box.style.maxWidth = `calc((100vh - ${this.around}px) * ${r})`; }
      grid.append(box);
    };
    const shape = (c) => { const t = at && at.get(c.id); return one && c.shape ? c.shape.join(':') : t ? `${t.w * 16}:${t.h * 9}` : '16:9'; };
    this.shown = cameras.map((c) => {
      if (!c[quality]) {
        const why = c.without === 'disabled' ? 'Its video is switched off in Home Assistant: see Settings → Repairs' : 'Home Assistant has made no video for this camera: restart it, or reload the GAZE integration';
        put(c, el('div', { className: 'off', textContent: why }), !one && el('div', { className: 'name', textContent: c.name }));
        return null;
      }
      const entity = c[quality], video = helpers.createCardElement({ type: 'picture-entity', entity, camera_view: 'live', show_name: false, show_state: false, aspect_ratio: shape(c), fit_mode: 'fill', tap_action: { action: 'none' }, hold_action: { action: 'none' } });
      video.hass = this._hass;
      const off = el('div', { className: 'off', hidden: true }), box = el('div', { className: 'video' }, video), lay = el('div', { className: 'boxes' });
      put(c, box, lay, off, !one && el('div', { className: 'name', textContent: c.name }),
        el('button', { className: 'open', type: 'button', ariaLabel: one ? `Back from ${c.name}` : `Open ${c.name}`, onclick: () => this.open(one ? null : c.id) }));
      return { id: c.id, entity, video, off, box, lay, drawn: new Map() };
    }).filter(Boolean);
    // (Why, and what to do: for administrators.)
    const missing = !one && !this.config.group && server.missing;
    this.body.replaceChildren(grid, ...(missing ? [el('p', { className: 'none missing' }, `${missing === 1 ? 'One camera is' : `${missing} cameras are`} missing here. `, el('a', { href: '/config/repairs', textContent: 'See why, and what to do' }))] : []));
    this.follow();
    this.lookForBoxes();
    return undefined;
  }

  // (The height of what is above and below one camera's picture.)
  around = 190;

  switchBoxes() {
    boxesOn = !boxesOn;
    try { localStorage.setItem(BOXES, boxesOn ? 'on' : 'off'); } catch { /* (For now, then.) */ }
    this.lookForBoxes();
  }

  /** Asks what the AI sees while boxes are shown, a few times a second. */
  async lookForBoxes() {
    clearTimeout(this.looking);
    this.boxer.classList.toggle('on', boxesOn); this.boxer.ariaPressed = String(boxesOn);
    const shown = this.shown.filter((s) => !s.box.hidden);
    if (!boxesOn || !this.isConnected) { for (const s of this.shown) { s.lay.replaceChildren(); s.drawn.clear(); } return; }
    let wait = GLIDE * 1000;
    if (document.hidden || !shown.length) wait = 1000;
    else {
      const round = {}; this.round = round;
      try {
        const found = await this._hass.callWS({ type: 'gaze/boxes', server: this.server, cameras: shown.map((s) => s.id) });
        if (this.round !== round) return;  // (Another one is under way.)
        if (boxesOn) for (const s of shown) this.drawBoxes(s, found[s.id] || []);
      } catch (e) {
        if (this.round !== round) return;
        for (const s of shown) this.drawBoxes(s, []);
        if (e.code === 'too_old') { this.boxer.disabled = true; this.boxer.classList.remove('on'); this.boxer.textContent = e.message; return; }
        wait = 5000;
      }
    }
    clearTimeout(this.looking);
    this.looking = setTimeout(() => this.lookForBoxes(), wait);
  }

  /** The same element for the same thing (GAZE numbers them), so that a box glides after it; each moved on to where its thing is by now. */
  drawBoxes(s, boxes) {
    const keep = new Set();
    boxes.forEach((b, i) => {
      const id = b.id ?? `i${i}`, lead = Math.min(1.5, (b.age || 0) / 1000), at = (v, speed, size) => `${Math.max(0, Math.min(1 - size, v + (speed || 0) * lead)) * 100}%`;
      keep.add(id);
      let d = s.drawn.get(id);
      if (!d) { d = el('div', {}, el('span')); s.drawn.set(id, d); s.lay.append(d); }
      d.style.setProperty('--box', COLOURS[b.label] || '#ff9800');
      Object.assign(d.style, { left: at(b.x, b.vx, b.w), top: at(b.y, b.vy, b.h), width: `${b.w * 100}%`, height: `${b.h * 100}%` });
      d.firstChild.textContent = b.text ? [b.text, b.name].filter(Boolean).join(' · ') : `${b.label} ${Math.round(b.score * 100)}%`;
    });
    for (const [id, d] of s.drawn) if (!keep.has(id)) { d.remove(); s.drawn.delete(id); }
  }

  /** On a phone GAZE's arrangement would be too small to see: the cameras one below the other. */
  start() {
    this.sizes = this.sizes || new ResizeObserver(([e]) => {
      const narrow = e.contentRect.width > 0 && e.contentRect.width < 700;
      if (narrow !== this.narrow) { this.narrow = narrow; if (this.now) this.draw(); }
    });
    this.sizes.observe(this);
    super.start();
  }

  /** A camera's own page has everything about it; without that page, it opens here. */
  open(id) {
    const c = id && this.now.page && this.now.servers.find((s) => s.id === this.server).cameras.find((x) => x.id === id);
    if (c) { go(`/gaze/${c.path}`); return; }
    this.opened = id; this.quality = null; this.draw();
  }

  single(group, one, quality) {
    const set = (q) => () => { this.quality = q; this.draw(); };
    return [
      el('button', { className: 'chip', type: 'button', ariaLabel: 'Back', onclick: () => this.open(null) }, icon('mdi:arrow-left')),
      el('b', { textContent: one.name }),
      ...(one.sd === one.hd ? [] : [this.chip('Standard', quality === 'sd', set('sd')), this.chip('HD', quality === 'hd', set('hd'))]),
      el('button', { className: 'chip', type: 'button', ariaLabel: 'Everything about this camera', title: 'Everything about this camera', onclick: () => more(this, one[quality]) }, icon('mdi:information-outline')),
    ];
  }

  chip(name, on, onclick) { return el('button', { className: `chip${on ? ' on' : ''}`, type: 'button', ariaPressed: String(on), textContent: name, onclick }); }

  follow() {
    for (const s of this.shown) {
      const state = this._hass.states[s.entity], off = !state || state.state === 'unavailable';
      s.off.hidden = !off; s.box.hidden = off;
      // (Known to Home Assistant, but not loaded: what its log says of it is the way on.)
      if (off) s.off.textContent = !state || state.attributes.restored ? 'Home Assistant hasn’t loaded this camera’s video: reload the GAZE integration, or restart' : 'Off, private or not connected';
      else s.video.hass = this._hass;
    }
  }

  stop() { if (this.sizes) this.sizes.disconnect(); clearTimeout(this.looking); this.round = null; this.shown = []; this.key = ''; this.body.replaceChildren(); }
}

/** This browser plays H.265 as it is (Edge, Safari, Chrome with a graphics card that can). */
const playsHevc = () => ['hvc1', 'hev1'].some((c) => document.createElement('video').canPlayType(`video/mp4; codecs="${c}.1.6.L120.90"`));

class GazeAlertsCard extends GazeCard {
  every = 20000;

  setConfig(config) { this.config = config; this.key = ''; if (this._hass) this.load(); }

  static getStubConfig() { return { limit: 12 }; }

  static async getConfigForm() {
    const now = await asked, names = { title: 'Title', camera: 'Camera (empty: all)', limit: 'How many' };
    return {
      schema: [
        { name: 'title', selector: { text: {} } },
        { name: 'camera', selector: { select: { mode: 'dropdown', options: now ? now.servers.flatMap((s) => s.cameras).map((c) => ({ value: c.id, label: c.name })) : [] } } },
        { name: 'limit', selector: { number: { min: 1, max: 200, mode: 'box' } } },
      ],
      computeLabel: (s) => names[s.name],
    };
  }

  /** Opened from a notification ("Play video"): that alert, once. */
  follow() {
    const wanted = new URLSearchParams(window.location.search).get('play');
    if (!wanted || wanted === this.wanted || !this.list) return;
    this.wanted = wanted;
    this.find(wanted).catch((e) => this.say(`This alert can’t be played: ${e.message || e.code}`));
  }

  async find(id) {
    const a = this.list.find((x) => x.id === id) || (await this._hass.callWS({ type: 'gaze/alerts', camera: id.split('~')[0], limit: 200 })).find((x) => x.id === id);
    // (So that it doesn't play again when the page is loaded anew.)
    history.replaceState(history.state, '', window.location.pathname); this.wanted = null;
    if (a) this.play(a, this.title(a)); else this.gone();
  }

  gone() {
    const box = el('dialog', { onclose: () => box.remove() }, el('div', { className: 'bar' }, el('b', { textContent: 'This alert is no longer in GAZE.' }), el('button', { className: 'chip', type: 'button', textContent: 'Close', onclick: () => box.close() })));
    this.shadowRoot.append(box); box.showModal();
  }

  what(a) { return [...a.faces, ...a.seen.filter((s) => s !== 'person' || !a.faces.length)].map((s) => s.charAt(0).toUpperCase() + s.slice(1)).join(', ') || 'Motion'; }

  when(a) {
    const t = new Date(a.start), today = t.toDateString() === new Date().toDateString();
    return t.toLocaleString((this._hass.locale || {}).language, { ...(today ? {} : { weekday: 'short', day: 'numeric', month: 'short' }), hour: 'numeric', minute: '2-digit' });
  }

  title(a) { return `${this.what(a)} · ${a.camera} · ${this.when(a)}`; }

  async fetch() {
    const list = await this._hass.callWS({ type: 'gaze/alerts', camera: this.config.camera || '', limit: +this.config.limit || 24 });
    ask(this._hass).catch(() => {});
    this.list = list; this.follow();
    // (Their addresses are new each time: what is shown stays, unless there is something new.)
    const key = JSON.stringify(list.map((a) => [a.camera, a.start, a.seen, a.faces, !!a.picture]));
    if (key === this.key) return;
    this.key = key;
    this.bar.replaceChildren(...(this.config.title ? [el('b', { textContent: this.config.title })] : []));
    if (!list.length) { this.body.replaceChildren(el('p', { className: 'none', textContent: 'No alerts in the last 30 days.' })); return; }
    this.body.replaceChildren(el('div', { className: this.config.row ? 'alerts row' : 'alerts' }, ...list.map((a) => el('button', { className: 'alert', type: 'button', onclick: () => this.play(a, this.title(a)) },
      a.picture && el('img', { src: a.picture, alt: '', loading: 'lazy' }), el('span', { textContent: this.what(a) }), el('span', { textContent: `${a.camera} · ${this.when(a)}` })))));
  }

  play(a, title) {
    const ways = [...(a.original && playsHevc() ? [a.original] : []), a.video];
    const video = el('video', { src: ways.shift(), poster: a.picture || '', controls: true, autoplay: true, muted: true, playsInline: true });
    const box = el('dialog', { onclose: () => { video.removeAttribute('src'); video.load(); box.remove(); }, onclick: (e) => { if (e.target === box) box.close(); } },
      el('div', { className: 'bar' }, el('b', { textContent: title }), el('button', { className: 'chip', type: 'button', ariaLabel: 'Close', onclick: () => box.close() }, icon('mdi:close'))), video);
    const wait = el('p', { className: 'none', hidden: true, textContent: 'The video is on its way. If GAZE has to convert it first, this can take a while.' });
    box.append(wait);
    // (Not played as the camera sent it after all, or nothing comes of it: converted, then.)
    const other = () => { video.src = ways.shift(); video.play().catch(() => {}); };
    const slow = setTimeout(() => { wait.hidden = false; }, 4000), stuck = setTimeout(() => { if (ways.length && box.isConnected) other(); }, 15000);
    const begun = () => { clearTimeout(slow); clearTimeout(stuck); wait.hidden = true; };
    video.onplaying = begun;
    video.onerror = () => {
      if (!video.getAttribute('src')) return;
      if (ways.length) { other(); return; }
      begun(); video.replaceWith(el('p', { className: 'none', textContent: 'This video can’t be played here. It may have been deleted in GAZE.' }));
    };
    this.shadowRoot.append(box); box.showModal();
  }

  stop() { this.key = ''; }
}

/** Every camera's states, or its statistics, a line each: what is on stands out. */
class GazeTableCard extends GazeCard {
  every = 60000;

  cells = [];

  setConfig(config) { this.config = config; this.key = ''; if (this._hass) this.load(); }

  static getStubConfig() { return { show: 'states' }; }

  static getConfigForm() {
    return { schema: [{ name: 'show', selector: { select: { mode: 'dropdown', options: [{ value: 'states', label: 'States' }, { value: 'statistics', label: 'Statistics' }] } } }], computeLabel: () => 'What to show' };
  }

  async fetch() {
    const now = await ask(this._hass), counts = this.config.show === 'statistics';
    const cameras = now.servers.flatMap((s) => s.cameras), yes = (e) => e.entity.startsWith('binary_sensor.') || e.key === 'private';
    const rows = cameras.map((c) => [c, c.entities.filter((e) => (counts ? e.part === 'statistics' && known(this._hass, e) : e.part === 'state' || e.key === 'private'))]).filter(([, e]) => e.length);
    const key = JSON.stringify([rows.map(([c, e]) => [c.path, c.name, e]), now.page]);
    if (key === this.key) return;
    this.key = key;
    if (!rows.length) { this.say(counts ? 'Nothing counted yet.' : 'No cameras yet.'); return; }
    // (A column for what more than one camera can have; what is one camera's own, such as a learned state, at the end of its line.)
    const columns = new Map();
    for (const [, all] of rows) for (const e of all) if (counts || yes(e)) columns.set(e.key, e);
    // (Private last of them, as in GAZE: it is a setting, not something seen.)
    const order = [...columns.values()].sort((a, b) => (a.key === 'private') - (b.key === 'private')), others = (all) => all.filter((e) => !columns.has(e.key)), also = rows.some(([, all]) => others(all).length);
    this.cells = [];
    const cell = (e) => {
      const show = el('span', { className: counts ? '' : 'pill' }), b = el('button', { type: 'button', ariaLabel: e.name, onclick: () => (does(e) ? this._hass.callService('homeassistant', 'toggle', { entity_id: e.entity }) : more(this, e.entity)) }, show);
      this.cells.push({ e, show, counts }); return b;
    };
    const head = (e) => el('th', { scope: 'col', title: e.name, className: counts ? 'number' : '' }, icon(ICONS[e.key] || 'mdi:eye'), el('span', { className: 'label', textContent: e.name }));
    const table = el('table', {}, el('thead', {}, el('tr', {}, el('th', { scope: 'col', textContent: 'Camera' }), ...order.map(head), also && el('th', { scope: 'col', textContent: 'Also' }))),
      el('tbody', {}, ...rows.map(([c, all]) => el('tr', {}, el('th', { scope: 'row' }, el('button', { type: 'button', textContent: c.name, onclick: () => (now.page ? go(`/gaze/${c.path}`) : more(this, c.hd)) })),
        ...order.map((o) => { const e = all.find((x) => x.key === o.key); return el('td', { className: counts ? 'number' : '' }, e ? cell(e) : ''); }),
        also && el('td', {}, ...others(all).map((e) => { const b = cell(e), last = this.cells[this.cells.length - 1]; last.named = true; return b; }))))));
    this.totals = null;
    if (counts && rows.length > 1) {
      this.totals = order.map((o) => ({ key: o.key, show: el('td', { className: 'number' }) }));
      table.append(el('tfoot', {}, el('tr', {}, el('th', { scope: 'row', textContent: 'All' }), ...this.totals.map((t) => t.show), also && el('td'))));
    }
    this.body.replaceChildren(el('div', { className: 'table' }, table));
    this.follow();
  }

  follow() {
    for (const c of this.cells) {
      const s = this._hass.states[c.e.entity];
      if (s === c.last && s) continue;
      c.last = s;
      const gone = !s || ['unavailable', 'unknown'].includes(s.state), text = gone ? '–' : this._hass.formatEntityState ? this._hass.formatEntityState(s) : s.state;
      c.show.textContent = c.named ? `${c.e.name}: ${text}` : text;
      if (!c.counts) c.show.className = c.named ? 'pill more' : `pill${!gone && s.state === 'on' ? ' on' : ''}`;
    }
    for (const t of this.totals || []) {
      const n = this.cells.filter((c) => c.e.key === t.key).map((c) => parseFloat((this._hass.states[c.e.entity] || {}).state)).filter((x) => !Number.isNaN(x));
      t.show.textContent = n.length ? n.reduce((a, b) => a + b, 0) : '';
    }
  }

  stop() { this.key = ''; this.cells = []; }
}

// ---------- the page ----------

const heading = (text, i, path) => ({ type: 'heading', heading: text, icon: i, ...(path ? { tap_action: { action: 'navigate', navigation_path: path } } : {}) });
// (What can be switched or pressed is, by a click on it: no window in between. What only tells something opens its history.)
const does = (e) => {
  const kind = e.entity.split('.')[0], act = { switch: 'homeassistant.toggle', siren: 'homeassistant.toggle', button: 'button.press' }[kind];
  return act ? { action: 'perform-action', perform_action: act, target: { entity_id: e.entity } } : null;
};
const tile = (e, extra = {}) => ({ type: 'tile', entity: e.entity, name: e.name, ...(does(e) ? { tap_action: does(e), icon_tap_action: does(e), hold_action: { action: 'more-info' } } : {}), ...extra });
const choice = (e) => tile(e, { features: [{ type: 'select-options' }], features_position: 'inline', ...wide });
const list = (entities, title) => ({ type: 'entities', ...(title ? { title } : {}), entities: entities.map((e) => ({ entity: e.entity, name: e.name })) });
const section = (cards, span) => ({ type: 'grid', cards, ...(span ? { column_span: span } : {}) });
const wide = { grid_options: { columns: 'full' } };
const half = { grid_options: { columns: 6 } };
const press = (e) => ({ type: 'button', entity: e.entity, name: e.name, show_state: false, show_name: false, icon_height: '24px', grid_options: { columns: 4, rows: 1 }, tap_action: does(e) });
// The buttons as they lie on a remote control.
const PAD = ['zoom_out', 'up', 'zoom_in', 'left', 'home', 'right', null, 'down', null];

/** How many columns Home Assistant makes across this window (each 320 px at least, 500 at most), so that one of them is left beside the picture. */
const across = () => Math.max(1, Math.floor((window.innerWidth - (window.innerWidth > 870 ? 256 : 0)) / 352));

/** All of one camera, on a page of its own: its picture, and beside it what there is to see and to do. */
function cameraView(c, show) {
  const of = (...parts) => c.entities.filter((e) => parts.includes(e.part));
  const buttons = of('move').filter((e) => e.entity.startsWith('button.')), rest = of('move').filter((e) => !e.entity.startsWith('button.'));
  const pad = PAD.map((k) => k && buttons.find((e) => e.key === `ptz_${k}`)), others = buttons.filter((e) => !pad.includes(e));
  const wordy = (e) => /^(text|select)\./.test(e.entity), text = of('control').filter(wordy), controls = of('control').filter((e) => !wordy(e));
  const side = [], columns = across();
  if (buttons.length) side.push(heading('Move', 'mdi:pan'), ...pad.map((e) => (e ? press(e) : { type: 'custom:gaze-gap', grid_options: { columns: 4, rows: 1 } })), ...others.map(press), ...rest.map((e) => (e.entity.startsWith('select.') ? choice(e) : tile(e, half))));
  if (controls.length || text.length || of('button').length) side.push(heading('Controls', 'mdi:tune'), ...[...controls, ...of('button')].map((e) => tile(e, half)), ...(text.length ? [{ ...list(text), ...wide }] : []));
  if (of('state').length) side.push(heading('Now', 'mdi:eye'), ...of('state').map((e) => tile(e, half)));
  if (show.includes('statistics') && of('statistics').length) side.push(heading('Statistics', 'mdi:chart-bar'), ...[...of('statistics'), ...of('count'), ...of('about')].map((e) => tile(e, half)));
  const past = of('state').slice(0, 6);
  if (past.length) side.push(heading('Last 24 hours', 'mdi:history'), { type: 'history-graph', hours_to_show: 24, entities: past.map((e) => ({ entity: e.entity, name: e.name })), ...wide });
  // (The picture as large as it goes, the newest alerts right below it, all else in one column beside it.)
  const sections = [section([{ type: 'custom:gaze-camera-card', camera: c.path, ...wide }, ...(show.includes('alerts') ? [{ type: 'custom:gaze-alerts-card', camera: c.id, limit: 24, row: true, ...wide }] : [])], side.length && columns > 2 ? columns - 1 : columns)];
  if (side.length) sections.push(section(side));
  return { title: c.name, path: c.path, type: 'sections', subview: true, max_columns: columns, sections };
}

/** GAZE's computer: how busy it is as bars, its drives, and what Home Assistant can tell it. */
function systemSection(s, hass) {
  const used = new Set(), take = (...keys) => keys.map((k) => s.entities.find((e) => e.key === k)).filter((e) => e && !used.has(e.entity) && used.add(e.entity));
  // (Home Assistant before 2026 has no bars in tiles.)
  const bars = parseInt((hass.config || {}).version, 10) >= 2026;
  const measure = (e) => tile(e, { ...wide, ...(bars && (hass.states[e.entity] || { attributes: {} }).attributes.unit_of_measurement === '%' ? { features: [{ type: 'bar-gauge', min: 0, max: 100 }], features_position: 'inline' } : {}) });
  const mode = take('mode'), busy = take('system_cpu', 'system_gaze_cpu', 'system_memory', 'system_gpu');
  const events = s.entities.filter((e) => e.key.startsWith('event_')), others = s.entities.filter((e) => !used.has(e.entity) && !events.includes(e));
  const part = (e) => /(free|used|drive|disk|storage)/.test(e.key), drives = others.filter(part), more2 = others.filter((e) => !part(e));
  const out = [section([heading(s.name, 'mdi:server'), ...mode.map(choice), ...more2.map((e) => tile(e, half)), ...(s.update ? [{ type: 'tile', entity: s.update, name: 'GAZE’s version', ...wide }] : [])])];
  if (busy.length) out.push(section([heading('How busy it is', 'mdi:speedometer'), ...busy.map(measure)]));
  if (drives.length) out.push(section([heading('Drives', 'mdi:harddisk'), ...drives.map(measure)]));
  if (events.length) out.push(section([heading('Tell GAZE that this happened', 'mdi:bell-plus'), ...events.map((e) => tile(e, half))]));
  return out;
}

class GazeStrategy extends HTMLElement {
  static async generate(config, hass) {
    let now;
    try { asked = null; now = await ask(hass); } catch { now = { servers: [] }; }
    const cameras = now.servers.flatMap((s) => s.cameras).map((c) => ({ ...c, entities: c.entities.filter((e) => known(hass, e)) })), show = [...new Set(now.servers.flatMap((s) => s.show))];
    if (!cameras.length) return { views: [{ title: 'GAZE', cards: [{ type: 'markdown', content: 'GAZE isn’t connected at the moment, or has no cameras yet. Load this page again in a moment.\n\n[The integration](/config/integrations/integration/gaze)' }] }] };
    const modes = now.servers.flatMap((s) => s.entities.filter((e) => e.key === 'mode'));
    // (Only what is going on: motion, and people, by camera.)
    const busy = cameras.flatMap((c) => c.entities.filter((e) => ['motion', 'person'].includes(e.key)).map((e) => ({ type: 'entity', entity: e.entity, name: `${c.name}: ${e.name.toLowerCase()}`, show_name: true, show_state: false, color: 'red', visibility: [{ condition: 'state', entity: e.entity, state: 'on' }], tap_action: { action: 'navigate', navigation_path: `/gaze/${c.path}` } })));
    const views = [{ title: 'Cameras', path: 'cameras', type: 'sections', max_columns: 4, badges: [...modes.map((e) => ({ type: 'entity', entity: e.entity, name: e.name, show_name: true })), ...busy],
      sections: [section([{ type: 'custom:gaze-group-card', ...wide }], 4)] }];
    const has = (...parts) => cameras.some((c) => c.entities.some((e) => parts.includes(e.part))), table = (what) => [section([{ type: 'custom:gaze-table-card', show: what, ...wide }], 4)];
    if (show.includes('states') && has('state', 'control')) views.push({ title: 'States', path: 'states', type: 'sections', max_columns: 4, sections: table('states') });
    if (show.includes('alerts')) views.push({ title: 'Alerts', path: 'alerts', type: 'sections', max_columns: 4, sections: [section([{ type: 'custom:gaze-alerts-card', limit: 48, ...wide }], 4)] });
    if (show.includes('statistics') && has('statistics')) views.push({ title: 'Statistics', path: 'statistics', type: 'sections', max_columns: 4, sections: table('statistics') });
    if (show.includes('system') && now.servers.some((s) => s.entities.length)) views.push({ title: 'System', path: 'system', type: 'sections', max_columns: 4, sections: now.servers.filter((s) => s.entities.length).flatMap((s) => systemSection(s, hass)) });
    return { title: 'GAZE', views: [...views, ...cameras.map((c) => cameraView(c, show))] };
  }
}

/** One camera, on its page: the group card with nothing else in it. */
class GazeCameraCard extends GazeGroupCard {
  // (Home Assistant's own bar, and the page's edges: the whole picture is seen without scrolling.)
  around = 100;

  setConfig(config) { this.path = config.camera; this.classList.add('camera'); super.setConfig({}); }

  async draw(force) {
    const s = this.now.servers.find((x) => x.cameras.some((c) => c.path === this.path)), c = s && s.cameras.find((x) => x.path === this.path);
    if (!c) { this.say('This camera is no longer in GAZE.'); return; }
    this.chosen = `${s.id}/${ALL}`; this.opened = c.id;
    await super.draw(force);
  }

  open() { if (this.shown.length) more(this, this.shown[0].entity); }

  // (Its name is in the page's own bar.)
  single(group, one, quality) { return super.single(group, one, quality).slice(2, -1); }
}

/** Nothing: a free place between buttons. */
class GazeGap extends HTMLElement {
  setConfig() {}

  getCardSize() { return 1; }
}

const define = (name, what) => { if (!customElements.get(name)) customElements.define(name, what); };
// (Home Assistant puts its own registry of elements in place while it starts, and what was registered before that is
// lost to it: so once its own first element is there.)
customElements.whenDefined('home-assistant').then(() => {
  define('gaze-group-card', GazeGroupCard);
  define('gaze-camera-card', GazeCameraCard);
  define('gaze-alerts-card', GazeAlertsCard);
  define('gaze-table-card', GazeTableCard);
  define('gaze-gap', GazeGap);
  define('ll-strategy-dashboard-gaze', GazeStrategy);
});
window.customCards = window.customCards || [];
window.customCards.push(
  { type: 'gaze-group-card', name: 'GAZE group', description: 'A group of cameras live. A click opens one of them.', preview: false },
  { type: 'gaze-alerts-card', name: 'GAZE alerts', description: 'The newest alerts, with picture and video.', preview: false },
  { type: 'gaze-table-card', name: 'GAZE table', description: 'Every camera’s states or statistics, a line each.', preview: false },
);
