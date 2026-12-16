/*
 * Appliance Session card for the Appliance Sessions integration.
 * Shows the appliance, its running (or last) session and the time spent in
 * four power zones, each a quarter of the session's peak power.
 */

const CARD_VERSION = "0.3.0";

// Ordinal one-hue ramp (validated): zone 1 -> zone 4
const ZONE_COLORS = {
  light: ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"],
  dark: ["#1757ac", "#257de0", "#6aabf1", "#b6d5f8"],
};

const TEXT = {
  en: {
    running: "Running",
    starting: "Starting",
    stopping: "Finishing",
    idle: "Idle",
    since: "since",
    duration: "Duration",
    energy: "Energy",
    cost: "Cost",
    peak: "Peak",
    zones: "Power zones",
    ofPeak: "quarters of {peak} peak",
    last: "Last session",
    noSessions: "No sessions yet",
    avg: "avg",
    pauseNote: "Zone 1 includes pauses at 0 W.",
    entityMissing: "Entity not found",
  },
  de: {
    running: "Läuft",
    starting: "Startet",
    stopping: "Endet",
    idle: "Aus",
    since: "seit",
    duration: "Dauer",
    energy: "Energie",
    cost: "Kosten",
    peak: "Spitze",
    zones: "Leistungszonen",
    ofPeak: "Viertel von {peak} Spitze",
    last: "Letzte Sitzung",
    noSessions: "Noch keine Sitzungen",
    avg: "Ø",
    pauseNote: "Zone 1 enthält Pausen bei 0 W.",
    entityMissing: "Entität nicht gefunden",
  },
};

// Simple line drawings, 64x64, drawn with currentColor.
const ART = {
  oven: `
    <rect x="8" y="6" width="48" height="52" rx="5"/>
    <line x1="8" y1="18" x2="56" y2="18"/>
    <circle cx="18" cy="12" r="2.2" class="fill"/><circle cx="27" cy="12" r="2.2" class="fill"/>
    <rect x="15" y="25" width="34" height="25" rx="3"/>
    <path class="hot" d="M20 44 q3 -4 6 0 t6 0 t6 0 t6 0"/>
    <line x1="22" y1="29" x2="42" y2="29" class="soft"/>`,
  dishwasher: `
    <rect x="8" y="6" width="48" height="52" rx="5"/>
    <line x1="8" y1="16" x2="56" y2="16"/>
    <circle cx="47" cy="11" r="2" class="fill"/>
    <line x1="14" y1="11" x2="34" y2="11" class="soft"/>
    <path d="M16 36 h32 M16 48 h32" class="soft"/>
    <g class="drops">
      <path d="M24 22 q-2 3 0 4 q2 -1 0 -4z" class="fill"/>
      <path d="M32 24 q-2 3 0 4 q2 -1 0 -4z" class="fill"/>
      <path d="M40 22 q-2 3 0 4 q2 -1 0 -4z" class="fill"/>
    </g>`,
  washing_machine: `
    <rect x="8" y="6" width="48" height="52" rx="5"/>
    <line x1="8" y1="16" x2="56" y2="16"/>
    <circle cx="15" cy="11" r="2" class="fill"/>
    <line x1="24" y1="11" x2="44" y2="11" class="soft"/>
    <circle cx="32" cy="37" r="15"/>
    <g class="spin"><circle cx="32" cy="37" r="10" class="soft"/>
      <path d="M23 39 q4.5 -5 9 0 t9 0" /></g>`,
  dryer: `
    <rect x="8" y="6" width="48" height="52" rx="5"/>
    <line x1="8" y1="16" x2="56" y2="16"/>
    <circle cx="15" cy="11" r="2" class="fill"/>
    <path d="M38 11 h10 M38 13.5 h10" class="soft"/>
    <circle cx="32" cy="37" r="15"/>
    <g class="spin"><circle cx="32" cy="37" r="10" class="soft"/>
      <path d="M27 33 l10 8 M27 41 l10 -8" class="soft"/></g>`,
  cooktop: `
    <path class="steam" d="M22 14 q-3 -4 0 -8 M32 14 q-3 -4 0 -8 M42 14 q-3 -4 0 -8"/>
    <rect x="6" y="20" width="52" height="36" rx="5"/>
    <circle cx="19" cy="31" r="6" class="ring"/><circle cx="45" cy="31" r="6" class="ring"/>
    <circle cx="19" cy="46" r="5" class="ring"/><circle cx="45" cy="46" r="5" class="ring"/>
    <rect x="29" y="27" width="6" height="22" rx="2" class="soft"/>`,
  "3d_printer": `
    <rect x="8" y="6" width="48" height="52" rx="4"/>
    <line x1="14" y1="14" x2="50" y2="14" class="soft"/>
    <g class="head"><rect x="27" y="11" width="10" height="9" rx="2"/>
      <path d="M30 20 h4 l-2 4z" class="fill"/></g>
    <path class="hot layers" d="M24 44 h16 M23 41 h18 M25 38 h14"/>
    <line x1="14" y1="47" x2="50" y2="47"/>
    <line x1="18" y1="47" x2="18" y2="52" class="soft"/><line x1="46" y1="47" x2="46" y2="52" class="soft"/>`,
  other: `
    <path d="M24 6 v12 M40 6 v12"/>
    <rect x="16" y="18" width="32" height="18" rx="4"/>
    <path d="M32 36 v8 q0 10 10 10 h8" class="hot"/>`,
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

class ApplianceSessionCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        {
          name: "entity",
          required: true,
          selector: {
            entity: {
              filter: { integration: "appliance_sessions", domain: "binary_sensor" },
            },
          },
        },
        { name: "name", selector: { text: {} } },
        { name: "show_last_session", selector: { boolean: {} } },
      ],
      computeLabel: (s) =>
        ({ entity: "Appliance (running sensor)", name: "Name", show_last_session: "Show last session when idle" })[s.name],
    };
  }

  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (id) => id.startsWith("binary_sensor.") && hass.states[id].attributes.session_entity !== undefined
    );
    return { entity: entity || "", show_last_session: true };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("Choose the running sensor of an Appliance Sessions appliance (entity)");
    }
    this._config = { show_last_session: true, ...config };
    this._key = null;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this.connectedCallback();
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const main = hass.states[this._config.entity];
    const a = main?.attributes || {};
    const key = [
      main, hass.states[a.session_entity], hass.states[a.power_entity],
      hass.themes?.darkMode, hass.locale?.language,
    ];
    if (this._key && key.every((v, i) => v === this._key[i])) return;
    this._key = key;
    this._render();
  }

  getCardSize() {
    return 6;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _t(key) {
    const lang = (this._hass?.locale?.language || "en").split("-")[0];
    return (TEXT[lang] || TEXT.en)[key] ?? TEXT.en[key];
  }

  _num(value, digits) {
    const lang = this._hass?.locale?.language || "en";
    return new Intl.NumberFormat(lang, {
      minimumFractionDigits: digits, maximumFractionDigits: digits,
    }).format(value);
  }

  _money(value, currency) {
    const lang = this._hass?.locale?.language || "en";
    try {
      return new Intl.NumberFormat(lang, { style: "currency", currency }).format(value);
    } catch (e) {
      return `${this._num(value, 2)} ${currency}`;
    }
  }

  _dur(seconds) {
    const m = Math.round((seconds || 0) / 60);
    if (m < 60) return `${m} min`;
    return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} h`;
  }

  _time(iso, withDate) {
    if (!iso) return "";
    const lang = this._hass?.locale?.language || "en";
    const opts = withDate
      ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }
      : { hour: "2-digit", minute: "2-digit" };
    return new Intl.DateTimeFormat(lang, opts).format(new Date(iso));
  }

  _watts(w) {
    return w >= 1000 ? `${this._num(w / 1000, 2)} kW` : `${this._num(w, 0)} W`;
  }

  // Entities of the same appliance, found through the frontend entity registry
  _sibling(key) {
    const hass = this._hass;
    const main = hass.entities?.[this._config.entity];
    if (!main?.device_id) return undefined;
    const hit = Object.values(hass.entities).find(
      (e) => e.device_id === main.device_id && e.platform === "appliance_sessions" && e.translation_key === key
    );
    return hit?.entity_id;
  }

  _moreInfo(entityId) {
    if (!entityId) return;
    const ev = new Event("hass-more-info", { bubbles: true, composed: true });
    ev.detail = { entityId };
    this.dispatchEvent(ev);
  }

  _tap(entityId) {
    return entityId ? `data-entity="${esc(entityId)}" role="button" tabindex="0"` : "";
  }

  connectedCallback() {
    if (this._bound || !this.shadowRoot) return;
    this._bound = true;
    const open = (ev) => {
      const el = ev.composedPath().find((n) => n.dataset?.entity);
      if (!el) return;
      ev.stopPropagation();
      this._moreInfo(el.dataset.entity);
    };
    this.shadowRoot.addEventListener("click", open);
    this.shadowRoot.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        open(ev);
      }
    });
  }

  _fitZones(zones, total) {
    const est = zones.map((z) => Math.max(z.energy_kwh || 0, 0));
    const cap = zones.map((z, i) => Math.max((z.to_w * (z.seconds || 0)) / 3.6e6, est[i]));
    const out = est.slice();
    let rest = (total || 0) - est.reduce((a, b) => a + b, 0);
    if (!(rest > 0)) return out; // only fill a shortfall; never take energy away
    for (let round = 0; round < zones.length && rest > 1e-9; round++) {
      const open = out.map((v, i) => i).filter((i) => cap[i] - out[i] > 1e-9);
      if (!open.length) break;
      const weight = open.reduce((a, i) => a + (est[i] || (zones[i].seconds || 0) * 1e-9), 0);
      if (!(weight > 0)) break;
      let used = 0;
      for (const i of open) {
        const want = (rest * (est[i] || (zones[i].seconds || 0) * 1e-9)) / weight;
        const add = Math.min(want, cap[i] - out[i]);
        out[i] += add;
        used += add;
      }
      rest -= used;
    }
    return out;
  }

  _render() {
    const hass = this._hass;
    const cfg = this._config;
    const main = hass.states[cfg.entity];
    if (!main) {
      this.shadowRoot.innerHTML = `<ha-card><div class="warn" style="padding:16px">${esc(this._t("entityMissing"))}: ${esc(cfg.entity)}</div></ha-card>`;
      return;
    }
    const a = main.attributes;
    const type = ART[a.appliance_type] ? a.appliance_type : "other";
    const phase = a.phase || "idle";
    const running = main.state === "on";
    const currency = a.currency || "EUR";
    const dark = !!hass.themes?.darkMode;
    const colors = ZONE_COLORS[dark ? "dark" : "light"];

    const live = running ? hass.states[a.session_entity]?.attributes?.session : null;
    const session = live || (cfg.show_last_session ? a.last_session : null);
    const isLast = !live && !!session;

    const powerState = hass.states[a.power_entity];
    let power = null;
    if (powerState && !isNaN(parseFloat(powerState.state))) {
      power = parseFloat(powerState.state);
      if ((powerState.attributes.unit_of_measurement || "").toLowerCase() === "kw") power *= 1000;
    }

    const name = cfg.name || (main.attributes.friendly_name || "").replace(/\s+(Running|Läuft)$/i, "");

    let status;
    if (running) {
      status = `${this._t(phase === "stopping" ? "stopping" : "running")} · ${this._t("since")} ${this._time(a.started)}`;
    } else if (phase === "starting") {
      status = this._t("starting");
    } else if (session) {
      status = `${this._t("idle")} · ${this._t("last")} ${this._time(session.end, true)}`;
    } else {
      status = this._t("idle");
    }

    const pre = isLast ? "last_session_" : "current_session_";
    const tiles = session
      ? [
          [this._t("duration"), this._dur(session.duration_s), this._sibling(pre + "duration")],
          [this._t("energy"), `${this._num(session.energy_kwh, 2)} kWh`, this._sibling(pre + "energy")],
          [this._t("cost"), this._money(session.cost, currency), this._sibling(pre + "cost")],
          [this._t("peak"), this._watts(session.peak_power_w || 0), a.power_entity],
        ]
      : null;
    const calendar = this._sibling("sessions");

    const zones = session?.zones || [];
    // Zone energies are estimated from power readings, which can be sparse
    // (meters that report only on change), while the session energy comes from
    // the energy counter. Give the difference to the zones, in proportion to
    // their energy, without any zone exceeding its upper power limit.
    // Times stay as measured.
    const zoneEnergy = this._fitZones(zones, session?.energy_kwh);
    const zoneRows = zones
      .map((z, i) => {
        const pct = Math.round((z.share || 0) * 100);
        const kwh = zoneEnergy[i];
        const avg = z.seconds > 0 ? (kwh * 3.6e6) / z.seconds : null;
        const tip = `Zone ${z.zone}: ${this._watts(z.from_w)}–${this._watts(z.to_w)}`
          + (avg != null ? ` · ${this._t("avg")} ${this._watts(avg)}` : "")
          + ` · ${this._num(kwh, 2)} kWh · ${this._dur(z.seconds)} (${pct} %)`;
        return `
          <div class="zrow" title="${esc(tip)}">
            <div class="zlabel"><span class="zname"><span class="key" style="background:${colors[i]}"></span>Z${z.zone}</span>
              <span class="zrange">${esc(this._num(z.from_w, 0))}–${esc(this._num(z.to_w, 0))} W</span></div>
            <div class="track"><div class="bar" style="width:${Math.max(pct, z.seconds > 0 ? 1 : 0)}%;background:${colors[i]}"></div></div>
            <div class="zval"><span>${esc(this._dur(z.seconds))}</span><span class="pct">${pct} %</span></div>
          </div>`;
      })
      .join("");

    this.shadowRoot.innerHTML = `
      <style>
        :host { --as-accent: var(--state-active-color, var(--primary-color)); }
        ha-card { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
        .head { display: flex; align-items: center; gap: 14px; }
        .art { width: 56px; height: 56px; flex: none; color: var(--secondary-text-color); }
        .art.on { color: var(--as-accent); }
        svg { width: 100%; height: 100%; fill: none; stroke: currentColor; stroke-width: 2.4;
              stroke-linecap: round; stroke-linejoin: round; overflow: visible; }
        svg .fill { fill: currentColor; stroke: none; }
        svg .soft { opacity: .45; }
        svg .hot, svg .steam, svg .drops { opacity: 0; }
        .on svg .hot { opacity: 1; animation: glow 2s ease-in-out infinite; }
        .on svg .steam { opacity: .8; animation: rise 2.4s ease-in-out infinite; }
        .on svg .drops { opacity: 1; animation: fall 1.2s linear infinite; }
        .on svg .ring { stroke-width: 3.2; }
        .on svg .head { animation: travel 2.6s ease-in-out infinite alternate; }
        @keyframes travel { from { transform: translateX(-9px); } to { transform: translateX(9px); } }
        .on svg .spin { transform-origin: 32px 37px; animation: spin 2.5s linear infinite; }
        @keyframes glow { 50% { opacity: .35; } }
        @keyframes rise { 0% { transform: translateY(3px); opacity: 0; } 40% { opacity: .8; } 100% { transform: translateY(-3px); opacity: 0; } }
        @keyframes fall { 0% { transform: translateY(-2px); opacity: 0; } 30% { opacity: 1; } 100% { transform: translateY(8px); opacity: 0; } }
        @keyframes spin { to { transform: rotate(360deg); } }
        @media (prefers-reduced-motion: reduce) { svg * { animation: none !important; } }
        .title { flex: 1; min-width: 0; }
        .name { font-size: 1.15em; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .status { color: var(--secondary-text-color); font-size: .9em; margin-top: 2px; }
        .power { text-align: right; white-space: nowrap; }
        .power .v { font-size: 1.6em; font-weight: 500; font-variant-numeric: tabular-nums; }
        .power .u { color: var(--secondary-text-color); margin-left: 3px; }
        .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
        .tile { background: var(--secondary-background-color); border-radius: 10px; padding: 8px 10px; min-width: 0; }
        .tile .l { color: var(--secondary-text-color); font-size: .78em; }
        .tile .v { font-weight: 500; font-variant-numeric: tabular-nums; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .section { display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }
        .section .h { font-weight: 500; }
        .section .s { color: var(--secondary-text-color); font-size: .85em; text-align: right; }
        .zones { display: flex; flex-direction: column; gap: 8px; }
        .zrow { display: grid; grid-template-columns: minmax(96px, auto) 1fr auto; align-items: center; gap: 10px; }
        .zlabel { display: flex; flex-direction: column; line-height: 1.2; }
        .zname { display: flex; align-items: center; gap: 6px; font-weight: 500; }
        .key { width: 10px; height: 10px; border-radius: 3px; flex: none; }
        .zrange { color: var(--secondary-text-color); font-size: .8em; font-variant-numeric: tabular-nums; }
        .track { height: 10px; border-radius: 4px; background: var(--divider-color); overflow: hidden; }
        .bar { height: 100%; border-radius: 0 4px 4px 0; transition: width .4s ease; }
        .zval { display: flex; flex-direction: column; align-items: flex-end; line-height: 1.2; font-variant-numeric: tabular-nums; white-space: nowrap; }
        .zval .pct { color: var(--secondary-text-color); font-size: .8em; }
        [data-entity] { cursor: pointer; border-radius: 8px; outline: none; }
        [data-entity]:focus-visible { box-shadow: 0 0 0 2px var(--primary-color); }
        .tile[data-entity]:hover { background: var(--divider-color); }
        .title[data-entity]:hover .name, .power[data-entity]:hover .v, .h[data-entity]:hover { text-decoration: underline; text-underline-offset: 3px; }
        .zones[data-entity]:hover .track { filter: brightness(1.08); }
        .note, .empty { color: var(--secondary-text-color); font-size: .8em; }
        @media (max-width: 420px) { .tiles { grid-template-columns: repeat(2, 1fr); } }
      </style>
      <ha-card>
        <div class="head">
          <div class="art ${running ? "on" : ""}" ${this._tap(cfg.entity)}><svg viewBox="0 0 64 64" aria-hidden="true">${ART[type]}</svg></div>
          <div class="title" ${this._tap(cfg.entity)}>
            <div class="name">${esc(name)}</div>
            <div class="status">${esc(status)}</div>
          </div>
          ${power != null ? `<div class="power" ${this._tap(a.power_entity)}><span class="v">${esc(this._num(power, 0))}</span><span class="u">W</span></div>` : ""}
        </div>
        ${isLast ? `<div class="section"><span class="h" ${this._tap(calendar)}>${esc(this._t("last"))}</span></div>` : ""}
        ${tiles ? `<div class="tiles">${tiles.map(([l, v, id]) => `<div class="tile" ${this._tap(id)}><div class="l">${esc(l)}</div><div class="v">${esc(v)}</div></div>`).join("")}</div>` : `<div class="empty">${esc(this._t("noSessions"))}</div>`}
        ${zones.length ? `
          <div class="section">
            <span class="h">${esc(this._t("zones"))}</span>
            <span class="s">${esc(this._t("ofPeak").replace("{peak}", this._watts(session.peak_power_w || 0)))}</span>
          </div>
          <div class="zones" ${this._tap(a.power_entity)}>${zoneRows}</div>
          <div class="note">${esc(this._t("pauseNote"))}</div>` : ""}
      </ha-card>`;
  }
}

if (!customElements.get("appliance-session-card")) {
  customElements.define("appliance-session-card", ApplianceSessionCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "appliance-session-card",
    name: "Appliance Session",
    description: "Running session, cost and power zones of an Appliance Sessions appliance",
    preview: true,
    documentationURL: "https://github.com/haladam/ha-appliance-sessions",
  });
  console.info(`%c APPLIANCE-SESSION-CARD %c ${CARD_VERSION} `, "color:#fff;background:#1b64be", "color:#1b64be");
}
