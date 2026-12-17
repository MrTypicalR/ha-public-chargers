/*
 * Public Chargers card for Home Assistant.
 *
 * Comes with the Public Chargers integration, which loads it on every dashboard: no resource has to be
 * added. It finds the integration's sensor by its translation key, so a renamed entity keeps working.
 *
 *   type: custom:public-chargers-card
 *   title: Chargers        (optional; empty hides it)
 *   max_items: 8           (optional) chargers nearby before "Show more"
 *   only_free: false       (optional) start with only the free chargers nearby
 *   maps: google | apple   (optional) the app the route opens in
 *   show_followed, show_nearby: true | false
 *   show_map: true         (optional) a small map of the chargers nearby; tap a dot to see that charger
 *   map_height: 180        (optional) height of the map in pixels
 *   entry_id: ...          (optional) the place shown first, when there are several
 *   show_places: true      (optional) with several places, buttons to switch between them
 *
 * The map is Home Assistant's own map (ha-map, with its own tiles), loaded the way the map card loads it. On a
 * version of Home Assistant without it the card simply shows no map.
 *
 * A charger in use shows since when, and once the integration has watched it for a while, when it is usually free
 * again (learned per hour of the day, weekdays and weekends apart).
 */

const VERSION = '0.3.0';
const DOMAIN = 'public_chargers';
const MAP_ZOOM = 17;

const STRINGS = {
  en: {
    title: 'Chargers',
    subtitle: '{free} free within {radius} of {place}',
    followed: 'Following',
    nearby: 'Nearby',
    only_free: 'Only free',
    free: 'free',
    busy: 'in use',
    unknown: 'unknown',
    of: '{a} of {t}',
    stale: 'no news for {age}',
    missing: 'Not in the data right now',
    updated: 'Updated {time}',
    none_nearby: 'No chargers with these plugs within {radius}.',
    none_free: 'Nothing free nearby right now.',
    more: 'Show more',
    follow: 'Follow {address}',
    unfollow: 'Stop following {address}',
    bell_on: 'Notify me when {address} is free',
    bell_off: 'Stop the alert for {address}',
    alert_on: 'Alert on: you get a message when it is free',
    alert_on_battery: 'Alert on, when the battery is below {pct}%',
    busy_since: 'in use since {time}',
    usually_free_at: 'usually free again around {time}',
    usually_busy_today: 'usually in use the rest of the day',
    often_busy_now: 'often in use around this time',
    learning: 'learning when it is free',
    places: 'Places',
    navigate: 'Route to {address}',
    refresh: 'Update now',
    followed_toast: 'Following {address}',
    unfollowed_toast: 'No longer following {address}',
    alert_toast: 'You get a message when {address} is free',
    alert_off_toast: 'Alert for {address} off',
    failed: 'That did not work: {error}',
    not_found: 'Public Chargers was not found. Add the Public Chargers integration first.',
    unavailable: 'DOT-NL cannot be reached right now.',
    source: 'Data: NDW DOT-NL',
    map_label: 'Map of the chargers nearby',
    cfg_title: 'Title',
    cfg_max_items: 'Chargers nearby',
    cfg_only_free: 'Only free chargers',
    cfg_maps: 'Route with',
    cfg_show_followed: 'Followed chargers',
    cfg_show_nearby: 'Chargers nearby',
    cfg_show_map: 'Map',
    cfg_map_height: 'Map height (px)',
    cfg_entry_id: 'Place',
    cfg_show_places: 'Switch between places',
  },
  nl: {
    title: 'Laadpalen',
    subtitle: '{free} vrij binnen {radius} van {place}',
    followed: 'Gevolgd',
    nearby: 'In de buurt',
    only_free: 'Alleen vrij',
    free: 'vrij',
    busy: 'bezet',
    unknown: 'onbekend',
    of: '{a} van {t}',
    stale: 'al {age} niets gehoord',
    missing: 'Staat nu niet in de gegevens',
    updated: 'Bijgewerkt {time}',
    none_nearby: 'Geen laadpalen met deze stekkers binnen {radius}.',
    none_free: 'Er is nu niets vrij in de buurt.',
    more: 'Meer tonen',
    follow: '{address} volgen',
    unfollow: '{address} niet meer volgen',
    bell_on: 'Laat het weten als {address} vrij is',
    bell_off: 'Melding voor {address} uitzetten',
    alert_on: 'Melding aan: je krijgt bericht als hij vrij is',
    alert_on_battery: 'Melding aan, bij een accu onder {pct}%',
    busy_since: 'bezet sinds {time}',
    usually_free_at: 'meestal weer vrij rond {time}',
    usually_busy_today: 'meestal bezet de rest van de dag',
    often_busy_now: 'vaak bezet rond deze tijd',
    learning: 'leert nog wanneer hij vrij is',
    places: 'Plekken',
    navigate: 'Route naar {address}',
    refresh: 'Nu bijwerken',
    followed_toast: 'Je volgt {address}',
    unfollowed_toast: 'Je volgt {address} niet meer',
    alert_toast: 'Je krijgt bericht als {address} vrij is',
    alert_off_toast: 'Melding voor {address} uit',
    failed: 'Dat lukte niet: {error}',
    not_found: 'Public Chargers is niet gevonden. Voeg eerst de integratie Public Chargers toe.',
    unavailable: 'DOT-NL is nu niet bereikbaar.',
    source: 'Gegevens: NDW DOT-NL',
    map_label: 'Kaart van de laadpalen in de buurt',
    cfg_title: 'Titel',
    cfg_max_items: 'Laadpalen in de buurt',
    cfg_only_free: 'Alleen vrije laadpalen',
    cfg_maps: 'Route met',
    cfg_show_followed: 'Gevolgde laadpalen',
    cfg_show_nearby: 'Laadpalen in de buurt',
    cfg_show_map: 'Kaart',
    cfg_map_height: 'Hoogte van de kaart (px)',
    cfg_entry_id: 'Plek',
    cfg_show_places: 'Wisselen tussen plekken',
  },
};

function strings(lang) {
  const base = String(lang || 'en').toLowerCase().split('-')[0];
  return { ...STRINGS.en, ...(STRINGS[base] || {}) };
}

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

function fill(text, values) {
  return String(text).replace(/\{(\w+)\}/g, (_, key) => (values[key] ?? ''));
}

function mapsUrl(lat, lon, app) {
  const la = Number(lat).toFixed(6);
  const lo = Number(lon).toFixed(6);
  return app === 'apple'
    ? `https://maps.apple.com/?daddr=${la},${lo}&dirflg=d`
    : `https://www.google.com/maps/dir/?api=1&destination=${la},${lo}&travelmode=driving`;
}

function place(lat, lon) {
  const la = Number(lat);
  const lo = Number(lon);
  return lat !== null && lat !== undefined && lon !== null && lon !== undefined && Number.isFinite(la) && Number.isFinite(lo)
    ? [la, lo]
    : null;
}

/*
 * Home Assistant's map element is loaded with the map card. Creating a map card (it is thrown away) loads it; the
 * card then only uses ha-map when it can draw locations of its own (editableLocations).
 */
let haMapReady;
function loadHaMap() {
  haMapReady ??= (async () => {
    if (!customElements.get('ha-map')) {
      const helpers = await window.loadCardHelpers?.();
      helpers?.createCardElement({ type: 'map', entities: ['zone.home'] });
      await Promise.race([customElements.whenDefined('ha-map'), new Promise((resolve) => setTimeout(resolve, 15000))]);
    }
    const HaMap = customElements.get('ha-map');
    return Boolean(HaMap?.elementProperties?.has?.('editableLocations'));
  })().catch(() => false);
  return haMapReady;
}

/* The hour and the day in Home Assistant's time zone, which is what the integration learns in. */
function zoned(date, timeZone) {
  try {
    const parts = new Intl.DateTimeFormat('en-US', { timeZone, hour: 'numeric', hourCycle: 'h23', weekday: 'short', year: 'numeric', month: 'numeric', day: 'numeric' })
      .formatToParts(date);
    const get = (type) => parts.find((part) => part.type === type)?.value;
    return { hour: Number(get('hour')) % 24, weekend: ['Sat', 'Sun'].includes(get('weekday')), day: `${get('year')}-${get('month')}-${get('day')}` };
  } catch (err) {
    return { hour: date.getHours(), weekend: [0, 6].includes(date.getDay()), day: date.toDateString() };
  }
}

class Fmt {
  constructor(hass) {
    this.lang = hass?.locale?.language || hass?.language || navigator.language || 'en';
    this.t = strings(this.lang);
    this.num = new Intl.NumberFormat(this.lang, { maximumFractionDigits: 1 });
    this.rel = new Intl.RelativeTimeFormat(this.lang, { numeric: 'auto' });
    this.zone = hass?.config?.time_zone || undefined;
    try {
      this.clock = new Intl.DateTimeFormat(this.lang, { hour: 'numeric', minute: '2-digit', timeZone: this.zone });
      this.dayClock = new Intl.DateTimeFormat(this.lang, { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: this.zone });
    } catch (err) {
      this.clock = new Intl.DateTimeFormat(this.lang, { hour: 'numeric', minute: '2-digit' });
      this.dayClock = new Intl.DateTimeFormat(this.lang, { weekday: 'short', hour: 'numeric', minute: '2-digit' });
    }
    this.hourClock = new Intl.DateTimeFormat(this.lang, { hour: 'numeric', minute: '2-digit', timeZone: 'UTC' });
  }

  now() {
    return zoned(new Date(), this.zone);
  }

  /* 17:06 today, or "wo 17:06" on an earlier day. */
  since(iso) {
    const time = Date.parse(iso || '');
    if (Number.isNaN(time)) return '';
    const date = new Date(time);
    return zoned(date, this.zone).day === this.now().day ? this.clock.format(date) : this.dayClock.format(date);
  }

  /* An hour of the day as a time: 21:00. */
  hour(hour) {
    return this.hourClock.format(Date.UTC(2000, 0, 1, hour));
  }

  distance(meters) {
    if (meters === null || meters === undefined) return '';
    return meters < 1000 ? `${Math.round(meters / 10) * 10} m` : `${this.num.format(meters / 1000)} km`;
  }

  kw(power) {
    if (!power) return '';
    return `${this.num.format(power >= 10 ? Math.round(power) : power)} kW`;
  }

  ago(iso) {
    const time = Date.parse(iso || '');
    if (Number.isNaN(time)) return '';
    const minutes = Math.round((time - Date.now()) / 60000);
    if (Math.abs(minutes) < 60) return this.rel.format(minutes, 'minute');
    const hours = Math.round(minutes / 60);
    if (Math.abs(hours) < 24) return this.rel.format(hours, 'hour');
    return this.rel.format(Math.round(hours / 24), 'day');
  }

  age(iso) {
    const time = Date.parse(iso || '');
    if (Number.isNaN(time)) return '?';
    const days = Math.max(1, Math.round((Date.now() - time) / 86400000));
    return new Intl.NumberFormat(this.lang, { style: 'unit', unit: 'day', unitDisplay: 'long' }).format(days);
  }
}

const CSS = `
  :host { display: block; }
  ha-card { overflow: hidden; }
  .wrap { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  .top, .rest { display: contents; }
  .map-box { border-radius: 12px; overflow: hidden; isolation: isolate; position: relative; z-index: 0;
    background: color-mix(in srgb, var(--primary-text-color) 6%, transparent); }
  .map-box[hidden] { display: none; }
  .map-box ha-map { display: block; }
  .picked .row { box-shadow: inset 0 0 0 2px var(--primary-color); }
  .head { display: flex; align-items: center; gap: 12px; }
  .logo { width: 40px; height: 40px; border-radius: 12px; display: grid; place-items: center; flex: none;
    background: color-mix(in srgb, var(--success-color, #43a047) 16%, transparent); color: var(--success-color, #43a047); }
  .head-text { flex: 1; min-width: 0; }
  .title { font-size: 18px; font-weight: 600; line-height: 1.3; }
  .sub { font-size: 13px; color: var(--secondary-text-color); }
  .icon-btn { width: 40px; height: 40px; border: none; border-radius: 50%; background: none; cursor: pointer; flex: none;
    display: grid; place-items: center; color: var(--secondary-text-color); }
  .icon-btn:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .icon-btn:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .icon-btn.on { color: var(--warning-color, #ffa600); }
  .icon-btn.star.on { color: var(--primary-color); }
  .icon-btn:disabled { opacity: 0.5; cursor: default; }
  .spin ha-icon { animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .section-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .section-title { font-size: 14px; font-weight: 600; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: 0.04em; }
  .chip { border: 1px solid var(--divider-color); border-radius: 999px; padding: 4px 12px; min-height: 32px; font: inherit; font-size: 13px;
    background: none; color: var(--primary-text-color); cursor: pointer; }
  .chip[aria-pressed="true"] { background: color-mix(in srgb, var(--primary-color) 14%, transparent); border-color: var(--primary-color); }
  .list { display: flex; flex-direction: column; gap: 8px; }
  .row { display: flex; align-items: center; gap: 12px; padding: 8px 4px 8px 8px; border-radius: 12px;
    background: color-mix(in srgb, var(--primary-text-color) 4%, transparent); }
  .badge { flex: none; width: 56px; padding: 6px 0; border-radius: 10px; text-align: center; line-height: 1.15; }
  .badge .count { display: block; font-size: 16px; font-weight: 700; }
  .badge .word { display: block; font-size: 11px; }
  .badge.free { background: color-mix(in srgb, var(--success-color, #43a047) 18%, transparent); color: var(--primary-text-color); }
  .badge.busy { background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); color: var(--primary-text-color); }
  .badge.unknown { background: color-mix(in srgb, var(--disabled-text-color, #9e9e9e) 18%, transparent); color: var(--secondary-text-color); }
  .info { flex: 1; min-width: 0; }
  .address { font-size: 15px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta { font-size: 13px; color: var(--secondary-text-color); display: flex; flex-wrap: wrap; column-gap: 6px; }
  .meta .dc { color: var(--warning-color, #ffa600); }
  .meta .warn { color: var(--warning-color, #ffa600); }
  .meta .bell { color: var(--warning-color, #ffa600); }
  .actions { display: flex; align-items: center; flex: none; }
  a.icon-btn { text-decoration: none; }
  .empty { font-size: 14px; color: var(--secondary-text-color); padding: 4px 0; }
  .notice { font-size: 14px; padding: 10px 12px; border-radius: 12px;
    background: color-mix(in srgb, var(--warning-color, #ffa600) 15%, transparent); }
  .more { align-self: center; }
  .places { display: flex; flex-wrap: wrap; gap: 8px; margin-top: -4px; }
  .status { font-size: 13px; color: var(--primary-text-color); }
  .status.bell { color: var(--warning-color, #ffa600); }
  .source { font-size: 11px; color: var(--secondary-text-color); text-align: right; }
`;

class PublicChargersCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    // The map stays put while the rest is redrawn: moving it would start it over.
    this.shadowRoot.innerHTML = `<style>${CSS}</style>
      <ha-card><div class="wrap"><div class="top"></div><div class="map-box" role="region" hidden></div><div class="rest"></div></div></ha-card>`;
    this._top = this.shadowRoot.querySelector('.top');
    this._mapBox = this.shadowRoot.querySelector('.map-box');
    this._rest = this.shadowRoot.querySelector('.rest');
    this._pending = new Set();
    this._shown = 0;
    this._onlyFree = null;
    this._signature = '';
    this._selected = null;
    this._mapOk = undefined;
    this._markerEls = new Map();
    this.shadowRoot.addEventListener('click', (event) => this._onClick(event));
  }

  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const lang = document.querySelector('home-assistant')?.hass?.locale?.language || document.documentElement.lang || navigator.language;
    const t = strings(lang);
    return {
      schema: [
        { name: 'title', default: t.title, selector: { text: {} } },
        {
          type: 'grid',
          name: '',
          schema: [
            { name: 'max_items', default: 8, selector: { number: { min: 1, max: 40, mode: 'box' } } },
            { name: 'maps', default: 'google', selector: { select: { mode: 'dropdown', options: [
              { value: 'google', label: 'Google Maps' },
              { value: 'apple', label: 'Apple Maps' },
            ] } } },
          ],
        },
        {
          type: 'grid',
          name: '',
          schema: [
            { name: 'only_free', default: false, selector: { boolean: {} } },
            { name: 'show_followed', default: true, selector: { boolean: {} } },
            { name: 'show_nearby', default: true, selector: { boolean: {} } },
            { name: 'show_places', default: true, selector: { boolean: {} } },
          ],
        },
        {
          type: 'grid',
          name: '',
          schema: [
            { name: 'show_map', default: true, selector: { boolean: {} } },
            { name: 'map_height', default: 180, selector: { number: { min: 120, max: 400, step: 10, mode: 'box' } } },
          ],
        },
        { name: 'entry_id', selector: { config_entry: { integration: DOMAIN } } },
      ],
      computeLabel: (schema) => t[`cfg_${schema.name}`] || schema.name,
    };
  }

  setConfig(config) {
    this._config = {
      max_items: 8, only_free: false, maps: 'google', show_followed: true, show_nearby: true, show_map: true, map_height: 180,
      show_places: true,
      ...(config || {}),
    };
    this._placeId = null;
    this._onlyFree = null;
    this._shown = 0;
    this._signature = '';
    this._fitKey = '';
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  connectedCallback() {
    clearInterval(this._timer);
    // The "updated" times move on by themselves.
    this._timer = setInterval(() => this._render(true), 60000);
    this._render(true);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    this._timer = undefined;
  }

  getCardSize() {
    return this._config?.show_map === false ? 6 : 6 + Math.ceil(this._mapHeight() / 50);
  }

  _mapHeight() {
    return Math.min(400, Math.max(120, Number(this._config?.map_height) || 180));
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  /* The nearby sensors of all places: by translation key, so renaming them does not matter. The configured place
     comes first, then home, then the others by name. */
  _places() {
    const hass = this._hass;
    const found = [];
    for (const reg of Object.values(hass.entities || {})) {
      if (reg.platform !== DOMAIN || reg.translation_key !== 'free_nearby') continue;
      const state = hass.states[reg.entity_id];
      if (state?.attributes?.config_entry_id) found.push(state);
    }
    const first = this._config.entry_id;
    const rank = (state) => (state.attributes.config_entry_id === first ? 0 : state.attributes.location === 'zone.home' ? 1 : 2);
    return found.sort((a, b) => rank(a) - rank(b) || String(a.attributes.place || '').localeCompare(String(b.attributes.place || '')));
  }

  _find(places = this._places()) {
    const wanted = this._placeId || this._config.entry_id;
    return places.find((state) => state.attributes.config_entry_id === wanted) || places[0] || null;
  }

  _render(force = false) {
    if (!this._hass || !this._config) return;
    const places = this._places();
    const state = this._find(places);
    const signature = JSON.stringify([
      this._hass.locale, this._hass.themes?.darkMode, this._config, state?.last_updated, state?.state, [...this._pending],
      this._shown, this._onlyFree, this._selected, this._mapOk, places.map((one) => [one.attributes.config_entry_id, one.attributes.place]),
      this._placeId,
    ]);
    if (!force && signature === this._signature) return;
    this._signature = signature;

    const fmt = new Fmt(this._hass);
    const t = fmt.t;
    this._fmt = fmt;
    if (!state) {
      this._top.innerHTML = `<div class="empty">${esc(t.not_found)}</div>`;
      this._rest.innerHTML = '';
      this._hideMap();
      return;
    }
    const attrs = state.attributes || {};
    this._entryId = attrs.config_entry_id;
    const followed = Array.isArray(attrs.followed) ? attrs.followed : [];
    const nearby = Array.isArray(attrs.chargers) ? attrs.chargers : [];
    this._chargers = new Map([...nearby, ...followed].map((item) => [item.id, item]));
    const followedIds = new Set(followed.map((item) => item.id));
    if (this._selected && !this._chargers.has(this._selected)) this._selected = null;
    const title = this._config.title ?? t.title;
    const refreshing = this._pending.has('refresh');
    const subtitle = state.state === 'unavailable'
      ? ''
      : fill(t.subtitle, { free: state.state, radius: fmt.distance(attrs.radius), place: attrs.place || '' });

    this._top.innerHTML = `
      <div class="head">
        <div class="logo"><ha-icon icon="mdi:ev-station"></ha-icon></div>
        <div class="head-text">
          ${title ? `<div class="title">${esc(title)}</div>` : ''}
          ${subtitle ? `<div class="sub">${esc(subtitle)}</div>` : ''}
        </div>
        <button class="icon-btn ${refreshing ? 'spin' : ''}" data-act="refresh" title="${esc(t.refresh)}" aria-label="${esc(t.refresh)}" ${refreshing ? 'disabled' : ''}>
          <ha-icon icon="mdi:refresh"></ha-icon>
        </button>
      </div>${this._placesHtml(places, attrs.config_entry_id)}`;

    const sections = [];
    if (state.state === 'unavailable') sections.push(`<div class="notice">${esc(t.unavailable)}</div>`);
    // The charger tapped on the map, right under it.
    const picked = this._selected ? this._chargers.get(this._selected) : null;
    this._batteryBelow = Number(attrs.battery_below) || null;
    if (picked) sections.push(`<div class="list picked">${this._row(picked, followedIds.has(picked.id))}</div>`);
    if (this._config.show_followed && followed.length) {
      sections.push(`
        <div class="section-head"><div class="section-title">${esc(t.followed)}</div></div>
        <div class="list">${followed.map((item) => this._row(item, true)).join('')}</div>`);
    }
    if (this._config.show_nearby) sections.push(this._nearbySection(nearby, attrs));
    const updated = attrs.nearby_updated ? fill(t.updated, { time: fmt.ago(attrs.nearby_updated) }) : '';
    sections.push(`<div class="source">${esc([updated, t.source].filter(Boolean).join(' · '))}</div>`);
    this._rest.innerHTML = sections.join('');

    if (this._config.show_map === false || state.state === 'unavailable') this._hideMap();
    else this._drawMap(attrs, nearby, followed, followedIds);
  }

  _placesHtml(places, current) {
    if (places.length < 2 || this._config.show_places === false) return '';
    const t = this._fmt.t;
    return `<div class="places" role="group" aria-label="${esc(t.places)}">${places.map((one) => {
      const id = one.attributes.config_entry_id;
      return `<button class="chip" data-act="place" data-id="${esc(id)}" aria-pressed="${id === current}">${esc(one.attributes.place || id)}</button>`;
    }).join('')}</div>`;
  }

  /* ---- The map ---- */

  _hideMap() {
    this._mapBox.hidden = true;
    if (this._map) {
      this._map.remove();
      this._map = undefined;
      this._fitKey = '';
    }
  }

  _center(attrs) {
    const hass = this._hass;
    const where = attrs.location ? hass.states[attrs.location] : undefined;
    return place(where?.attributes?.latitude, where?.attributes?.longitude)
      || place(hass.config?.latitude, hass.config?.longitude);
  }

  _drawMap(attrs, nearby, followed, followedIds) {
    if (this._mapOk === undefined) {
      this._mapOk = null;
      loadHaMap().then((ok) => {
        this._mapOk = ok;
        this._render(true);
      });
    }
    const center = this._center(attrs);
    if (!this._mapOk || !center) {
      this._hideMap();
      return;
    }
    if (!this._map) {
      const map = document.createElement('ha-map');
      map.addEventListener('editable-location-clicked', (event) => this._onMarker(event.detail?.id));
      map.addEventListener('map-clicked', () => {
        // A tap on a dot can reach the map too; only a tap next to the dots closes the charger.
        if (Date.now() - (this._markerAt || 0) > 600 && this._selected) {
          this._selected = null;
          this._render(true);
        }
      });
      // Fit once the map is there; Home Assistant's own first fit leaves a wide margin.
      map.addEventListener('editing-available-changed', () => setTimeout(() => this._fit(), 0));
      this._mapBox.append(map);
      this._map = map;
    }
    this._mapBox.hidden = false;
    this._mapBox.setAttribute('aria-label', this._fmt.t.map_label);
    this._map.style.height = `${this._mapHeight()}px`;

    const t = this._fmt.t;
    const styles = getComputedStyle(this);
    const circle = styles.getPropertyValue('--primary-color').trim() || '#03a9f4';
    const radius = Math.max(50, Number(attrs.radius) || 1000);
    const locations = [{
      id: 'place',
      location: center,
      radius,
      element: this._placeEl(this._placeIcon(attrs)),
      elementSize: [24, 24],
      title: attrs.place || t.title,
      color: circle,
      locationEditable: false,
      radiusEditable: false,
    }];
    const seen = new Set();
    for (const item of [...nearby, ...followed.filter((one) => !nearby.some((near) => near.id === one.id))]) {
      const where = place(item.latitude, item.longitude);
      if (!where || seen.has(item.id)) continue;
      seen.add(item.id);
      const isFollowed = followedIds.has(item.id) || Boolean(item.followed);
      const size = isFollowed ? 26 : 22;
      locations.push({
        id: `c:${item.id}`,
        location: where,
        element: this._chargerEl(item, isFollowed),
        elementSize: [size, size],
        title: this._markerTitle(this._chargers.get(item.id) || item),
        locationEditable: false,
        radiusEditable: false,
        activatable: true,
        // The circle is fitted; only a followed charger further away widens the view.
        fit: isFollowed,
      });
    }
    for (const id of [...this._markerEls.keys()]) if (!seen.has(id)) this._markerEls.delete(id);
    this._map.editableLocations = locations;

    const key = JSON.stringify([center, radius, this._mapHeight()]);
    if (key !== this._fitKey) {
      this._fitKey = key;
      this._fit();
    }
  }

  _fit() {
    // Before the map is there this does nothing; the map then calls it again (editing-available-changed).
    this._map?.fitMap?.({ pad: 0.06, zoom: MAP_ZOOM });
  }

  /* The icon of the place: its own icon, else one for its kind (home, zone, person, tracker). */
  _placeIcon(attrs) {
    const id = String(attrs.location || 'zone.home');
    const own = this._hass.entities?.[id]?.icon || this._hass.states[id]?.attributes?.icon;
    if (own) return own;
    if (id === 'zone.home') return 'mdi:home';
    if (id.startsWith('person.')) return 'mdi:account';
    if (id.startsWith('device_tracker.')) return 'mdi:crosshairs-gps';
    return 'mdi:map-marker';
  }

  _placeEl(icon) {
    if (!this._placeElement) {
      const el = document.createElement('div');
      el.innerHTML = `<div style="width:100%;height:100%;box-sizing:border-box;border-radius:50%;display:grid;place-items:center;
        background:var(--primary-color);color:var(--text-primary-color, #fff);border:2px solid var(--card-background-color, #fff);
        box-shadow:0 1px 3px rgba(0,0,0,.35);--mdc-icon-size:14px"><ha-icon></ha-icon></div>`;
      this._placeElement = el;
    }
    const iconEl = this._placeElement.querySelector('ha-icon');
    if (iconEl.getAttribute('icon') !== icon) iconEl.setAttribute('icon', icon);
    return this._placeElement;
  }

  /* A dot with the number of free points: green with points free, red when all are in use, grey when unknown. */
  _chargerEl(item, isFollowed) {
    let el = this._markerEls.get(item.id);
    if (!el) {
      el = document.createElement('div');
      el.append(document.createElement('div'));
      this._markerEls.set(item.id, el);
    }
    const found = item.found !== false;
    const free = Number(item.available) || 0;
    const fillColor = !found ? 'var(--disabled-color, #9e9e9e)' : free > 0 ? 'var(--success-color, #43a047)' : 'var(--error-color, #db4437)';
    const ring = isFollowed ? 'var(--primary-color)' : 'var(--card-background-color, #fff)';
    const selected = this._selected === item.id;
    // The engine sizes and moves the outer element; the look is on the inner one.
    el.firstChild.style.cssText = `width:100%;height:100%;box-sizing:border-box;border-radius:50%;display:grid;place-items:center;
      background:${fillColor};color:#fff;font:700 12px/1 var(--ha-font-family-body, Roboto, sans-serif);
      border:${isFollowed ? 3 : 2}px solid ${ring};box-shadow:0 1px 3px rgba(0,0,0,.4);opacity:${item.stale ? 0.55 : 1};
      ${selected ? 'outline:3px solid var(--primary-color);outline-offset:2px;' : ''}`;
    el.firstChild.textContent = found ? String(free) : '?';
    return el;
  }

  _markerTitle(item) {
    const fmt = this._fmt;
    const t = fmt.t;
    const address = item.address || item.id;
    if (item.found === false) return `${address} · ${t.unknown}`;
    const free = Number(item.available) || 0;
    const parts = [address, `${free}/${Number(item.total) || 0} ${free > 0 ? t.free : t.busy}`];
    if (item.distance !== null && item.distance !== undefined) parts.push(fmt.distance(item.distance));
    return parts.join(' · ');
  }

  _onMarker(id) {
    if (!id || !id.startsWith('c:')) return;
    this._markerAt = Date.now();
    const chargerId = id.slice(2);
    this._selected = this._selected === chargerId ? null : chargerId;
    this._render(true);
  }

  _nearbySection(nearby, attrs) {
    const t = this._fmt.t;
    const onlyFree = this._onlyFree ?? Boolean(this._config.only_free);
    const items = onlyFree ? nearby.filter((item) => item.available > 0) : nearby;
    const max = Math.max(1, Number(this._config.max_items) || 8);
    const shown = Math.max(max, this._shown);
    let body;
    if (!nearby.length) body = `<div class="empty">${esc(fill(t.none_nearby, { radius: this._fmt.distance(attrs.radius) }))}</div>`;
    else if (!items.length) body = `<div class="empty">${esc(t.none_free)}</div>`;
    else body = `<div class="list">${items.slice(0, shown).map((item) => this._row(item, false)).join('')}</div>`;
    const more = items.length > shown ? `<button class="chip more" data-act="more">${esc(t.more)}</button>` : '';
    return `
      <div class="section-head">
        <div class="section-title">${esc(t.nearby)}</div>
        <button class="chip" data-act="only-free" aria-pressed="${onlyFree}">${esc(t.only_free)}</button>
      </div>
      ${body}${more}`;
  }

  _row(item, isFollowed) {
    const fmt = this._fmt;
    const t = fmt.t;
    const found = item.found !== false;
    const free = Number(item.available) || 0;
    const total = Number(item.total) || 0;
    const kind = !found ? 'unknown' : free > 0 ? 'free' : 'busy';
    const word = !found ? t.unknown : free > 0 ? t.free : t.busy;
    const count = found ? `${free}/${total}` : '?';
    const followedNow = isFollowed || item.followed;
    const meta = [];
    if (!found) meta.push(`<span>${esc(t.missing)}</span>`);
    else {
      const plugs = Array.isArray(item.plugs) ? item.plugs.join(' / ') : '';
      if (plugs || item.power_kw) meta.push(`<span${item.dc ? ' class="dc"' : ''}>${esc([plugs, fmt.kw(item.power_kw)].filter(Boolean).join(' · '))}</span>`);
      if (item.distance !== null && item.distance !== undefined) meta.push(`<span>${esc(fmt.distance(item.distance))}</span>`);
      if (item.operator) meta.push(`<span>${esc(item.operator)}</span>`);
      if (item.stale) meta.push(`<span class="warn">${esc(fill(t.stale, { age: fmt.age(item.updated) }))}</span>`);
    }
    // Since when it is in use, and when it is usually free: a line of its own.
    const status = [];
    if (found && !item.stale) {
      if (free === 0 && total > 0 && item.updated) status.push(fill(t.busy_since, { time: fmt.since(item.updated) }));
      const usual = this._usualText(item, free, isFollowed);
      if (usual) status.push(usual);
    }
    const bellText = isFollowed && item.alert
      ? (this._batteryBelow ? fill(t.alert_on_battery, { pct: this._batteryBelow }) : t.alert_on)
      : '';
    const address = item.address || item.id;
    const busy = this._pending.has(`${item.id}`);
    const bell = isFollowed
      ? `<button class="icon-btn ${item.alert ? 'on' : ''}" data-act="alert" data-id="${esc(item.id)}" ${busy ? 'disabled' : ''}
          aria-pressed="${Boolean(item.alert)}" title="${esc(fill(item.alert ? t.bell_off : t.bell_on, { address }))}"
          aria-label="${esc(fill(item.alert ? t.bell_off : t.bell_on, { address }))}">
          <ha-icon icon="${item.alert ? 'mdi:bell-ring' : 'mdi:bell-outline'}"></ha-icon></button>`
      : '';
    const star = `<button class="icon-btn star ${followedNow ? 'on' : ''}" data-act="${followedNow ? 'unfollow' : 'follow'}" data-id="${esc(item.id)}"
        ${busy ? 'disabled' : ''} aria-pressed="${Boolean(followedNow)}" title="${esc(fill(followedNow ? t.unfollow : t.follow, { address }))}"
        aria-label="${esc(fill(followedNow ? t.unfollow : t.follow, { address }))}">
        <ha-icon icon="${followedNow ? 'mdi:star' : 'mdi:star-outline'}"></ha-icon></button>`;
    const hasPlace = Number.isFinite(Number(item.latitude)) && Number.isFinite(Number(item.longitude));
    const route = hasPlace
      ? `<a class="icon-btn" href="${esc(mapsUrl(item.latitude, item.longitude, this._config.maps))}" target="_blank" rel="noreferrer"
          title="${esc(fill(t.navigate, { address }))}" aria-label="${esc(fill(t.navigate, { address }))}"><ha-icon icon="mdi:directions"></ha-icon></a>`
      : '';
    return `
      <div class="row">
        <div class="badge ${kind}" aria-label="${esc(found ? fill(t.of, { a: free, t: total }) + ' ' + word : word)}">
          <span class="count">${esc(count)}</span><span class="word">${esc(word)}</span>
        </div>
        <div class="info">
          <div class="address" title="${esc(address)}">${esc(address)}</div>
          <div class="meta">${meta.join('<span aria-hidden="true">·</span>')}</div>
          ${status.length ? `<div class="status">${esc(status.join(' · '))}</div>` : ''}
          ${bellText ? `<div class="status bell">${esc(bellText)}</div>` : ''}
        </div>
        <div class="actions">${bell}${star}${route}</div>
      </div>`;
  }

  /* When a charger is usually free, from what the integration learned: per hour of the day, 0 (never) to 9 (always)
     free, or "." for an hour it has not watched long enough. */
  _usualText(item, free, isFollowed) {
    const fmt = this._fmt;
    const t = fmt.t;
    const now = fmt.now();
    const line = Array.isArray(item.usual) ? String(item.usual[now.weekend ? 1 : 0] || '') : '';
    const known = (hour) => line.length === 24 && line[hour] !== '.';
    if (!line.split('').some((_, hour) => known(hour))) return isFollowed ? t.learning : null;
    if (free === 0) {
      let rest = 0;
      for (let hour = now.hour + 1; hour < 24; hour += 1) {
        if (!known(hour)) continue;
        rest += 1;
        if (Number(line[hour]) >= 6) return fill(t.usually_free_at, { time: fmt.hour(hour) });
      }
      return now.hour < 23 && rest === 23 - now.hour ? t.usually_busy_today : null;
    }
    return known(now.hour) && Number(line[now.hour]) <= 3 ? t.often_busy_now : null;
  }

  _onClick(event) {
    const button = event.target.closest?.('[data-act]');
    if (!button || button.disabled) return;
    const act = button.dataset.act;
    if (act === 'place') {
      if (button.dataset.id !== this._entryId) {
        this._placeId = button.dataset.id;
        this._selected = null;
        this._shown = 0;
        this._render(true);
      }
    } else if (act === 'only-free') {
      this._onlyFree = !(this._onlyFree ?? Boolean(this._config.only_free));
      this._render(true);
    } else if (act === 'more') {
      this._shown = Math.max(Number(this._config.max_items) || 8, this._shown) + (Number(this._config.max_items) || 8);
      this._render(true);
    } else if (act === 'refresh') {
      this._call('refresh', 'refresh', {});
    } else if (['follow', 'unfollow', 'alert'].includes(act)) {
      const id = button.dataset.id;
      const item = this._chargers?.get(id) || {};
      const address = item.address || id;
      const t = this._fmt.t;
      if (act === 'alert') {
        const on = !item.alert;
        this._call(id, 'set_alert', { charger_id: id, on }, fill(on ? t.alert_toast : t.alert_off_toast, { address }));
      } else {
        this._call(id, act, { charger_id: id }, fill(act === 'follow' ? t.followed_toast : t.unfollowed_toast, { address }));
      }
    }
  }

  async _call(key, service, data, done) {
    this._pending.add(key);
    this._render(true);
    try {
      await this._hass.callService(DOMAIN, service, { ...data, ...(this._entryId ? { config_entry_id: this._entryId } : {}) });
      if (done) this._toast(done);
    } catch (err) {
      this._toast(fill(this._fmt.t.failed, { error: err?.message || err }));
    } finally {
      this._pending.delete(key);
      this._render(true);
    }
  }

  _toast(message) {
    this.dispatchEvent(new CustomEvent('hass-notification', { bubbles: true, composed: true, detail: { message } }));
  }
}

if (!customElements.get('public-chargers-card')) {
  customElements.define('public-chargers-card', PublicChargersCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: 'public-chargers-card',
    name: 'Public Chargers',
    description: 'Public chargers nearby with how many points are free, the chargers you follow and a bell for a message when one is free.',
    preview: true,
  });
  console.info(`%c PUBLIC-CHARGERS-CARD %c ${VERSION} `, 'color:#fff;background:#2e7d32;font-weight:700', 'color:#2e7d32;background:#fff');
}
