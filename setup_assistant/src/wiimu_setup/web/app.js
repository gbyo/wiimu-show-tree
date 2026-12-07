"use strict";
/* Show Tree Connect. Talks only to the local helper on 127.0.0.1. */

const TOKEN = document.querySelector('meta[name="wms-token"]').content;
const ui = {
  content: document.getElementById("content"),
  left: document.getElementById("bar-left"),
  back: document.getElementById("btn-back"),
  next: document.getElementById("btn-next"),
  steps: [...document.querySelectorAll("#steps li")],
};
const app = { info: null, networks: [], ssid: null, result: null, links: {}, platform: "", timers: [], nav: {} };

/* ---------------------------------------------------------------- utils */

async function api(name, body = {}) {
  const res = await fetch(`/api/${name}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-WMS-Token": TOKEN },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function later(fn, ms) { app.timers.push(setTimeout(fn, ms)); }

/** Tiny element builder: h("p", {class: "x"}, "text", child). */
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) el.append(c);
  return el;
}

function glyph(id, size = 16, cls = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("width", size); svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  if (cls) svg.setAttribute("class", cls);
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  use.setAttribute("href", `#${id}`);
  svg.append(use);
  return svg;
}

/** Wi-Fi strength glyph: dot plus three arcs. */
function wifiGlyph(signal) {
  const level = signal == null ? 0 : signal >= 70 ? 3 : signal >= 40 ? 2 : signal >= 15 ? 1 : 0;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 18 14"); svg.setAttribute("width", "18"); svg.setAttribute("height", "14");
  svg.setAttribute("class", "wifi");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `Signal ${["weak", "fair", "good", "excellent"][level]}`);
  const arcs = ["M6.2 9.6a4 4 0 0 1 5.6 0", "M3.7 7.1a7.5 7.5 0 0 1 10.6 0", "M1.2 4.6a11 11 0 0 1 15.6 0"];
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("cx", "9"); dot.setAttribute("cy", "12"); dot.setAttribute("r", "1.5"); dot.setAttribute("fill", "currentColor");
  svg.append(dot);
  arcs.forEach((d, i) => {
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", d); p.setAttribute("fill", "none"); p.setAttribute("stroke", "currentColor");
    p.setAttribute("stroke-width", "1.7"); p.setAttribute("stroke-linecap", "round");
    if (i >= level) p.setAttribute("class", "off");
    svg.append(p);
  });
  return svg;
}

const spinner = (cls = "") => h("span", { class: `spinner ${cls}`.trim(), role: "status", "aria-label": "Working" });

/* ---------------------------------------------------------------- frame */

/**
 * Show a screen.
 *  step: sidebar step key
 *  body: nodes for the content area
 *  back / next: {label?, action, enabled?} or null to hide
 *  left: nodes for the left side of the bottom bar
 */
function screen({ step, body, back = null, next = null, left = [] }) {
  app.timers.forEach(clearTimeout);
  app.timers = [];
  const index = ui.steps.findIndex((li) => li.dataset.step === step);
  ui.steps.forEach((li, i) => {
    li.classList.toggle("done", i < index);
    if (i === index) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
  });
  ui.content.classList.remove("enter");
  ui.content.replaceChildren(...[body].flat().filter((n) => n != null && n !== false));
  void ui.content.offsetWidth; // restart the transition
  ui.content.classList.add("enter");
  ui.content.scrollTop = 0;
  ui.left.replaceChildren(...left.filter(Boolean));
  setNav(back, next);
  const heading = ui.content.querySelector("h1");
  if (heading && !ui.content.querySelector("[autofocus]")) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
  ui.content.querySelector("[autofocus]")?.focus();
}

function setNav(back, next) {
  app.nav = { back, next };
  ui.back.hidden = !back;
  ui.back.disabled = !back || back.enabled === false;
  ui.back.textContent = back?.label || "Back";
  ui.next.hidden = !next;
  ui.next.disabled = !next || next.enabled === false;
  ui.next.textContent = next?.label || "Continue";
}

function enableNext(enabled) {
  if (app.nav.next) app.nav.next.enabled = enabled;
  ui.next.disabled = !enabled;
}

ui.back.addEventListener("click", () => app.nav.back?.action());
ui.next.addEventListener("click", () => app.nav.next?.action());

function busy(title, text, step) {
  screen({
    step,
    body: h("div", { class: "state" }, spinner("large"), h("h1", {}, title), text ? h("p", { class: "lead" }, text) : null),
    back: { action() {}, enabled: false },
    next: { label: "Continue", action() {}, enabled: false },
  });
}

/* ---------------------------------------------------------------- errors */

const RETRY_TREE = { label: "Try Again", go: () => connectToTree() };
const PICK_NET = { label: "Choose Network", go: () => networks() };
const RETYPE = { label: "Try Again", go: () => password(app.ssid) };
const RESTORE = { label: "Restore Previous Settings", go: () => restore() };

const ERRORS = {
  not_reachable: ["Can’t Reach the Tree", "This computer isn’t connected to the tree’s Wi-Fi network.",
    ["Join the network named WiiMu_AP_… and try again.", "Wait a minute after plugging the tree in."], RETRY_TREE, "tree"],
  not_show_tree: ["Not a Show Tree", "This device uses a WiiMu module but doesn’t run the Show Tree lighting service. Nothing was changed.", [], RETRY_TREE, "tree"],
  no_apcli: ["Unsupported Firmware", "The tree’s Wi-Fi client wasn’t found. Nothing was changed.", [], RETRY_TREE, "tree"],
  no_nvram: ["Unsupported Firmware", "The tree can’t store settings in the expected way. Nothing was changed.", [], RETRY_TREE, "tree"],
  no_startup_script: ["Unsupported Firmware", "The tree’s startup script wasn’t found. Nothing was changed.", [], RETRY_TREE, "tree"],
  association_timeout: ["Couldn’t Join the Network", "Nothing was saved. Your tree is unchanged.",
    ["Check the password. It’s case-sensitive.", "Move the tree closer to your router.", "Make sure the router allows WPA2 on 2.4 GHz (not WPA3 only)."], RETYPE, "join"],
  dhcp_timeout: ["No Network Address", "The tree joined the network, but your router didn’t give it an address. Nothing was saved.",
    ["Check that DHCP is turned on.", "Some guest networks require approving new devices in the router’s app."], PICK_NET, "join"],
  save_failed: ["Settings Weren’t Saved", "The tree joined, but saving failed. It will start with its setup network, so it can always be recovered.", [], RESTORE, "join"],
  verify_failed: ["Saved Settings Don’t Match", "The tree reported different settings than were written.", [], RESTORE, "join"],
  lost_connection: ["Connection Lost", "The connection to the tree dropped. If it happened before saving, nothing was changed.",
    ["Make sure this computer is still on the tree’s WiiMu_AP_… network.", "Unplug the tree for ten seconds, then try again."], RETRY_TREE, "tree"],
  no_saved_network: ["No Saved Network", "The tree does not have a supported saved Wi-Fi configuration. Set it up again.", [], PICK_NET, "network"],
  command_failed: ["The Tree Couldn’t Apply the Settings", "Try reconnecting to the tree and repairing its Wi-Fi again.", [], RETRY_TREE, "tree"],
  busy: ["An Operation Is Running", "Wait for the current operation to finish.", [], RETRY_TREE, "tree"],
  network_unsupported: ["Network Not Supported", "", [], PICK_NET, "network"],
  network_not_found: ["Network Not Found", "Scan again and choose the network from the list.", [], PICK_NET, "network"],
  ssid_space: ["Network Name Not Supported", "", ["Use a 2.4 GHz network whose name has only letters, numbers and - _ ."], PICK_NET, "network"],
  ssid_symbol: ["Network Name Not Supported", "", ["Use a 2.4 GHz network whose name has only letters, numbers and - _ ."], PICK_NET, "network"],
  ssid_non_ascii: ["Network Name Not Supported", "", [], PICK_NET, "network"],
  password_length: ["Check the Password", "WPA2 passwords are 8 to 63 characters.", [], RETYPE, "network"],
  password_control: ["Check the Password", "The password contains a character the tree can’t accept.", [], RETYPE, "network"],
  not_connected: ["Not Connected", "Connect to the tree first.", [], RETRY_TREE, "tree"],
  timeout: ["The Tree Stopped Responding", "", ["Unplug the tree for ten seconds, then try again."], RETRY_TREE, "tree"],
  unexpected: ["Something Went Wrong", "An unexpected error occurred. Support Info has details for a bug report.", [], RETRY_TREE, "tree"],
};

function showError(err) {
  const code = (err && err.code) || "unexpected";
  if (code === "auth_failed") { login(true); return; }
  const [title, text, tips, action, step] = ERRORS[code] || ERRORS.unexpected;
  screen({
    step,
    body: h("div", { class: "state error" },
      glyph("g-warn", 48, "glyph"),
      h("h1", {}, title),
      h("p", { class: "lead" }, text || (err && err.detail) || ""),
      tips.length ? h("ul", { class: "tips" }, tips.map((t) => h("li", {}, t))) : null),
    back: action === RETRY_TREE ? { action: intro } : { action: () => networks({ reuse: true }) },
    next: { label: action.label, action: action.go },
  });
}

/* ---------------------------------------------------------------- screens */

function intro() {
  screen({
    step: "intro",
    body: [
      h("h1", {}, "Set Up Your Show Tree"),
      h("p", { class: "lead" }, "Connect your Holiday Living Show Tree to your Wi-Fi network so Home Assistant can control it."),
      h("dl", { class: "facts" },
        h("dt", {}, "You’ll need"), h("dd", {}, "Your tree, plugged in"),
        h("dt", {}, ""), h("dd", {}, "Your 2.4 GHz Wi-Fi name and password"),
        h("dt", {}, "Time"), h("dd", {}, "About five minutes")),
    ],
    next: { action: detect },
  });
}

async function detect() {
  busy("Looking for Your Tree", null, "intro");
  let probe;
  try { probe = await api("probe"); } catch { probe = { on_tree_wifi: false, trees: [] }; }
  if (probe.on_tree_wifi) { checkTree(); return; }
  if (probe.trees && probe.trees.length) { alreadyOnline(probe.trees); return; }
  connectToTree();
}

function alreadyOnline(trees) {
  const facts = h("dl", { class: "facts" });
  trees.forEach((t) => facts.append(h("dt", {}, t.name), h("dd", { class: "mono" }, t.address)));
  screen({
    step: "intro",
    body: h("div", { class: "state info" },
      glyph("g-tree", 48, "glyph"),
      h("h1", {}, trees.length === 1 ? "Show Tree Found" : "Show Trees Found"),
      h("p", { class: "lead" }, "Already connected to your network."),
      facts),
    left: [h("button", { type: "button", class: "btn inline", onclick: connectToTree }, "Set Up Wi-Fi Again")],
    back: { action: intro },
    next: { action: () => { app.result = { ip_address: trees[0].address }; summary(false); } },
  });
}

const OS_NOTE = {
  darwin: "If macOS reports no internet connection, stay connected.",
  win32: "If Windows reports “No internet”, stay connected.",
};

function connectToTree() {
  const status = h("span", {}, "Waiting for the tree’s network…");
  screen({
    step: "tree",
    body: [
      h("h1", {}, "Connect to Your Tree"),
      h("p", { class: "lead" }, "This computer needs to join the tree’s own Wi-Fi network for a few minutes."),
      h("ol", { class: "numbered" },
        h("li", {}, "Plug in the tree and wait about a minute."),
        h("li", {}, "Join the Wi-Fi network named ", h("span", { class: "mono" }, "WiiMu_AP_…"), ". It normally has no password."),
        h("li", {}, "Return to this window.")),
      h("button", { type: "button", class: "btn inline", onclick: () => api("open-wifi-settings") }, "Open Wi-Fi Settings…"),
      OS_NOTE[app.platform] ? h("p", { class: "secondary small note-gap" }, OS_NOTE[app.platform]) : null,
    ],
    left: [spinner(), status],
    back: { action: intro },
    next: { action() {}, enabled: false },
  });
  let tries = 0;
  const poll = async () => {
    tries += 1;
    try {
      const p = await api("probe", { skip_mdns: true });
      if (p.on_tree_wifi) { checkTree(); return; }
    } catch { /* keep waiting */ }
    if (tries === 40) status.textContent = "Still waiting. Check that you joined WiiMu_AP_…";
    later(poll, 3000);
  };
  later(poll, 1200);
}

async function checkTree(login) {
  busy("Checking Your Tree", "Signing in and checking compatibility.", "tree");
  const res = await api("connect", login || {}).catch(() => ({ error: { code: "not_reachable" } }));
  if (res.error) { showError(res.error); return; }
  app.info = res.device;
  if (!res.device.compatible) { showError({ code: res.device.problems[0] }); return; }
  if (res.device.saved_enabled && res.device.saved_ssid) {
    savedNetwork();
    return;
  }
  networks();
}

function savedNetwork() {
  screen({
    step: "network",
    body: [
      h("h1", {}, "Repair Wi-Fi Connection"),
      h("p", { class: "lead" }, "The tree already has a saved network. Repair its connection without entering the Wi-Fi password again."),
      h("dl", { class: "facts" }, h("dt", {}, "Saved network"), h("dd", {}, app.info.saved_ssid)),
      h("p", { class: "secondary small" }, "If your router changed channels, the repair scans for the saved network and updates the tree’s channel."),
    ],
    left: [h("button", { type: "button", class: "btn inline", onclick: () => networks() }, "Choose a Different Network")],
    back: { action: connectToTree },
    next: { label: "Repair Wi-Fi", action: () => join(app.info.saved_ssid, "", true) },
  });
}

function login(failed) {
  const user = h("input", { id: "f-user", value: "admin", autocomplete: "off", autocapitalize: "off", spellcheck: "false" });
  const pass = h("input", { id: "f-pass", type: "password", autocomplete: "off", autofocus: true });
  const form = h("form", { onsubmit: (e) => { e.preventDefault(); submit(); } },
    h("div", { class: "field" }, h("label", { for: "f-user" }, "User name"), user),
    h("div", { class: "field" }, h("label", { for: "f-pass" }, "Password"), pass),
    h("button", { type: "submit", hidden: true }));
  const submit = () => checkTree({ username: user.value, password: pass.value });
  screen({
    step: "tree",
    body: [
      h("h1", {}, "Tree Login Required"),
      h("p", { class: "lead" }, failed ? "The tree didn’t accept its factory login. Enter the administrator login if it was changed." : "Enter the tree’s administrator login."),
      form,
    ],
    back: { action: connectToTree },
    next: { action: submit },
  });
}

async function networks({ reuse = false } = {}) {
  let selected = app.ssid;
  const list = h("ul", { class: "list", role: "listbox", "aria-label": "Wi-Fi networks", tabindex: "0" });
  const rescan = h("button", { type: "button", class: "btn inline", onclick: () => networks() }, "Scan Again");
  const body = [
    h("h1", {}, "Choose a Network"),
    h("p", { class: "lead" }, "The tree works with 2.4 GHz networks that use WPA2."),
    app.info && app.info.previous_setup_incomplete ? h("p", { class: "small secondary" }, "A previous setup didn’t finish. Choosing a network fixes it.") : null,
    list,
  ];
  screen({
    step: "network",
    body,
    left: [rescan],
    back: { action: connectToTree },
    next: { action: () => password(selected), enabled: false },
  });

  const rows = [];
  const select = (row, focus = true) => {
    rows.forEach((r) => r.setAttribute("aria-selected", String(r === row)));
    selected = row.dataset.ssid;
    list.setAttribute("aria-activedescendant", row.id);
    if (focus) row.scrollIntoView({ block: "nearest" });
    enableNext(true);
  };
  const render = (nets) => {
    list.replaceChildren();
    nets.forEach((n, i) => {
      const open = /^(NONE|OPEN)/i.test(n.security);
      const name = h("span", { class: "name" }, n.ssid, n.supported ? null : h("span", { class: "why" }, shortReason(n)));
      const row = h("li", {
        class: "net", role: "option", id: `net-${i}`,
        "aria-selected": "false", "aria-disabled": n.supported ? null : "true",
        "data-ssid": n.ssid, title: n.supported ? null : n.problem,
      }, wifiGlyph(n.signal), name,
        h("span", { class: "sec", title: open ? "Open network" : "Secured" }, open ? null : glyph("g-lock", 11)));
      if (n.supported) {
        rows.push(row);
        row.addEventListener("click", () => { select(row); list.focus(); });
        row.addEventListener("dblclick", () => { select(row); password(selected); });
      }
      list.append(row);
    });
    const keep = rows.find((r) => r.dataset.ssid === selected);
    if (keep) select(keep, false);
  };
  list.addEventListener("keydown", (e) => {
    if (!rows.length) return;
    const cur = rows.findIndex((r) => r.getAttribute("aria-selected") === "true");
    let to = null;
    if (e.key === "ArrowDown") to = Math.min(rows.length - 1, cur + 1);
    else if (e.key === "ArrowUp") to = Math.max(0, cur < 0 ? 0 : cur - 1);
    else if (e.key === "Home") to = 0;
    else if (e.key === "End") to = rows.length - 1;
    else if (e.key === "Enter" && cur >= 0) { e.preventDefault(); e.stopPropagation(); password(selected); return; }
    if (to != null) { e.preventDefault(); select(rows[to]); }
  });

  if (reuse && app.networks.length) { render(app.networks); return; }
  list.append(h("li", { class: "list-empty" }, spinner(), "Scanning for networks…"));
  rescan.disabled = true;
  const res = await api("scan").catch(() => ({ error: { code: "lost_connection" } }));
  if (!list.isConnected) return;
  rescan.disabled = false;
  if (res.error) { showError(res.error); return; }
  app.networks = res.networks;
  if (!res.networks.length) {
    list.replaceChildren(h("li", { class: "list-empty" }, "No networks found. Move the tree closer to your router and scan again."));
    return;
  }
  render(res.networks);
}

/** One-line reason for an unavailable network; the full text is the row's tooltip. */
function shortReason(n) {
  const sec = (n.security || "").toUpperCase();
  if (n.problem_code === "security") {
    if (/^(NONE|OPEN)/.test(sec)) return "Open network";
    if (sec.includes("WEP")) return "WEP security";
    if (/^(WPA2|WPA|WPA1WPA2)\//.test(sec)) return "Enterprise security";
    if (sec.startsWith("WPAPSK")) return "WPA only, needs WPA2";
    return "Unsupported security";
  }
  return {
    ssid_space: "Name contains spaces",
    ssid_symbol: "Name contains unsupported characters",
    ssid_non_ascii: "Name contains unsupported characters",
    ssid_too_long: "Name too long",
    ssid_truncated: "Name can’t be read",
  }[n.problem_code] || "Not supported";
}

function password(ssid) {
  if (!ssid) return;
  app.ssid = ssid;
  const input = h("input", {
    id: "f-wifi-pass", type: "password", autocomplete: "off", autocapitalize: "off",
    spellcheck: "false", maxlength: "64", autofocus: true,
  });
  const show = h("input", { type: "checkbox", id: "f-show" });
  show.addEventListener("change", () => { input.type = show.checked ? "text" : "password"; });
  input.addEventListener("input", () => enableNext(input.value.length >= 8 && input.value.length <= 64));
  const submit = () => {
    if (ui.next.disabled) return;
    const value = input.value;
    input.value = "";
    join(ssid, value);
  };
  screen({
    step: "network",
    body: [
      h("h1", {}, "Enter the Password"),
      h("p", { class: "lead" }, "For ", h("strong", {}, ssid), "."),
      h("form", { onsubmit: (e) => { e.preventDefault(); submit(); } },
        h("div", { class: "field" }, h("label", { for: "f-wifi-pass" }, "Password"), input),
        h("label", { class: "check" }, show, "Show password"),
        h("button", { type: "submit", hidden: true })),
      h("p", { class: "small secondary" }, "Sent to the tree over its open setup network. Not stored on this computer."),
    ],
    back: { action: () => networks({ reuse: true }) },
    next: { label: "Join", action: submit, enabled: false },
  });
}

const TASKS = [
  ["associate", "Connect to the network"],
  ["dhcp", "Get a network address"],
  ["save", "Save settings on the tree"],
  ["verify", "Verify saved settings"],
];
const TASK_OF = {
  joining: 0, associating: 0, reconnecting: 0, channel: 0,
  dhcp: 1, saving: 2, verifying: 3, done: 4, rolling_back: -1, restoring: 2,
};

function taskList() {
  const items = TASKS.map(([, label]) => h("li", {}, h("span", { class: "ind" }, h("span", { class: "dot" })), h("span", {}, label)));
  const set = (active) => items.forEach((li, i) => {
    const ind = li.querySelector(".ind");
    li.className = i < active ? "done" : i === active ? "active" : "";
    ind.replaceChildren(i < active ? glyph("g-check", 16) : i === active ? spinner() : h("span", { class: "dot" }));
  });
  return { el: h("ul", { class: "tasks" }, items), set };
}

async function join(ssid, password, repair = false) {
  const tasks = taskList();
  const note = h("p", { class: "task-note", "aria-live": "polite" }, "");
  screen({
    step: "join",
    body: [h("h1", {}, repair ? `Repairing “${ssid}”` : `Joining “${ssid}”`), h("p", { class: "lead" }, "This can take up to three minutes. Keep the tree plugged in."), tasks.el, note],
    back: { action() {}, enabled: false },
    next: { action() {}, enabled: false },
  });
  tasks.set(0);
  const res = await (repair ? api("repair-wifi") : api("provision", { ssid, password })).catch(() => ({ error: { code: "lost_connection" } }));
  password = "";
  if (res.error) { showError(res.error); return; }
  let job;
  try {
    job = await follow(res.job, (ev) => {
      const t = TASK_OF[ev.code];
      if (t != null && t >= 0) tasks.set(t);
      note.textContent = ev.code === "reconnecting" || ev.code === "channel" || ev.code === "associating" || ev.code === "rolling_back" ? ev.message : "";
    });
  } catch { showError({ code: "lost_connection" }); return; }
  if (job.error) {
    if (repair) {
      const errorText = ["save_failed", "verify_failed"].includes(job.error.code) ? "The updated channel could not be saved or verified. The Wi-Fi credentials were not changed." : (ERRORS[job.error.code]?.[1] || "The tree could not reconnect to its saved network.");
      screen({ step: "join", body: [h("h1", {}, "Wi-Fi Repair Failed"), h("p", { class: "lead" }, errorText), h("p", {}, "Try again, or set up the network with its current password.")],
        back: { action: savedNetwork }, next: { label: "Set Up Wi-Fi", action: () => networks() } });
    } else showError(job.error);
    return;
  }
  tasks.set(4);
  app.result = job.result.result;
  await sleep(500);
  joined();
}

async function follow(jobId, onEvent) {
  let seen = 0;
  for (;;) {
    const job = await api("job", { id: jobId });
    job.events.slice(seen).forEach(onEvent);
    seen = job.events.length;
    if (job.done) return job;
    await sleep(800);
  }
}

async function restore() {
  busy("Restoring Previous Settings", null, "join");
  const res = await api("restore").catch(() => ({ error: { code: "lost_connection" } }));
  if (res.error) { showError(res.error); return; }
  const job = await follow(res.job, () => {}).catch(() => ({ error: { code: "lost_connection" } }));
  if (job.error) { showError(job.error); return; }
  networks();
}

function joined() {
  const r = app.result;
  screen({
    step: "join",
    body: h("div", { class: "state success" },
      glyph("g-ok", 48, "glyph"),
      h("h1", {}, `Connected to “${r.ssid}”`),
      h("p", { class: "lead" }, "Settings are saved on the tree. Now reconnect this computer to ", h("strong", {}, r.ssid), "."),
      h("dl", { class: "facts" },
        h("dt", {}, "Tree address"), h("dd", { class: "mono" }, r.ip_address),
        h("dt", {}, "Channel"), h("dd", {}, String(r.channel)))),
    left: [h("button", { type: "button", class: "btn inline", onclick: () => api("open-wifi-settings") }, "Open Wi-Fi Settings…")],
    next: { action: reconnect },
  });
}

function reconnect() {
  const r = app.result || {};
  const findRow = h("div", {}, h("span", { class: "status-line" }, spinner(), "Looking for the tree…"));
  const testBtn = h("button", { type: "button", class: "btn inline", disabled: true }, "Turn Lights On");
  const testState = h("span", { class: "secondary small" }, "");
  const testRow = h("div", {}, h("span", {}, h("span", { class: "label" }, "Test the connection"), testState), testBtn);
  const skip = h("button", { type: "button", class: "textbtn", onclick: () => summary(false) }, "Skip");
  screen({
    step: "reconnect",
    body: [
      h("h1", {}, "Reconnect This Computer"),
      h("p", { class: "lead" }, "Join ", h("strong", {}, r.ssid || "your network"), " again. Show Tree Connect will find your tree."),
      h("div", { class: "rows" }, findRow, testRow),
    ],
    left: [skip],
    back: { action: joined },
    next: { action: () => summary(true), enabled: false },
  });
  let tries = 0;
  const poll = async () => {
    tries += 1;
    const res = await api("find", { address: r.ip_address }).catch(() => ({ reachable: false }));
    if (!findRow.isConnected) return;
    if (res.reachable) {
      findRow.replaceChildren(h("span", { class: "status-line" }, glyph("g-check", 16), "Tree found at ", h("span", { class: "mono" }, res.address)));
      testBtn.disabled = false;
      enableNext(true);
      return;
    }
    if (tries === 30) findRow.replaceChildren(h("span", { class: "status-line" }, spinner(), "Still looking. Check this computer is on the same network as the tree."));
    later(poll, 4000);
  };
  poll();
  testBtn.addEventListener("click", async () => {
    testBtn.disabled = true;
    testState.textContent = "";
    const res = await api("hello", { address: r.ip_address }).catch(() => ({ ok: false }));
    testBtn.disabled = false;
    testState.replaceChildren(h("span", { class: "sub" }, res.ok ? "The tree responded." : "No response. Wait a minute and try again."));
  });
}

function summary(confirmed) {
  const ip = app.result && app.result.ip_address;
  const link = (href, label, sub) => h("a", { href, target: "_blank", rel: "noopener noreferrer" },
    h("span", {}, h("span", { class: "label" }, label), h("span", { class: "sub" }, sub)), glyph("g-external", 12));
  screen({
    step: "summary",
    body: [
      h("h1", {}, "Your Tree Is Ready"),
      h("p", { class: "lead" }, confirmed ? "The tree is on your network and responding." : "The tree is on your network."),
      ip ? h("dl", { class: "facts" }, h("dt", {}, "Tree address"), h("dd", { class: "mono" }, ip)) : null,
      h("div", { class: "rows" },
        link(app.links.marketplace_url, "Install in Home Assistant", "Marketplace, Home Assistant 2026.11 or later"),
        link(app.links.hacs_url, "Install with HACS", "Earlier Home Assistant versions"),
        link(app.links.config_flow_url, "Add Your Tree", "After installing. Enter the address above if it isn’t found automatically.")),
      h("p", { class: "small secondary" }, "Keep the tree on a trusted or isolated network, and never expose it to the internet."),
    ],
    left: [h("button", { type: "button", class: "btn inline", onclick: () => { app.result = null; app.ssid = null; connectToTree(); } }, "Set Up Another Tree")],
    next: { label: "Done", action: quit },
  });
}

async function quit() {
  await api("quit").catch(() => {});
  screen({
    step: "summary",
    body: h("div", { class: "state info" }, glyph("g-tree", 48, "glyph"), h("h1", {}, "Setup Complete"), h("p", { class: "lead" }, "You can close this window.")),
  });
}

/* ---------------------------------------------------------------- sheets */

const sheet = document.getElementById("sheet");
document.getElementById("sheet-close").addEventListener("click", () => sheet.close());
function openSheet(title, ...nodes) {
  document.getElementById("sheet-title").textContent = title;
  document.getElementById("sheet-body").replaceChildren(...nodes);
  sheet.showModal();
  document.getElementById("sheet-close").focus();
}
document.getElementById("btn-privacy").addEventListener("click", () => openSheet("Privacy & Security",
  h("ul", {},
    h("li", {}, "Show Tree Connect talks only to your tree. It has no analytics and uploads nothing."),
    h("li", {}, "Your Wi-Fi password is sent to the tree over its open setup network, which nearby devices could observe during setup."),
    h("li", {}, "The tree’s setup network stays available afterward. It’s the only way to recover the tree."),
    h("li", {}, "Any device on your network can switch the lights. Use a trusted or isolated network."))));
document.getElementById("btn-support").addEventListener("click", async () => {
  const res = await api("support-log").catch(() => ({ log: { error: "unavailable" } }));
  openSheet("Support Info",
    h("p", {}, "Passwords are removed. Nothing is sent automatically."),
    h("pre", { tabindex: "0" }, JSON.stringify(res.log, null, 2)));
});

/* ---------------------------------------------------------------- keys */

document.addEventListener("keydown", (e) => {
  if (sheet.open) return;
  const tag = e.target.tagName;
  if (e.key === "Enter" && !["BUTTON", "A", "INPUT", "TEXTAREA"].includes(tag) && e.target.getAttribute("role") !== "listbox") {
    if (!ui.next.hidden && !ui.next.disabled) { e.preventDefault(); ui.next.click(); }
  } else if (e.key === "Escape" && !ui.back.hidden && !ui.back.disabled) {
    e.preventDefault(); ui.back.click();
  }
});

/* ---------------------------------------------------------------- start */

setInterval(() => api("heartbeat").catch(() => {}), 20000);
api("state").then((s) => {
  app.platform = s.platform;
  app.links = s;
  document.getElementById("dev-note").hidden = !s.simulated;
}).catch(() => {}).finally(intro);
