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
 *   entry_id: ...          (optional) which place, when there are several
 */

const VERSION = '0.1.0';
const DOMAIN = 'public_chargers';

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
    cfg_title: 'Title',
    cfg_max_items: 'Chargers nearby',
    cfg_only_free: 'Only free chargers',
    cfg_maps: 'Route with',
    cfg_show_followed: 'Followed chargers',
    cfg_show_nearby: 'Chargers nearby',
    cfg_entry_id: 'Place',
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
    cfg_title: 'Titel',
    cfg_max_items: 'Laadpalen in de buurt',
    cfg_only_free: 'Alleen vrije laadpalen',
    cfg_maps: 'Route met',
    cfg_show_followed: 'Gevolgde laadpalen',
    cfg_show_nearby: 'Laadpalen in de buurt',
    cfg_entry_id: 'Plek',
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

class Fmt {
  constructor(hass) {
    this.lang = hass?.locale?.language || hass?.language || navigator.language || 'en';
    this.t = strings(this.lang);
    this.num = new Intl.NumberFormat(this.lang, { maximumFractionDigits: 1 });
    this.rel = new Intl.RelativeTimeFormat(this.lang, { numeric: 'auto' });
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
  .source { font-size: 11px; color: var(--secondary-text-color); text-align: right; }
`;

class PublicChargersCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="main"></div>`;
    this._main = this.shadowRoot.querySelector('.main');
    this._pending = new Set();
    this._shown = 0;
    this._onlyFree = null;
    this._signature = '';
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
          ],
        },
        { name: 'entry_id', selector: { config_entry: { integration: DOMAIN } } },
      ],
      computeLabel: (schema) => t[`cfg_${schema.name}`] || schema.name,
    };
  }

  setConfig(config) {
    this._config = { max_items: 8, only_free: false, maps: 'google', show_followed: true, show_nearby: true, ...(config || {}) };
    this._onlyFree = null;
    this._shown = 0;
    this._signature = '';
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
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  /* The nearby sensor of the place: by translation key, so renaming it does not matter. */
  _find() {
    const hass = this._hass;
    const wanted = this._config.entry_id;
    for (const reg of Object.values(hass.entities || {})) {
      if (reg.platform !== DOMAIN || reg.translation_key !== 'free_nearby') continue;
      const state = hass.states[reg.entity_id];
      if (!state) continue;
      if (wanted && state.attributes.config_entry_id !== wanted) continue;
      return state;
    }
    return null;
  }

  _render(force = false) {
    if (!this._hass || !this._config) return;
    const state = this._find();
    const signature = JSON.stringify([this._hass.locale, this._config, state?.last_updated, state?.state, [...this._pending], this._shown, this._onlyFree]);
    if (!force && signature === this._signature) return;
    this._signature = signature;

    const fmt = new Fmt(this._hass);
    const t = fmt.t;
    this._fmt = fmt;
    if (!state) {
      this._main.innerHTML = `<ha-card><div class="wrap"><div class="empty">${esc(t.not_found)}</div></div></ha-card>`;
      return;
    }
    const attrs = state.attributes || {};
    this._entryId = attrs.config_entry_id;
    const followed = Array.isArray(attrs.followed) ? attrs.followed : [];
    const nearby = Array.isArray(attrs.chargers) ? attrs.chargers : [];
    this._chargers = new Map([...nearby, ...followed].map((item) => [item.id, item]));
    const title = this._config.title ?? t.title;
    const refreshing = this._pending.has('refresh');
    const subtitle = state.state === 'unavailable'
      ? ''
      : fill(t.subtitle, { free: state.state, radius: fmt.distance(attrs.radius), place: attrs.place || '' });

    const sections = [];
    if (state.state === 'unavailable') sections.push(`<div class="notice">${esc(t.unavailable)}</div>`);
    if (this._config.show_followed && followed.length) {
      sections.push(`
        <div class="section-head"><div class="section-title">${esc(t.followed)}</div></div>
        <div class="list">${followed.map((item) => this._row(item, true)).join('')}</div>`);
    }
    if (this._config.show_nearby) sections.push(this._nearbySection(nearby, attrs));
    const updated = attrs.nearby_updated ? fill(t.updated, { time: fmt.ago(attrs.nearby_updated) }) : '';

    this._main.innerHTML = `
      <ha-card>
        <div class="wrap">
          <div class="head">
            <div class="logo"><ha-icon icon="mdi:ev-station"></ha-icon></div>
            <div class="head-text">
              ${title ? `<div class="title">${esc(title)}</div>` : ''}
              ${subtitle ? `<div class="sub">${esc(subtitle)}</div>` : ''}
            </div>
            <button class="icon-btn ${refreshing ? 'spin' : ''}" data-act="refresh" title="${esc(t.refresh)}" aria-label="${esc(t.refresh)}" ${refreshing ? 'disabled' : ''}>
              <ha-icon icon="mdi:refresh"></ha-icon>
            </button>
          </div>
          ${sections.join('')}
          <div class="source">${esc([updated, t.source].filter(Boolean).join(' · '))}</div>
        </div>
      </ha-card>`;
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
    if (isFollowed && item.alert) meta.push(`<span class="bell">${esc(t.alert_on)}</span>`);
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
        </div>
        <div class="actions">${bell}${star}${route}</div>
      </div>`;
  }

  _onClick(event) {
    const button = event.target.closest?.('[data-act]');
    if (!button || button.disabled) return;
    const act = button.dataset.act;
    if (act === 'only-free') {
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
