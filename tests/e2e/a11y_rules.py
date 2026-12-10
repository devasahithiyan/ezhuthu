"""Round 53, K11: in-house accessibility rules, evaluated inside the page (no axe, nothing downloaded).

    violations = run_rules(page, live=["#toast"])        # a list of readable strings, empty when the page is clean

The rules (the same set for every page; a page that has none of a thing passes that rule):
  names          every visible input, select, textarea, button, link, summary and role=button/link/tab has an
                 accessible name (aria-labelledby, aria-label, an associated label, its own text, alt, value,
                 title or placeholder);
  ids            ids are unique; aria-labelledby, aria-describedby and aria-controls point at ids that exist;
  headings       exactly one visible h1, and the visible heading levels never jump down by more than one (h1 to h3);
  tabs           every role=tab controls a role=tabpanel that it labels; one tab per tablist is selected, only
                 the selected one is in the Tab order, and only its panel is shown;
  live           each element in `live` is (or is inside) a role=alert/status/log region or an aria-live one;
  lang           Tamil letters sit in an element whose nearest lang is ta;
  tabindex       no positive tabindex;
  contrast       text colour against its background (computed styles) is at least 4.5:1 (3:1 for large text),
                 for the first 60 text-bearing elements that have a plain background.
The student page is exam path: its results are reported, never fixed from here."""

RULES_JS = r"""
(opts) => {
  const out = [];
  const add = (rule, el, msg) => out.push(`${rule}: ${msg}${el ? "  <" + desc(el) + ">" : ""}`);
  const desc = (el) => {
    let s = el.tagName.toLowerCase();
    if (el.id) s += "#" + el.id;
    const c = (typeof el.className === "string" ? el.className : "").trim().split(/\s+/).filter(Boolean).slice(0, 2).join(".");
    if (c) s += "." + c;
    const l = el.getAttribute("aria-label") || (el.textContent || "").trim().slice(0, 24);
    return l ? s + " “" + l + "”" : s;
  };
  const shown = (el) => el.checkVisibility({ checkVisibilityCSS: true, visibilityProperty: true });
  const textOf = (el, seen = new Set()) => {
    if (seen.has(el)) return "";
    seen.add(el);
    let t = "";
    for (const n of el.childNodes) {
      if (n.nodeType === 3) t += n.textContent;
      else if (n.nodeType === 1) {
        if (n.getAttribute("aria-hidden") === "true") continue;
        const cs = getComputedStyle(n);
        if (cs.display === "none" || cs.visibility === "hidden") continue;
        if (n.tagName === "IMG") t += " " + (n.getAttribute("alt") || "");
        else if (n.tagName === "svg" || n.tagName === "SVG") t += " " + ((n.querySelector("title") || {}).textContent || "");
        else t += " " + (n.getAttribute("aria-label") || textOf(n, seen));
      }
    }
    return t.replace(/\s+/g, " ").trim();
  };
  const nameOf = (el) => {
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const t = by.split(/\s+/).map((i) => document.getElementById(i)).filter(Boolean).map((e) => textOf(e)).join(" ").trim();
      if (t) return t;
    }
    const al = (el.getAttribute("aria-label") || "").trim();
    if (al) return al;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") {
      if (tag === "INPUT" && ["button", "submit", "reset"].includes(el.type) && el.value) return el.value;
      if (tag === "INPUT" && el.type === "image" && el.alt) return el.alt;
      const labels = [...(el.labels || [])].map((l) => textOf(l)).join(" ").trim();
      if (labels) return labels;
      return (el.title || el.getAttribute("placeholder") || "").trim();
    }
    return (textOf(el) || el.title || "").trim();
  };

  // ---- names
  const sel = "input:not([type=hidden]), select, textarea, button, a[href], summary, [role=button], [role=link], [role=tab], [role=checkbox], [role=radio], [role=switch], [role=textbox], [role=combobox]";
  for (const el of document.querySelectorAll(sel)) {
    if (!shown(el)) continue;
    if (el.tagName === "INPUT" && el.type === "file" && !el.labels.length && !el.getAttribute("aria-label")) { add("names", el, "a file input without a label"); continue; }
    if (!nameOf(el)) add("names", el, "no accessible name");
  }

  // ---- ids
  const seenIds = new Map();
  for (const el of document.querySelectorAll("[id]")) seenIds.set(el.id, (seenIds.get(el.id) || 0) + 1);
  for (const [id, n] of seenIds) if (n > 1) add("ids", document.getElementById(id), `id “${id}” is used ${n} times`);
  for (const attr of ["aria-labelledby", "aria-describedby", "aria-controls"]) {
    for (const el of document.querySelectorAll(`[${attr}]`)) {
      for (const id of el.getAttribute(attr).split(/\s+/).filter(Boolean)) {
        if (!document.getElementById(id)) add("ids", el, `${attr} points at “${id}”, which does not exist`);
      }
    }
  }

  // ---- headings
  const heads = [...document.querySelectorAll("h1,h2,h3,h4,h5,h6,[role=heading]")].filter(shown)
    .map((h) => ({ el: h, level: h.getAttribute("aria-level") ? Number(h.getAttribute("aria-level")) : Number(h.tagName[1]) || 2 }));
  const h1s = heads.filter((h) => h.level === 1);
  if (h1s.length !== 1) add("headings", h1s[0] && h1s[0].el, `${h1s.length} visible h1 (there should be exactly one)`);
  let prev = 0;
  for (const h of heads) {
    if (h.level > prev + 1) add("headings", h.el, `h${h.level} follows ${prev ? "h" + prev : "no heading"} (a level was skipped)`);
    prev = h.level;
  }

  // ---- tabs
  for (const list of document.querySelectorAll("[role=tablist]")) {
    const tabs = [...list.querySelectorAll("[role=tab]")];
    if (!tabs.length) add("tabs", list, "a tablist without tabs");
    const selected = tabs.filter((t) => t.getAttribute("aria-selected") === "true");
    if (tabs.length && selected.length !== 1) add("tabs", list, `${selected.length} selected tabs (should be 1)`);
    for (const t of tabs) {
      const panel = document.getElementById(t.getAttribute("aria-controls") || "");
      if (!panel || panel.getAttribute("role") !== "tabpanel") { add("tabs", t, "does not control a role=tabpanel"); continue; }
      if (panel.getAttribute("aria-labelledby") !== t.id || !t.id) add("tabs", panel, "the panel is not labelled by its tab");
      const on = t.getAttribute("aria-selected") === "true";
      if (on && t.tabIndex < 0) add("tabs", t, "the selected tab is not in the Tab order");
      if (!on && t.tabIndex >= 0) add("tabs", t, "an unselected tab is in the Tab order (roving tabindex)");
      if (panel.hidden === on) add("tabs", panel, on ? "the selected tab's panel is hidden" : "an unselected tab's panel is shown");
    }
  }
  for (const p of document.querySelectorAll("[role=tabpanel]")) {
    if (!document.querySelector(`[role=tab][aria-controls="${p.id}"]`)) add("tabs", p, "a tabpanel that no tab controls");
  }

  // ---- live regions
  const liveOk = (el) => {
    for (let e = el; e; e = e.parentElement) {
      const r = e.getAttribute("role"), l = e.getAttribute("aria-live");
      if (l === "off") return false;
      if (["alert", "status", "log"].includes(r) || l === "polite" || l === "assertive") return true;
    }
    return false;
  };
  for (const s of opts.live || []) {
    const el = document.querySelector(s);
    if (!el) add("live", null, `${s}: not on the page`);
    else if (!liveOk(el)) add("live", el, `${s} is not a live region (role=status/alert or aria-live)`);
  }

  // ---- Tamil letters carry lang=ta
  const TA = /[஀-௿]/;
  const bad = new Map();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const p = n.parentElement;
    if (!p || ["SCRIPT", "STYLE", "NOSCRIPT"].includes(p.tagName) || !TA.test(n.textContent) || !shown(p)) continue;
    const holder = p.closest("[lang]");
    if (!holder || !(holder.getAttribute("lang") || "").toLowerCase().startsWith("ta")) bad.set(p, (n.textContent.match(TA) || [""])[0]);
  }
  let k = 0;
  for (const [p] of bad) { if (k++ < 20) add("lang", p, "Tamil text without lang=ta"); }
  if (bad.size > 20) out.push(`lang: … and ${bad.size - 20} more`);

  // ---- tabindex
  for (const el of document.querySelectorAll("[tabindex]")) if (Number(el.getAttribute("tabindex")) > 0) add("tabindex", el, "positive tabindex " + el.getAttribute("tabindex"));

  // ---- contrast (computed styles, plain backgrounds only)
  const parse = (c) => { const m = /^rgba?\(([^)]+)\)$/.exec(c.trim()); if (!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const backdrop = (el) => {
    let layers = [];
    for (let e = el; e; e = e.parentElement) {
      const cs = getComputedStyle(e);
      if (cs.backgroundImage !== "none") return null;  // a gradient or picture: not measurable here
      const c = parse(cs.backgroundColor);
      if (!c) return null;
      if (c.a > 0) layers.push(c);
      if (c.a === 1) break;
    }
    let base = { r: 255, g: 255, b: 255, a: 1 };
    for (const l of layers.reverse()) base = blend(l, base);
    return base;
  };
  let checked = 0, skipped = 0;
  const seen = new Set();
  const walker2 = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker2.nextNode(); n && checked < 60; n = walker2.nextNode()) {
    const p = n.parentElement;
    if (!p || !n.textContent.trim() || ["SCRIPT", "STYLE", "NOSCRIPT", "OPTION"].includes(p.tagName) || !shown(p) || seen.has(p)) continue;
    if (p.closest("[aria-hidden=true]") || p.closest(":disabled, [aria-disabled=true]")) continue;  // disabled controls are exempt
    seen.add(p);
    const cs = getComputedStyle(p);
    const fg = parse(cs.color), bg = backdrop(p);
    if (!fg || !bg) { skipped++; continue; }
    const f = blend({ ...fg, a: fg.a * Number(cs.opacity) }, bg);
    const l1 = lum(f), l2 = lum(bg);
    const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
    const size = parseFloat(cs.fontSize), bold = Number(cs.fontWeight) >= 700;
    const need = size >= 24 || (bold && size >= 18.66) ? 3 : 4.5;
    checked++;
    if (ratio < need) add("contrast", p, `contrast ${ratio.toFixed(2)}:1, needs ${need}:1 (${cs.color} on rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)}))`);
  }
  if (checked === 0) out.push("contrast: no text was measurable on this page");
  return out;
}
"""


def run_rules(page, live=()):
    """The violations on the page as it is now (a list of strings, empty when clean)."""
    return page.evaluate(RULES_JS, {"live": list(live)})
