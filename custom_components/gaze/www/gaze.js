// GAZE in Home Assistant's pages: the page in the sidebar, which fills itself (an ordinary dashboard: "Take control"
// makes it yours to change), and two cards for any dashboard:
//
//   gaze-group-card    a group of cameras live; a click opens one of them, and back
//   gaze-alerts-card   the newest alerts with their pictures; a click plays one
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
/** Every group of every GAZE, "All cameras" first. */
const groups = (now) => now.servers.flatMap((s) => {
  const many = now.servers.length > 1 ? `${s.name}: ` : '';
  return [{ id: `${s.id}/${ALL}`, name: `${many}All cameras`, cameras: s.cameras, server: s },
    ...s.groups.map((g) => ({ id: `${s.id}/${g.id}`, name: many + g.name, cameras: g.cameras.map((c) => s.cameras.find((x) => x.id === c)).filter(Boolean), server: s }))];
}).filter((g) => g.cameras.length);

const STYLE = `
  :host { display: block; }
  ha-card { overflow: hidden; padding: 12px; }
  .bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 12px; }
  .bar:empty { display: none; }
  .bar b { flex: 1; font-size: 1.1em; font-weight: 500; color: var(--primary-text-color); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button { font: inherit; cursor: pointer; }
  .chip { min-height: 36px; padding: 0 14px; border-radius: 18px; border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); display: inline-flex; align-items: center; gap: 6px; }
  .chip.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color); }
  .chip ha-icon { --mdc-icon-size: 20px; }
  .grid { display: grid; gap: 8px; }
  .tile { position: relative; border-radius: 8px; overflow: hidden; background: var(--secondary-background-color); aspect-ratio: 16 / 9; }
  .tile > .video { position: absolute; inset: 0; }
  .tile > .open { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; background: none; z-index: 2; }
  .tile > .name { position: absolute; left: 0; right: 0; bottom: 0; padding: 16px 10px 6px; z-index: 1; color: #fff; font-size: .9em; background: linear-gradient(transparent, rgba(0, 0, 0, .6)); pointer-events: none; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tile > .off { position: absolute; inset: 0; padding: 8px; display: grid; place-content: center; text-align: center; color: var(--secondary-text-color); }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; }
  .alerts { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr)); }
  .alert { padding: 0; border: 0; border-radius: 8px; overflow: hidden; text-align: left; background: var(--secondary-background-color); color: var(--primary-text-color); }
  .alert img { display: block; width: 100%; aspect-ratio: 16 / 9; object-fit: cover; }
  .alert span { display: block; padding: 0 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .alert span:first-of-type { padding-top: 8px; font-weight: 500; }
  .alert span:last-of-type { padding-bottom: 8px; color: var(--secondary-text-color); font-size: .9em; }
  .none { color: var(--secondary-text-color); margin: 0; }
  .none a { color: var(--primary-color); }
  .missing { margin-top: 12px; }
  dialog { border: 0; border-radius: 12px; padding: 12px; width: min(96vw, 1100px); box-sizing: border-box; background: var(--card-background-color); color: var(--primary-text-color); }
  dialog::backdrop { background: rgba(0, 0, 0, .7); }
  dialog video { display: block; width: 100%; max-height: 80vh; background: #000; border-radius: 8px; }`;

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
    const key = JSON.stringify([group.id, one && one.id, quality, cameras.map((c) => [c.id, c.name, c.hd, c.sd, c.without]), all.map((g) => [g.id, g.name]), this.config.columns, server.missing]);
    if (key === this.key && !force) return undefined;
    this.key = key;
    const helpers = await window.loadCardHelpers();
    if (key !== this.key) return undefined;  // (Something else was chosen meanwhile.)
    this.bar.replaceChildren(...(one ? this.single(group, one, quality) : this.config.group ? [el('b', { textContent: group.name })] : all.length > 1 ? all.map((g) => this.chip(g.name, g === group, () => { this.chosen = g.id; this.draw(); })) : []));
    const n = one ? 1 : +this.config.columns || 0, side = Math.ceil(Math.sqrt(cameras.length));
    const grid = el('div', { className: 'grid' });
    // (As many side by side as make a square, fewer where they would be too small to see.)
    grid.style.gridTemplateColumns = n ? `repeat(${n}, minmax(0, 1fr))` : `repeat(auto-fit, minmax(max(min(100%, 240px), calc((100% - ${(side - 1) * 8}px) / ${side})), 1fr))`;
    this.shown = cameras.map((c) => {
      if (!c[quality]) {
        const why = c.without === 'disabled' ? 'Its video is switched off in Home Assistant: see Settings → Repairs' : 'Home Assistant has made no video for this camera: restart it, or reload the GAZE integration';
        grid.append(el('div', { className: 'tile' }, el('div', { className: 'off', textContent: why }), !one && el('div', { className: 'name', textContent: c.name })));
        return null;
      }
      const entity = c[quality], video = helpers.createCardElement({ type: 'picture-entity', entity, camera_view: 'live', show_name: false, show_state: false, aspect_ratio: '16:9', fit_mode: 'contain', tap_action: { action: 'none' }, hold_action: { action: 'none' } });
      video.hass = this._hass;
      const off = el('div', { className: 'off', hidden: true }), box = el('div', { className: 'video' }, video);
      grid.append(el('div', { className: 'tile' }, box, off, !one && el('div', { className: 'name', textContent: c.name }),
        el('button', { className: 'open', type: 'button', ariaLabel: one ? `Back from ${c.name}` : `Open ${c.name}`, onclick: () => this.open(one ? null : c.id) })));
      return { entity, video, off, box };
    }).filter(Boolean);
    // (Why, and what to do: for administrators.)
    const missing = !one && !this.config.group && server.missing;
    this.body.replaceChildren(grid, ...(missing ? [el('p', { className: 'none missing' }, `${missing === 1 ? 'One camera is' : `${missing} cameras are`} missing here. `, el('a', { href: '/config/repairs', textContent: 'See why, and what to do' }))] : []));
    this.follow();
    return undefined;
  }

  open(id) { this.opened = id; this.quality = null; this.draw(); }

  single(group, one, quality) {
    const set = (q) => () => { this.quality = q; this.draw(); };
    return [
      el('button', { className: 'chip', type: 'button', ariaLabel: 'Back', onclick: () => this.open(null) }, icon('mdi:arrow-left')),
      el('b', { textContent: one.name }),
      ...(one.sd === one.hd ? [] : [this.chip('Standard', quality === 'sd', set('sd')), this.chip('HD', quality === 'hd', set('hd'))]),
      el('button', { className: 'chip', type: 'button', ariaLabel: 'Everything about this camera', title: 'Everything about this camera', onclick: () => (this.now.page ? go(`/gaze/${one.path}`) : more(this, one[quality])) }, icon('mdi:information-outline')),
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

  stop() { this.shown = []; this.key = ''; this.body.replaceChildren(); }
}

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

  async fetch() {
    const list = await this._hass.callWS({ type: 'gaze/alerts', camera: this.config.camera || '', limit: +this.config.limit || 24 });
    ask(this._hass).catch(() => {});
    // (Their addresses are new each time: what is shown stays, unless there is something new.)
    const key = JSON.stringify(list.map((a) => [a.camera, a.start, a.seen, a.faces, !!a.picture]));
    if (key === this.key) return;
    this.key = key;
    this.bar.replaceChildren(...(this.config.title ? [el('b', { textContent: this.config.title })] : []));
    if (!list.length) { this.body.replaceChildren(el('p', { className: 'none', textContent: 'No alerts in the last 30 days.' })); return; }
    const lang = (this._hass.locale || {}).language, day = new Date().toDateString();
    this.body.replaceChildren(el('div', { className: 'alerts' }, ...list.map((a) => {
      const t = new Date(a.start), when = t.toLocaleString(lang, { ...(t.toDateString() === day ? {} : { weekday: 'short', day: 'numeric', month: 'short' }), hour: 'numeric', minute: '2-digit' });
      const what = [...a.faces, ...a.seen.filter((s) => s !== 'person' || !a.faces.length)].map((s) => s.charAt(0).toUpperCase() + s.slice(1)).join(', ') || 'Motion';
      return el('button', { className: 'alert', type: 'button', onclick: () => this.play(a, `${what} · ${a.camera} · ${when}`) },
        a.picture && el('img', { src: a.picture, alt: '', loading: 'lazy' }), el('span', { textContent: what }), el('span', { textContent: `${a.camera} · ${when}` }));
    })));
  }

  play(a, title) {
    const video = el('video', { src: a.video, controls: true, autoplay: true, muted: true, playsInline: true });
    const box = el('dialog', { onclose: () => { video.removeAttribute('src'); video.load(); box.remove(); }, onclick: (e) => { if (e.target === box) box.close(); } },
      el('div', { className: 'bar' }, el('b', { textContent: title }), el('button', { className: 'chip', type: 'button', ariaLabel: 'Close', onclick: () => box.close() }, icon('mdi:close'))), video);
    video.onerror = () => { if (video.getAttribute('src')) video.replaceWith(el('p', { className: 'none', textContent: 'This video can’t be played here. It may have been deleted in GAZE.' })); };
    this.shadowRoot.append(box); box.showModal();
  }

  stop() { this.key = ''; }
}

// ---------- the page ----------

const heading = (text, i, path) => ({ type: 'heading', heading: text, icon: i, ...(path ? { tap_action: { action: 'navigate', navigation_path: path } } : {}) });
const tile = (e, extra = {}) => ({ type: 'tile', entity: e.entity, name: e.name, ...extra });
const list = (entities, title) => ({ type: 'entities', ...(title ? { title } : {}), entities: entities.map((e) => ({ entity: e.entity, name: e.name })) });
const section = (cards, span) => ({ type: 'grid', cards, ...(span ? { column_span: span } : {}) });
const wide = { grid_options: { columns: 'full' } };
const press = (e) => ({ type: 'button', entity: e.entity, name: e.name, show_state: false, icon_height: '28px', grid_options: { columns: 4, rows: 2 }, tap_action: { action: 'perform-action', perform_action: 'button.press', target: { entity_id: e.entity } } });

/** All of one camera, on a page of its own. */
function cameraView(c, show) {
  const of = (...parts) => c.entities.filter((e) => parts.includes(e.part)), key = (k) => c.entities.find((e) => e.key === k);
  const buttons = of('move').filter((e) => e.entity.startsWith('button.')), rest = of('move').filter((e) => !e.entity.startsWith('button.'));
  const sections = [section([{ type: 'custom:gaze-camera-card', camera: c.path, ...wide }], 2)];
  if (of('state').length) sections.push(section([heading('Now', 'mdi:eye'), ...of('state').map((e) => tile(e)), ...of('count').map((e) => tile(e))]));
  if (of('control').length || of('button').length) sections.push(section([heading('Controls', 'mdi:tune'), ...of('control').map((e) => tile(e, e.entity.startsWith('text.') ? {} : { grid_options: { columns: 6 } })), ...of('button').map((e) => tile(e))]));
  if (buttons.length) sections.push(section([heading('Move', 'mdi:pan'), ...buttons.map(press), ...rest.map((e) => tile(e))]));
  if (show.includes('alerts')) sections.push(section([heading('Alerts', 'mdi:bell'), { type: 'custom:gaze-alerts-card', camera: c.id, limit: 12, ...wide }], 2));
  if (show.includes('statistics') && of('statistics').length) sections.push(section([heading('Statistics', 'mdi:chart-bar'), list([...of('statistics'), ...of('about')])]));
  const motion = key('motion');
  if (motion) sections.push(section([heading('Last 24 hours', 'mdi:history'), { type: 'history-graph', hours_to_show: 24, entities: of('state').slice(0, 6).map((e) => ({ entity: e.entity, name: e.name })) }]));
  return { title: c.name, path: c.path, type: 'sections', subview: true, max_columns: 3, sections };
}

function systemSection(s) {
  const at2 = (k) => s.entities.find((e) => e.key === `system_${k}`), used = new Set(), cards = [heading(s.name, 'mdi:server')];
  const add = (e, card) => { if (e) { used.add(e.entity); cards.push(card(e)); } };
  add(s.entities.find((e) => e.key === 'mode'), (e) => tile(e, { features: [{ type: 'select-options' }], ...wide }));
  for (const k of ['cpu', 'gaze_cpu', 'memory', 'gpu']) add(at2(k), (e) => ({ type: 'gauge', entity: e.entity, name: e.name, min: 0, max: 100, needle: true, severity: { green: 0, yellow: 75, red: 90 }, grid_options: { columns: 6 } }));
  const events = s.entities.filter((e) => e.key.startsWith('event_')), others = s.entities.filter((e) => !used.has(e.entity) && !events.includes(e));
  const out = [section(cards)];
  if (others.length || s.update) out.push(section([heading('Drives and more', 'mdi:harddisk'), ...others.map((e) => tile(e)), ...(s.update ? [{ type: 'tile', entity: s.update, name: 'GAZE’s version' }] : [])]));
  if (events.length) out.push(section([heading('Tell GAZE that this happened', 'mdi:bell-plus'), ...events.map((e) => tile(e, { tap_action: { action: 'perform-action', perform_action: 'button.press', target: { entity_id: e.entity } } }))]));
  return out;
}

class GazeStrategy extends HTMLElement {
  static async generate(config, hass) {
    let now;
    try { asked = null; now = await ask(hass); } catch { now = { servers: [] }; }
    // (Number plates and known people only where GAZE looks for them: not a page of "Unknown".)
    const known = (e) => e.part !== 'statistics' || (hass.states[e.entity] || {}).state !== 'unknown';
    const cameras = now.servers.flatMap((s) => s.cameras).map((c) => ({ ...c, entities: c.entities.filter(known) })), show = [...new Set(now.servers.flatMap((s) => s.show))];
    if (!cameras.length) return { views: [{ title: 'GAZE', cards: [{ type: 'markdown', content: 'GAZE isn’t connected at the moment, or has no cameras yet. Load this page again in a moment.\n\n[The integration](/config/integrations/integration/gaze)' }] }] };
    const modes = now.servers.flatMap((s) => s.entities.filter((e) => e.key === 'mode'));
    // (Only what is going on: motion, and people, by camera.)
    const busy = cameras.flatMap((c) => c.entities.filter((e) => ['motion', 'person'].includes(e.key)).map((e) => ({ type: 'entity', entity: e.entity, name: `${c.name}: ${e.name.toLowerCase()}`, show_name: true, show_state: false, color: 'red', visibility: [{ condition: 'state', entity: e.entity, state: 'on' }], tap_action: { action: 'navigate', navigation_path: `/gaze/${c.path}` } })));
    const views = [{ title: 'Cameras', path: 'cameras', type: 'sections', max_columns: 4, badges: [...modes.map((e) => ({ type: 'entity', entity: e.entity, name: e.name, show_name: true })), ...busy],
      sections: [section([{ type: 'custom:gaze-group-card', ...wide }], 4)] }];
    const states = cameras.map((c) => [c, c.entities.filter((e) => e.part === 'state' || e.key === 'private')]).filter(([, e]) => e.length);
    if (show.includes('states') && states.length) views.push({ title: 'States', path: 'states', type: 'sections', max_columns: 4, sections: states.map(([c, e]) => section([heading(c.name, 'mdi:cctv', `/gaze/${c.path}`), ...e.map((x) => tile(x))])) });
    if (show.includes('alerts')) views.push({ title: 'Alerts', path: 'alerts', type: 'sections', max_columns: 4, sections: [section([{ type: 'custom:gaze-alerts-card', limit: 48, ...wide }], 4)] });
    const counted = cameras.map((c) => [c, c.entities.filter((e) => e.part === 'statistics')]).filter(([, e]) => e.length);
    if (show.includes('statistics') && counted.length) views.push({ title: 'Statistics', path: 'statistics', type: 'sections', max_columns: 4, sections: counted.map(([c, e]) => section([heading(c.name, 'mdi:cctv', `/gaze/${c.path}`), list(e)])) });
    if (show.includes('system') && now.servers.some((s) => s.entities.length)) views.push({ title: 'System', path: 'system', type: 'sections', max_columns: 4, sections: now.servers.filter((s) => s.entities.length).flatMap(systemSection) });
    return { title: 'GAZE', views: [...views, ...cameras.map((c) => cameraView(c, show))] };
  }
}

/** One camera, on its page: the group card with nothing else in it. */
class GazeCameraCard extends GazeGroupCard {
  setConfig(config) { this.path = config.camera; super.setConfig({}); }

  async draw(force) {
    const s = this.now.servers.find((x) => x.cameras.some((c) => c.path === this.path)), c = s && s.cameras.find((x) => x.path === this.path);
    if (!c) { this.say('This camera is no longer in GAZE.'); return; }
    this.chosen = `${s.id}/${ALL}`; this.opened = c.id;
    await super.draw(force);
  }

  open() { if (this.shown.length) more(this, this.shown[0].entity); }

  single(group, one, quality) { return super.single(group, one, quality).slice(1, -1); }
}

const define = (name, what) => { if (!customElements.get(name)) customElements.define(name, what); };
// (Home Assistant puts its own registry of elements in place while it starts, and what was registered before that is
// lost to it: so once its own first element is there.)
customElements.whenDefined('home-assistant').then(() => {
  define('gaze-group-card', GazeGroupCard);
  define('gaze-camera-card', GazeCameraCard);
  define('gaze-alerts-card', GazeAlertsCard);
  define('ll-strategy-dashboard-gaze', GazeStrategy);
});
window.customCards = window.customCards || [];
window.customCards.push(
  { type: 'gaze-group-card', name: 'GAZE group', description: 'A group of cameras live. A click opens one of them.', preview: false },
  { type: 'gaze-alerts-card', name: 'GAZE alerts', description: 'The newest alerts, with picture and video.', preview: false },
);
