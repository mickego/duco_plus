/*!
 * Duco Plus – dashboard cards and sidebar panel
 * Cards:  duco-plus-control-card, duco-plus-status-card, duco-plus-air-card,
 *         duco-plus-climate-card, duco-plus-filter-card, duco-plus-rooms-card,
 *         duco-plus-mini-card
 * Panel:  duco-plus-panel
 * No build step, no external dependencies. Data comes from the integration's
 * websocket API (duco_plus/subscribe), so cards need no entity ids.
 */
(() => {
  if (window.__ducoPlusLoaded) return;
  window.__ducoPlusLoaded = true;

  /* ------------------------------------------------------------------ i18n */
  const I18N = {
    sv: {
      ventilation: "Ventilation", auto: "Automatik", low: "Låg", medium: "Medel", high: "Hög",
      away: "Borta", boost_for: "Boost (hög) i", cancel_boost: "Avbryt boost",
      boost_left: "Boost slutar om", state_left: "Läget slutar om", connected: "Ansluten",
      offline: "Ingen kontakt", filter: "Filter", days: "dagar", day: "dag",
      filter_soon: "Dags att byta filter", filter_ok: "Filtret är i gott skick",
      filter_unknown: "Den här modellen rapporterar ingen filtertid.",
      air: "Luftkvalitet", co2: "CO₂", humidity: "Luftfuktighet", temperature: "Temperatur",
      no_air: "Inga rumssensorer hittades.", climate: "Luftflöde & temperatur",
      outdoor: "Ute", supply: "Tilluft", extract: "Frånluft", exhaust: "Avluft",
      efficiency: "Verkningsgrad", no_temps: "Den här modellen rapporterar inga temperaturer.",
      rooms: "Rum & don", writes: "Ändringar kvar idag", writes_hint: "Aggregatet tillåter 200 ändringar per dygn.",
      waiting: "Väntar på data…", no_box: "Ingen Duco-enhet hittades. Lägg till integrationen Duco Plus.",
      problems: "Problem", none: "Inga", state: "Läge", wifi: "Wi-Fi", flow: "Flöde",
      min: "min", h: "h", settings: "Språk", error: "Kunde inte skicka kommandot",
      identify: "Blinka", nothing: "–", good: "Bra", ok: "Okej", poor: "Dålig", bad: "Mycket dålig",
      status: "Status", panel_title: "Ventilation", no_rooms: "Inga rum eller don att visa.",
    },
    en: {
      ventilation: "Ventilation", auto: "Auto", low: "Low", medium: "Medium", high: "High",
      away: "Away", boost_for: "Boost (high) for", cancel_boost: "Cancel boost",
      boost_left: "Boost ends in", state_left: "State ends in", connected: "Connected",
      offline: "No connection", filter: "Filter", days: "days", day: "day",
      filter_soon: "Time to change the filter", filter_ok: "Filter is in good shape",
      filter_unknown: "This model does not report filter time.",
      air: "Air quality", co2: "CO₂", humidity: "Humidity", temperature: "Temperature",
      no_air: "No room sensors found.", climate: "Airflow & temperature",
      outdoor: "Outdoor", supply: "Supply", extract: "Extract", exhaust: "Exhaust",
      efficiency: "Efficiency", no_temps: "This model does not report temperatures.",
      rooms: "Rooms & valves", writes: "Changes left today", writes_hint: "The box allows 200 changes per day.",
      waiting: "Waiting for data…", no_box: "No Duco device found. Add the Duco Plus integration.",
      problems: "Problems", none: "None", state: "State", wifi: "Wi-Fi", flow: "Flow",
      min: "min", h: "h", settings: "Language", error: "Could not send the command",
      identify: "Blink", nothing: "–", good: "Good", ok: "Fair", poor: "Poor", bad: "Very poor",
      status: "Status", panel_title: "Ventilation", no_rooms: "No rooms or valves to show.",
    },
  };

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const pickLang = (cfgLang, hass) => {
    const l = (cfgLang && cfgLang !== "auto" ? cfgLang : hass?.language || "en").toLowerCase();
    return l.startsWith("sv") ? "sv" : "en";
  };

  /* ----------------------------------------------------------------- store */
  // One websocket subscription shared by every card on the page.
  const Store = {
    boxes: [],
    ready: false,
    listeners: new Set(),
    unsub: null,
    starting: false,
    hass: null,
    add(fn, hass) {
      this.listeners.add(fn);
      if (hass) this.hass = hass;
      if (this.ready) fn();
      this.start();
    },
    remove(fn) {
      this.listeners.delete(fn);
      if (!this.listeners.size) this.stop();
    },
    async start() {
      if (this.unsub || this.starting || !this.hass?.connection) return;
      this.starting = true;
      try {
        const unsub = await this.hass.connection.subscribeMessage(
          (msg) => {
            this.boxes = msg.boxes || [];
            this.ready = true;
            this.listeners.forEach((f) => f());
          },
          { type: "duco_plus/subscribe" }
        );
        if (!this.listeners.size) unsub();
        else this.unsub = unsub;
      } catch (e) {
        console.warn("duco-plus: subscribe failed", e);
      } finally {
        this.starting = false;
      }
    },
    stop() {
      if (this.unsub) {
        try { this.unsub(); } catch (e) { /* connection already closed */ }
      }
      this.unsub = null;
      this.ready = false;
    },
    box(entryId) {
      if (entryId) return this.boxes.find((b) => b.entry_id === entryId) || null;
      return this.boxes[0] || null;
    },
  };

  /* --------------------------------------------------------------- helpers */
  const fmtDur = (sec, t) => {
    sec = Math.max(0, Math.round(sec));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    if (h) return `${h} ${t.h} ${String(m).padStart(2, "0")} ${t.min}`;
    return `${m}:${String(s).padStart(2, "0")}`;
  };
  const num = (v, d = 0) => (v === null || v === undefined ? "–" : Number(v).toFixed(d));
  const levelKey = (node) => {
    if (!node || !node.state) return null;
    if (node.auto) return "auto";
    if (node.state === "EMPT") return "away";
    const m = /^(?:MAN|CNT)([1-3])/.exec(node.state);
    return m ? ["low", "medium", "high"][Number(m[1]) - 1] : null;
  };
  const nowSec = () => Date.now() / 1000;
  const lbl = (t, k) => (k === "auto" ? "Auto" : t[k]);

  const CSS = `
    :host { display:block; --dp-accent: var(--duco-accent, var(--primary-color, #03a9f4));
      --dp-ok:#2eb872; --dp-warn:#f5a623; --dp-bad:#e5484d; --dp-muted: var(--secondary-text-color,#7a869a);
      --dp-surface: var(--secondary-background-color, rgba(127,127,127,.12)); }
    ha-card { overflow:hidden; height:100%; box-sizing:border-box; }
    .pad { padding:16px; }
    .hd { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:12px; }
    .hd h2 { margin:0; font-size:1.05rem; font-weight:600; color:var(--primary-text-color); }
    .sub { color:var(--dp-muted); font-size:.82rem; }
    .dot { display:inline-block; width:8px; height:8px; border-radius:50%; background:var(--dp-ok); margin-right:6px; }
    .dot.off { background:var(--dp-bad); }
    .center { text-align:center; }
    .seg { display:flex; gap:6px; flex-wrap:wrap; }
    .seg button, .chipbtn { flex:1 1 0; min-width:62px; border:1px solid var(--divider-color,#ccc); background:var(--dp-surface);
      color:var(--primary-text-color); border-radius:12px; padding:11px 8px; font:inherit; font-size:.9rem; cursor:pointer;
      transition:background .15s, transform .1s, border-color .15s; }
    .seg button:hover, .chipbtn:hover { border-color:var(--dp-accent); }
    .seg button:active, .chipbtn:active { transform:scale(.97); }
    .seg button.on { background:var(--dp-accent); border-color:var(--dp-accent); color:var(--text-primary-color,#fff); font-weight:600; }
    .seg button.busy { opacity:.55; pointer-events:none; }
    .seg.small button { padding:8px 6px; font-size:.82rem; border-radius:10px; }
    .row { display:flex; align-items:center; gap:10px; }
    .label { color:var(--dp-muted); font-size:.8rem; margin:14px 0 6px; }
    .big { font-size:2.1rem; font-weight:700; line-height:1; color:var(--primary-text-color); }
    .unit { font-size:.9rem; font-weight:400; color:var(--dp-muted); margin-left:2px; }
    .empty { color:var(--dp-muted); padding:18px 6px; text-align:center; font-size:.9rem; }
    .chips { display:flex; flex-wrap:wrap; gap:8px; }
    .chip { display:flex; flex-direction:column; gap:2px; padding:10px 14px; border-radius:14px; background:var(--dp-surface); min-width:84px; flex:1 1 84px; }
    .chip .k { font-size:.72rem; color:var(--dp-muted); text-transform:uppercase; letter-spacing:.04em; }
    .chip .v { font-size:1.15rem; font-weight:600; color:var(--primary-text-color); }
    .chip.warn .v { color:var(--dp-warn); } .chip.bad .v { color:var(--dp-bad); } .chip.ok .v { color:var(--dp-ok); }
    .bar { position:relative; height:10px; border-radius:6px; background:var(--dp-surface); overflow:hidden; }
    .bar > i { position:absolute; left:0; top:0; bottom:0; border-radius:6px; background:var(--dp-accent); transition:width .5s; }
    .scale { position:relative; height:10px; border-radius:6px; margin:8px 0 4px; }
    .scale b { position:absolute; top:-4px; width:4px; height:18px; border-radius:2px; background:var(--primary-text-color); box-shadow:0 0 0 2px var(--card-background-color,#fff); transition:left .5s; }
    .grid2 { display:grid; grid-template-columns:1fr 1fr; gap:12px 16px; }
    select { width:100%; padding:8px; border-radius:10px; border:1px solid var(--divider-color,#ccc); background:var(--dp-surface); color:var(--primary-text-color); font:inherit; }
    .rotor { transform-origin:100px 100px; animation:dp-spin 2s linear infinite; }
    @keyframes dp-spin { to { transform:rotate(360deg); } }
    @media (prefers-reduced-motion: reduce) { .rotor { animation:none !important; } }
    .note { color:var(--dp-muted); font-size:.75rem; margin-top:10px; }
    .warnbox { margin-top:10px; padding:8px 12px; border-radius:10px; background:color-mix(in srgb, var(--dp-warn) 18%, transparent); color:var(--primary-text-color); font-size:.85rem; }
  `;

  /* ----------------------------------------------------------------- base */
  class DucoBase extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._cfg = {};
      this._hass = null;
      this._sig = null;
      this._onData = () => this._render();
      this._timer = null;
      this._busy = null;
    }
    setConfig(cfg) {
      this._cfg = { ...(cfg || {}) };
      this._sig = null;
      this._render();
    }
    set hass(h) {
      const first = !this._hass;
      this._hass = h;
      if (first && this.isConnected) Store.add(this._onData, h);
      else if (Store.hass !== h) Store.hass = h;
      if (this._langKey !== (this._cfg.language || "") + (h?.language || "")) {
        this._langKey = (this._cfg.language || "") + (h?.language || "");
        this._sig = null;
        this._render();
      }
    }
    get hass() { return this._hass; }
    connectedCallback() {
      if (this._hass) Store.add(this._onData, this._hass);
      this._timer = setInterval(() => this._tick(), 1000);
    }
    disconnectedCallback() {
      Store.remove(this._onData);
      clearInterval(this._timer);
    }
    get t() { return I18N[pickLang(this._cfg.language, this._hass)]; }
    get box() { return Store.box(this._cfg.entry_id); }
    getCardSize() { return 4; }
    getGridOptions() { return { columns: 12, rows: "auto", min_columns: 6 }; }

    /** Subclasses return {sig, html}. Re-render only when the signature changes. */
    view() { return { sig: "", html: "" }; }
    _render() {
      const lang = pickLang(this._cfg.language, this._hass);
      const b = this.box;
      let v;
      if (!Store.ready) v = { sig: "wait", html: `<div class="empty">${this.t.waiting}</div>` };
      else if (!b) v = { sig: "nobox", html: `<div class="empty">${this.t.no_box}</div>` };
      else v = this.view(b, this.t);
      const hide = !!(v.empty && this._cfg.hide_if_empty);
      this.style.display = hide ? "none" : "";
      const sig = lang + "|" + v.sig + "|" + (this._busy || "") + "|" + hide;
      if (sig === this._sig) return;
      this._sig = sig;
      this.shadowRoot.innerHTML = `<style>${CSS}${this.extraCss || ""}</style><ha-card>${v.html}</ha-card>`;
      this._bind();
      this._tick();
    }
    _bind() {
      this.shadowRoot.querySelectorAll("[data-act]").forEach((el) => {
        el.addEventListener("click", (ev) => {
          ev.stopPropagation();
          this._act(el.dataset);
        });
      });
      this.shadowRoot.querySelectorAll("select[data-node]").forEach((el) => {
        el.addEventListener("change", () => this._call("set_state", { state: el.value, node_id: Number(el.dataset.node) }));
      });
    }
    async _act(d) {
      if (d.act === "level") await this._call("set_level", { level: d.level, ...(d.minutes ? { minutes: Number(d.minutes) } : {}) }, d.level + (d.minutes || ""));
      else if (d.act === "cancel") await this._call("cancel_boost", {}, "cancel");
    }
    async _call(service, data, busyKey) {
      const b = this.box;
      if (!b || !this._hass) return;
      this._busy = busyKey || service;
      this._sig = null; this._render();
      try {
        await this._hass.callService("duco_plus", service, { config_entry_id: b.entry_id, ...data });
      } catch (e) {
        this.dispatchEvent(new CustomEvent("hass-notification", {
          detail: { message: `${this.t.error}: ${e?.message || e}` }, bubbles: true, composed: true,
        }));
      } finally {
        this._busy = null;
        this._sig = null; this._render();
      }
    }
    /** Update live countdowns without a re-render. */
    _tick() {
      const t = this.t;
      this.shadowRoot.querySelectorAll("[data-end]").forEach((el) => {
        const left = Number(el.dataset.end) - nowSec();
        el.textContent = left > 0 ? fmtDur(left, t) : "–";
      });
    }
    static get tag() { return ""; }
  }

  /* -------------------------------------------------------------- fan icon */
  const fanSvg = (level, size = 150) => {
    const lv = level ?? 0;
    const dur = lv > 0 ? (3.4 - (lv / 100) * 2.9).toFixed(2) : 0;
    const R = 88, C = 2 * Math.PI * R;
    const dash = (Math.max(0, Math.min(100, lv)) / 100) * C;
    const blade = "M100 100 C 92 70, 96 38, 118 30 C 132 42, 128 76, 100 100 Z";
    return `
    <svg viewBox="0 0 200 200" width="${size}" height="${size}" role="img" aria-label="${lv}%">
      <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stop-color="var(--dp-accent)"/><stop offset="1" stop-color="var(--dp-accent)" stop-opacity=".55"/></linearGradient></defs>
      <circle cx="100" cy="100" r="${R}" fill="none" stroke="var(--dp-surface)" stroke-width="12"/>
      <circle cx="100" cy="100" r="${R}" fill="none" stroke="url(#g)" stroke-width="12" stroke-linecap="round"
        stroke-dasharray="${dash.toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 100 100)" style="transition:stroke-dasharray .6s"/>
      <g class="rotor" style="${dur ? `animation-duration:${dur}s` : "animation:none"}" fill="var(--dp-accent)" opacity=".92">
        <path d="${blade}"/><path d="${blade}" transform="rotate(120 100 100)"/><path d="${blade}" transform="rotate(240 100 100)"/>
        <circle cx="100" cy="100" r="9" fill="var(--card-background-color,#fff)" stroke="var(--dp-accent)" stroke-width="3"/>
      </g>
    </svg>`;
  };

  /* ----------------------------------------------------------- control card */
  class ControlCard extends DucoBase {
    view(b, t) {
      const box = b.box;
      if (!box) return { sig: "nobox2", html: `<div class="empty">${t.no_box}</div>` };
      const cur = levelKey(box);
      const boostMin = this._cfg.boost_minutes || [15, 30, 60, 120];
      const showAway = this._cfg.show_away !== false && (box.options || []).includes("EMPT");
      const lv = box.level ?? 0;
      const boost = box.boost;
      const endTs = boost ? boost.end : box.end && box.end > 1e9 && !box.auto ? box.end : null;
      const sig = [b.connected, box.state, box.level, cur, !!boost, endTs, boostMin.join(), showAway, b.writes_remaining].join(",");
      const lvlBtn = (k) =>
        `<button class="${cur === k ? "on" : ""} ${this._busy === k ? "busy" : ""}" data-act="level" data-level="${k}">${lbl(t, k)}</button>`;
      const lowWrites = b.writes_remaining !== null && b.writes_remaining < 20;
      const html = `
        <div class="pad">
          <div class="hd"><h2>${esc(this._cfg.title || t.ventilation)}</h2>
            <span class="sub"><span class="dot ${b.connected ? "" : "off"}"></span>${b.connected ? t.connected : t.offline}</span></div>
          <div class="center">
            ${fanSvg(lv, this._cfg.size || 160)}
            <div class="big" style="margin-top:-4px">${box.level === null ? "–" : lv}<span class="unit">%</span></div>
            <div class="sub" style="margin-top:6px">${esc(b.model)} · ${t.state}: <b>${esc(box.state || "–")}</b></div>
            ${endTs ? `<div class="sub" style="margin-top:2px">${boost ? t.boost_left : t.state_left} <b data-end="${endTs}"></b></div>` : ""}
          </div>
          <div class="label">${t.flow}</div>
          <div class="seg">${lvlBtn("auto")}${lvlBtn("low")}${lvlBtn("medium")}${lvlBtn("high")}${showAway ? lvlBtn("away") : ""}</div>
          ${this._cfg.show_boost === false ? "" : `
          <div class="label">${t.boost_for}</div>
          <div class="seg small">
            ${boostMin.map((m) => `<button class="${this._busy === "high" + m ? "busy" : ""}" data-act="level" data-level="high" data-minutes="${m}">${m >= 60 && m % 60 === 0 ? m / 60 + " " + t.h : m + " " + t.min}</button>`).join("")}
            ${boost ? `<button class="on" data-act="cancel">${t.cancel_boost}</button>` : ""}
          </div>`}
          ${lowWrites ? `<div class="warnbox">${t.writes}: <b>${b.writes_remaining}</b> – ${t.writes_hint}</div>` : ""}
        </div>`;
      return { sig, html };
    }
  }

  /* ------------------------------------------------------------ status card */
  class StatusCard extends DucoBase {
    view(b, t) {
      const box = b.box || {};
      const probs = Object.entries(b.diagnostics || {}).filter(([, s]) => s === "error").map(([k]) => k);
      const co2 = Math.max(...b.sensors.map((s) => s.co2 ?? -1), -1);
      const rh = Math.max(...b.sensors.map((s) => s.rh ?? -1), -1);
      const chips = [];
      chips.push(["state", t.state, esc(box.state || "–"), ""]);
      chips.push(["flow", t.flow, box.level === null || box.level === undefined ? "–" : box.level + " %", ""]);
      if (b.filter_days !== null && b.filter_days !== undefined)
        chips.push(["filter", t.filter, b.filter_days + " " + t.days, b.filter_days <= b.filter_warn_days ? "warn" : "ok"]);
      if (co2 >= 0) chips.push(["co2", t.co2, Math.round(co2) + " ppm", co2 > 1200 ? "bad" : co2 > 900 ? "warn" : "ok"]);
      if (rh >= 0) chips.push(["rh", t.humidity, Math.round(rh) + " %", rh > 70 ? "warn" : ""]);
      if (b.rssi !== null && b.rssi !== undefined) chips.push(["wifi", t.wifi, b.rssi + " dBm", ""]);
      chips.push(["prob", t.problems, probs.length ? esc(probs.join(", ")) : t.none, probs.length ? "bad" : "ok"]);
      const sig = JSON.stringify(chips) + b.connected;
      return {
        sig,
        html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.status)}</h2>
          <span class="sub"><span class="dot ${b.connected ? "" : "off"}"></span>${b.connected ? t.connected : t.offline}</span></div>
          <div class="chips">${chips.map(([, k, v, c]) => `<div class="chip ${c}"><span class="k">${k}</span><span class="v">${v}</span></div>`).join("")}</div></div>`,
      };
    }
    getCardSize() { return 2; }
  }

  /* -------------------------------------------------------------- air card */
  const co2Class = (v) => (v < 800 ? ["good", "var(--dp-ok)"] : v < 1000 ? ["ok", "#9bd04a"] : v < 1400 ? ["poor", "var(--dp-warn)"] : ["bad", "var(--dp-bad)"]);
  const rhClass = (v) => (v >= 30 && v <= 60 ? ["good", "var(--dp-ok)"] : v >= 25 && v <= 70 ? ["ok", "#9bd04a"] : ["poor", "var(--dp-warn)"]);
  const scaleBar = (v, min, max, stops) => {
    const pos = Math.max(0, Math.min(100, ((v - min) / (max - min)) * 100));
    return `<div class="scale" style="background:linear-gradient(90deg,${stops})"><b style="left:calc(${pos}% - 2px)"></b></div>`;
  };
  class AirCard extends DucoBase {
    view(b, t) {
      const rooms = b.sensors.filter((s) => s.co2 != null || s.rh != null);
      const sig = JSON.stringify(rooms);
      const body = rooms.length
        ? rooms.map((s) => {
            let h = `<div style="margin-bottom:14px"><div class="row" style="justify-content:space-between"><b>${esc(s.name)}</b>
              <span class="sub">${s.temp != null ? num(s.temp, 1) + " °C" : ""}</span></div>`;
            if (s.co2 != null) {
              const [k, col] = co2Class(s.co2);
              h += `<div class="row" style="justify-content:space-between;margin-top:6px"><span class="sub">${t.co2}</span><span><b style="color:${col}">${Math.round(s.co2)}</b> <span class="sub">ppm · ${t[k]}</span></span></div>
                ${scaleBar(s.co2, 400, 1800, "#2eb872 0%,#2eb872 28%,#9bd04a 43%,#f5a623 65%,#e5484d 100%")}`;
            }
            if (s.rh != null) {
              const [k, col] = rhClass(s.rh);
              h += `<div class="row" style="justify-content:space-between;margin-top:6px"><span class="sub">${t.humidity}</span><span><b style="color:${col}">${Math.round(s.rh)}</b> <span class="sub">% · ${t[k]}</span></span></div>
                ${scaleBar(s.rh, 10, 90, "#f5a623 0%,#9bd04a 25%,#2eb872 35%,#2eb872 62%,#9bd04a 72%,#f5a623 100%")}`;
            }
            return h + "</div>";
          }).join("")
        : `<div class="empty">${t.no_air}</div>`;
      return { sig, empty: !rooms.length, html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.air)}</h2></div>${body}</div>` };
    }
  }

  /* ----------------------------------------------------------- climate card */
  class ClimateCard extends DucoBase {
    view(b, t) {
      const tp = b.temps;
      const sig = JSON.stringify(tp);
      if (!tp)
        return { sig, empty: true, html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.climate)}</h2></div><div class="empty">${t.no_temps}</div></div>` };
      const v = (x) => (x == null ? "–" : x.toFixed(1) + "°");
      const svg = `
      <svg viewBox="0 0 320 150" width="100%" role="img">
        <defs><marker id="ar" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="var(--dp-accent)"/></marker></defs>
        <rect x="20" y="8" width="280" height="134" rx="14" fill="var(--dp-surface)"/>
        <rect x="118" y="30" width="84" height="90" rx="10" fill="none" stroke="var(--dp-accent)" stroke-width="2" stroke-dasharray="5 4"/>
        <path d="M130 45 L190 105 M190 45 L130 105" stroke="var(--dp-accent)" stroke-width="2" opacity=".18"/>
        ${tp.efficiency == null ? "" : `<rect x="128" y="58" width="64" height="46" rx="10" fill="var(--card-background-color,#fff)" opacity=".92"/>`}
        <line x1="34" y1="45" x2="112" y2="45" stroke="var(--dp-accent)" stroke-width="3" marker-end="url(#ar)"/>
        <line x1="208" y1="45" x2="286" y2="45" stroke="var(--dp-accent)" stroke-width="3" marker-end="url(#ar)"/>
        <line x1="286" y1="105" x2="208" y2="105" stroke="#e5884d" stroke-width="3" marker-end="url(#ar)"/>
        <line x1="112" y1="105" x2="34" y2="105" stroke="#e5884d" stroke-width="3" marker-end="url(#ar)"/>
        <g font-size="11" fill="var(--secondary-text-color)" text-anchor="middle">
          <text x="73" y="30">${t.outdoor}</text><text x="247" y="30">${t.supply}</text>
          <text x="247" y="124">${t.extract}</text><text x="73" y="124">${t.exhaust}</text></g>
        <g font-size="16" font-weight="700" fill="var(--primary-text-color)" text-anchor="middle">
          <text x="73" y="66">${v(tp.outdoor)}</text><text x="247" y="66">${v(tp.supply)}</text>
          <text x="247" y="92">${v(tp.extract)}</text><text x="73" y="92">${v(tp.exhaust)}</text></g>
        <text x="160" y="80" text-anchor="middle" font-size="22" font-weight="700" fill="var(--dp-accent)">${tp.efficiency == null ? "" : Math.round(tp.efficiency) + "%"}</text>
        <text x="160" y="96" text-anchor="middle" font-size="9" fill="var(--secondary-text-color)">${tp.efficiency == null ? "" : t.efficiency}</text>
      </svg>`;
      return { sig, html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.climate)}</h2></div>${svg}</div>` };
    }
    getCardSize() { return 3; }
  }

  /* ----------------------------------------------------------- filter card */
  class FilterCard extends DucoBase {
    view(b, t) {
      const d = b.filter_days;
      const total = this._cfg.total_days || 180;
      const sig = [d, b.filter_warn_days, total].join();
      if (d == null)
        return { sig, empty: true, html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.filter)}</h2></div><div class="empty">${t.filter_unknown}</div></div>` };
      const soon = d <= b.filter_warn_days;
      const pct = Math.max(0, Math.min(100, (d / total) * 100));
      return {
        sig,
        html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.filter)}</h2></div>
          <div class="row" style="align-items:baseline"><span class="big" style="color:${soon ? "var(--dp-warn)" : "var(--primary-text-color)"}">${d}</span><span class="unit">${d === 1 ? t.day : t.days}</span></div>
          <div class="bar" style="margin:12px 0 8px"><i style="width:${pct}%;background:${soon ? "var(--dp-warn)" : "var(--dp-ok)"}"></i></div>
          <div class="sub">${soon ? t.filter_soon : t.filter_ok}</div></div>`,
      };
    }
    getCardSize() { return 2; }
  }

  /* ------------------------------------------------------------ rooms card */
  class RoomsCard extends DucoBase {
    view(b, t) {
      const nodes = b.nodes;
      const sig = JSON.stringify(nodes.map((n) => [n.node_id, n.state, n.level, n.options]));
      const body = nodes.length
        ? nodes.map((n) => `<div style="margin-bottom:14px"><div class="row" style="justify-content:space-between"><b>${esc(n.name)}</b><span class="sub">${esc(n.type)} · ${n.level == null ? "" : n.level + " %"}</span></div>
            ${n.level != null ? `<div class="bar" style="margin:6px 0"><i style="width:${n.level}%"></i></div>` : ""}
            ${n.options.length ? `<select data-node="${n.node_id}">${n.options.map((o) => `<option value="${esc(o)}" ${o === n.state ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>` : ""}</div>`).join("")
        : `<div class="empty">${t.no_rooms}</div>`;
      return { sig, empty: !nodes.length, html: `<div class="pad"><div class="hd"><h2>${esc(this._cfg.title || t.rooms)}</h2></div>${body}</div>` };
    }
  }

  /* ------------------------------------------------------------- mini card */
  class MiniCard extends DucoBase {
    view(b, t) {
      const box = b.box;
      if (!box) return { sig: "n", html: `<div class="empty">${t.no_box}</div>` };
      const cur = levelKey(box);
      const sig = [box.state, box.level, cur, !!box.boost, this._busy, b.connected].join();
      const btn = (k) => `<button class="${cur === k ? "on" : ""} ${this._busy === k ? "busy" : ""}" data-act="level" data-level="${k}">${lbl(t, k)}</button>`;
      return {
        sig,
        html: `<div class="pad" style="padding:12px 14px"><div class="row">
          <div style="flex:0 0 auto">${fanSvg(box.level ?? 0, 56)}</div>
          <div style="flex:1;min-width:0"><div class="big" style="font-size:1.5rem">${box.level ?? "–"}<span class="unit">%</span></div>
          <div class="sub">${esc(this._cfg.title || t.ventilation)} · ${cur ? t[cur] : esc(box.state || "")}${box.boost ? ` · <b data-end="${box.boost.end}"></b>` : ""}</div></div></div>
          <div class="seg small" style="margin-top:10px">${btn("auto")}${btn("low")}${btn("medium")}${btn("high")}</div></div>`,
      };
    }
    getCardSize() { return 2; }
  }

  /* ---------------------------------------------------------------- panel */
  class DucoPanel extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._cards = [];
      this._lang = "auto";
      try { this._lang = localStorage.getItem("duco_plus_lang") || "auto"; } catch (e) { /* storage blocked */ }
      this._built = false;
    }
    set hass(h) {
      this._hass = h;
      if (!this._built) this._build();
      this._cards.forEach((c) => (c.hass = h));
      if (this._menu) this._menu.hass = h;
    }
    set narrow(n) { this._narrow = n; if (this._menu) this._menu.narrow = n; }
    set panel(p) { this._panel = p; }
    set route(r) { this._route = r; }
    get t() { return I18N[pickLang(this._lang, this._hass)]; }
    _build() {
      this._built = true;
      const h = { hide_if_empty: true };
      const cards = [
        ["duco-plus-control-card", {}], ["duco-plus-status-card", {}], ["duco-plus-air-card", h],
        ["duco-plus-climate-card", h], ["duco-plus-filter-card", h], ["duco-plus-rooms-card", h],
      ];
      this.shadowRoot.innerHTML = `
        <style>
          :host { display:block; background:var(--primary-background-color); min-height:100vh; color:var(--primary-text-color); }
          header { display:flex; align-items:center; gap:8px; height:56px; padding:0 12px; background:var(--app-header-background-color, var(--primary-color)); color:var(--app-header-text-color,#fff); position:sticky; top:0; z-index:5; }
          header h1 { font-size:1.25rem; font-weight:500; margin:0; flex:1; }
          header button { background:rgba(255,255,255,.18); color:inherit; border:0; border-radius:16px; padding:6px 12px; cursor:pointer; font:inherit; font-size:.85rem; }
          main { padding:16px; display:grid; gap:16px; grid-template-columns:repeat(auto-fill,minmax(320px,1fr)); max-width:1400px; margin:0 auto; }
          main > * { min-width:0; }
          .wide { grid-column:1 / -1; }
          @media (max-width:420px) { main { padding:8px; gap:10px; grid-template-columns:1fr; } }
        </style>
        <header><span id="menu"></span><h1></h1><button id="lang"></button></header>
        <main></main>`;
      const menu = document.createElement("ha-menu-button");
      menu.hass = this._hass; menu.narrow = this._narrow;
      this.shadowRoot.getElementById("menu").appendChild(menu);
      this._menu = menu;
      const main = this.shadowRoot.querySelector("main");
      cards.forEach(([tag, cfg], i) => {
        const el = document.createElement(tag);
        el.setConfig({ ...cfg, language: this._lang });
        if (i === 1) el.classList.add("wide");
        main.appendChild(el);
        this._cards.push(el);
      });
      this.shadowRoot.getElementById("lang").addEventListener("click", () => {
        const order = ["auto", "sv", "en"];
        this._lang = order[(order.indexOf(this._lang) + 1) % order.length];
        try { localStorage.setItem("duco_plus_lang", this._lang); } catch (e) { /* ignore */ }
        this._cards.forEach((c) => c.setConfig({ ...c._cfg, language: this._lang }));
        this._labels();
      });
      this._labels();
    }
    _labels() {
      const t = this.t;
      this.shadowRoot.querySelector("h1").textContent = t.panel_title;
      this.shadowRoot.getElementById("lang").textContent = `${t.settings}: ${this._lang === "auto" ? "Auto" : this._lang.toUpperCase()}`;
    }
  }

  /* ------------------------------------------------------------- register */
  const defs = [
    ["duco-plus-control-card", ControlCard, "Duco – Control", "Fan, speed buttons and timed boost."],
    ["duco-plus-status-card", StatusCard, "Duco – Status", "Compact status chips."],
    ["duco-plus-air-card", AirCard, "Duco – Air quality", "CO₂ and humidity per room."],
    ["duco-plus-climate-card", ClimateCard, "Duco – Airflow", "Temperatures and heat recovery efficiency."],
    ["duco-plus-filter-card", FilterCard, "Duco – Filter", "Days left on the filter."],
    ["duco-plus-rooms-card", RoomsCard, "Duco – Rooms", "Per-room valves and state selector."],
    ["duco-plus-mini-card", MiniCard, "Duco – Mini", "Small tile for tablets and wall panels."],
  ];
  window.customCards = window.customCards || [];
  for (const [tag, cls, name, description] of defs) {
    if (!customElements.get(tag)) customElements.define(tag, cls);
    window.customCards.push({ type: tag, name, description, preview: false });
    cls.getStubConfig = () => ({});
  }
  if (!customElements.get("duco-plus-panel")) customElements.define("duco-plus-panel", DucoPanel);
  console.info("%c DUCO-PLUS %c cards loaded", "background:#03a9f4;color:#fff;border-radius:3px 0 0 3px;padding:2px 4px", "padding:2px 4px");
})();
