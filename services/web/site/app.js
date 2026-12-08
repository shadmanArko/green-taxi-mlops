"use strict";
// No innerHTML anywhere: every server/user value goes through textContent (strict CSP, no XSS surface).
(() => {
  const $ = (id) => document.getElementById(id);
  // Mean absolute error (minutes) on held-out January trips.
  // by where the distance came from (reports/model_card_stats.json, by_distance_source)
  const MAE = { observed: 2.9, estimated: 5.7, override: 2.8 };
  const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  const hh = (h) => `${String(h).padStart(2, "0")}:00`;
  let zones = [];
  const byLabel = new Map();
  const byId = new Map();

  const fmtVersion = (v) => (/^\d+$/.test(v) ? `v${v}` : v);
  const label = (z) => `${z.zone} · ${z.borough}`;

  async function loadZones() {
    zones = await (await fetch("zones.json")).json();
    for (const z of zones) {
      byLabel.set(label(z).toLowerCase(), z);
      byId.set(z.id, z);
    }
  }

  function resolve(text) {
    const t = text.trim().toLowerCase();
    if (!t) return null;
    if (byLabel.has(t)) return byLabel.get(t);
    const named = zones.filter((z) => z.zone.toLowerCase() === t);
    if (named.length === 1) return named[0];
    const starts = zones.filter((z) => z.zone.toLowerCase().startsWith(t));
    return starts.length === 1 ? starts[0] : null;
  }

  // Zone picker. Opening it (click, focus, arrow, chevron) always lists EVERY zone, whatever the box holds;
  // only typing filters. Choosing a zone replaces the old one and refreshes the distance.
  function bindZone(inputId, hintId) {
    const input = $(inputId), hint = $(hintId), list = $(`${inputId}-list`);
    const combo = input.closest(".combo");
    let items = [];       // currently listed zones, in display order
    let active = -1;
    let lastValid = null; // last zone that was successfully chosen

    const update = () => {
      const z = resolve(input.value);
      if (z) lastValid = z;
      input.setAttribute("aria-invalid", input.value && !z ? "true" : "false");
      hint.textContent = z ? `${z.borough} · zone ${z.id}` : input.value ? "Pick a zone from the list" : "";
      return z;
    };

    const isOpen = () => !list.hidden;

    function render(filter) {
      const q = filter.trim().toLowerCase();
      const current = resolve(input.value);
      items = zones.filter((z) => !q || z.zone.toLowerCase().includes(q) || z.borough.toLowerCase().includes(q));
      list.replaceChildren();
      if (!items.length) {
        const none = document.createElement("li");
        none.className = "none";
        none.setAttribute("role", "presentation");
        none.textContent = "No matching zone";
        list.appendChild(none);
        active = -1;
        return;
      }
      let borough = null;
      items.forEach((z, i) => {
        if (z.borough !== borough) {
          borough = z.borough;
          const g = document.createElement("li");
          g.className = "grp";
          g.setAttribute("role", "presentation");
          g.textContent = borough;
          list.appendChild(g);
        }
        const li = document.createElement("li");
        li.id = `${inputId}-opt-${z.id}`;
        li.setAttribute("role", "option");
        li.dataset.index = String(i);
        li.setAttribute("aria-selected", String(!!current && current.id === z.id));
        const name = document.createElement("span");
        name.textContent = z.zone;
        li.appendChild(name);
        list.appendChild(li);
      });
      const sel = current ? items.findIndex((z) => z.id === current.id) : -1;
      setActive(sel >= 0 ? sel : q ? 0 : -1, true);
    }

    function setActive(i, center) {
      list.querySelector(".active")?.classList.remove("active");
      active = i;
      if (i < 0 || !items[i]) { input.removeAttribute("aria-activedescendant"); return; }
      const el = $(`${inputId}-opt-${items[i].id}`);
      el.classList.add("active");
      input.setAttribute("aria-activedescendant", el.id);
      el.scrollIntoView({ block: center ? "center" : "nearest" });
    }

    function open(filter = "") {
      list.hidden = false; // visible before rendering, so the selected zone can be scrolled into view
      render(filter);
      combo.classList.add("open");
      input.setAttribute("aria-expanded", "true");
    }

    function close() {
      list.hidden = true;
      combo.classList.remove("open");
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function choose(z) {
      input.value = label(z);
      close();
      update();
      refreshDistance();
    }

    // Show everything when the user comes to the field with a value in it, and select the text so typing replaces it.
    input.addEventListener("focus", () => { open(""); input.select(); });
    input.addEventListener("click", () => { if (!isOpen()) open(""); });
    input.addEventListener("input", () => { open(input.value); update(); });
    combo.querySelector(".combo-btn").addEventListener("mousedown", (e) => {
      e.preventDefault(); // keep focus in the input
      if (isOpen()) { close(); } else { input.focus(); open(""); }
    });
    list.addEventListener("mousedown", (e) => {
      e.preventDefault(); // choosing must not blur the input first
      const li = e.target.closest("[role=option]");
      if (li) choose(items[Number(li.dataset.index)]);
    });
    list.addEventListener("mousemove", (e) => {
      const li = e.target.closest("[role=option]");
      if (li && Number(li.dataset.index) !== active) setActive(Number(li.dataset.index), false);
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!isOpen()) { open(""); return; }
        if (!items.length) return;
        setActive(e.key === "ArrowDown" ? Math.min(active + 1, items.length - 1) : Math.max(active - 1, 0), false);
      } else if (e.key === "Enter" && isOpen() && active >= 0) {
        e.preventDefault(); // choose, don't submit the form
        choose(items[active]);
      } else if (e.key === "Escape" && isOpen()) {
        e.preventDefault();
        close();
        if (lastValid) input.value = label(lastValid);
        update();
      } else if (e.key === "Tab") {
        close();
      }
    });
    input.addEventListener("blur", () => {
      close();
      const z = update();
      if (z) input.value = label(z);
      else if (lastValid) { input.value = label(lastValid); update(); }
      refreshDistance();
    });
    // Programmatic changes (presets, swap, defaults) go through here.
    input.addEventListener("change", () => {
      const z = update();
      if (z) input.value = label(z);
      refreshDistance();
    });
    return update;
  }

  function setZone(inputId, zoneName) {
    const z = zones.find((x) => x.zone === zoneName);
    if (z) { $(inputId).value = label(z); $(inputId).dispatchEvent(new Event("change")); }
  }

  const PRESETS = {
    // Routes with plenty of real Green Taxi history, so the distance is an observed one.
    short: ["East Harlem North", "Central Harlem"],
    crosstown: ["East Harlem North", "Upper West Side North"],
    airport: ["East Harlem North", "LaGuardia Airport"],
  };

  // ---- automatic distance ----
  let distSeq = 0;
  let lastKey = null;

  async function refreshDistance() {
    const pu = resolve($("pu").value), dp = resolve($("do").value);
    const box = $("auto-dist");
    if (!pu || !dp) {
      lastKey = null;
      $("auto-miles").textContent = "–";
      $("auto-note").textContent = "Choose a pickup and a dropoff zone.";
      return;
    }
    const key = `${pu.id}-${dp.id}`;
    if (key === lastKey) return; // unchanged selection: nothing to fetch
    lastKey = key;
    const seq = ++distSeq;
    box.classList.add("loading");
    try {
      const r = await fetch(`api/distance?pickup=${pu.id}&dropoff=${dp.id}`);
      if (!r.ok) throw new Error();
      const d = await r.json();
      if (seq !== distSeq) return; // a newer selection superseded this one
      $("auto-miles").textContent = d.distance_miles.toFixed(1);
      $("auto-note").textContent = sourceNote(d);
    } catch {
      lastKey = null;
      if (seq === distSeq) { $("auto-miles").textContent = "–"; $("auto-note").textContent = "Couldn't work out the distance right now."; }
    } finally {
      if (seq === distSeq) box.classList.remove("loading");
    }
  }

  function sourceNote(d) {
    if (d.distance_source === "observed") return `Typical road distance from ${d.route_trips.toLocaleString()} past trips on this route.`;
    return "Estimated from the position of the two zones: few past trips on this route.";
  }

  function manualOn() { return $("manual").checked; }

  function showError(msg) {
    const e = $("form-error");
    e.textContent = msg;
    e.hidden = !msg;
  }

  async function submit(ev) {
    ev.preventDefault();
    showError("");
    const pu = resolve($("pu").value), dp = resolve($("do").value);
    if (!pu || !dp) return showError("Choose a pickup and a dropoff zone from the list.");
    const payload = { PULocationID: pu.id, DOLocationID: dp.id };
    if (laterOn()) {
      payload.hour = Number($("hour").value); // New York time; omitted = the API uses "now" there
      payload.weekday = Number($("day").value); // 0 = Monday
    }
    if (manualOn()) {
      const dist = parseFloat($("dist").value);
      if (!(dist >= 0.1 && dist <= 100)) return showError("Distance must be between 0.1 and 100 miles.");
      payload.trip_distance = dist;
    }
    const btn = $("go");
    btn.disabled = true;
    btn.textContent = "Estimating…";
    try {
      const r = await fetch("api/predict/route", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (r.status === 429) throw new Error("Too many requests - please wait a moment.");
      if (r.status === 422) throw new Error("Those values were rejected. Check the zones and distance.");
      if (!r.ok) throw new Error("The model service is unavailable right now. Try again shortly.");
      render(await r.json(), pu, dp);
    } catch (e) {
      showError(e instanceof TypeError ? "Can't reach the service. Check your connection." : e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Estimate duration";
    }
  }

  function render(res, pu, dp) {
    const min = res.duration_minutes;
    $("empty").hidden = true;
    $("out").hidden = false;
    $("minutes").textContent = min.toFixed(0);
    const mae = MAE[res.distance_source];
    $("range").textContent = `Typically within about ±${mae} min on past trips (${min.toFixed(1)} min exactly)`;
    $("dist-used").textContent = `${res.distance_miles.toFixed(1)} mi · ${{ observed: "route average", estimated: "map estimate", override: "your input" }[res.distance_source]}`;
    $("route").textContent = `${pu.zone} → ${dp.zone}`;
    $("time-used").textContent = `${DAYS[res.weekday]} ${hh(res.hour)}${res.time_source === "now" ? " (now)" : ""} · New York`;
    const mph = (res.distance_miles / min) * 60;
    $("speed").textContent = `${mph.toFixed(1)} mph`;
    $("model").textContent = `${res.model_name} ${fmtVersion(res.model_version)}`;
    const note = $("plausibility");
    note.hidden = !(mph < 4 || mph > 45);
    note.textContent = mph < 4
      ? "That's slower than walking pace: congestion or a very short trip. Treat the estimate with care."
      : mph > 45 ? "Very high average speed for city driving: the distance may be unusual for this route." : "";
  }

  // ---- when do you leave ----
  const laterOn = () => $("when-box") && !$("when-box").hidden;

  function newYorkNow() {
    const parts = new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "2-digit", hourCycle: "h23" }).formatToParts(new Date());
    const day = parts.find((p) => p.type === "weekday").value;
    return { weekday: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(day), hour: Number(parts.find((p) => p.type === "hour").value) };
  }

  function setWhen(mode) {
    for (const b of document.querySelectorAll(".segbtn")) b.setAttribute("aria-checked", String(b.dataset.when === mode));
    $("when-box").hidden = mode !== "later";
    $("when-note").textContent = mode === "later" ? "Typical trips at this day and hour of the week, New York time." : "Using the current time in New York.";
    if (mode === "later" && !$("day").dataset.touched) {
      const n = newYorkNow();
      $("day").value = String(n.weekday);
      $("hour").value = String(n.hour);
    }
  }

  function initWhen() {
    DAYS.forEach((d, i) => $("day").append(new Option(d, String(i))));
    for (let h = 0; h < 24; h++) $("hour").append(new Option(hh(h), String(h)));
    for (const b of document.querySelectorAll(".segbtn")) b.addEventListener("click", () => setWhen(b.dataset.when));
    for (const sel of [$("day"), $("hour")]) sel.addEventListener("change", () => { $("day").dataset.touched = "1"; });
    for (const chip of document.querySelectorAll("[data-time]")) {
      chip.addEventListener("click", () => {
        const [d, h] = chip.dataset.time.split(",");
        $("day").dataset.touched = "1";
        $("day").value = d;
        $("hour").value = h;
        $("form").requestSubmit();
      });
    }
  }

  // ---- tabs ----
  let timer = null;
  function showTab(name) {
    if (!["predict", "monitor", "about"].includes(name)) name = "predict";
    for (const t of document.querySelectorAll(".tab")) t.setAttribute("aria-selected", String(t.dataset.tab === name));
    for (const p of document.querySelectorAll(".panel")) p.hidden = p.id !== `tab-${name}`;
    clearInterval(timer);
    if (name === "monitor") { refreshMonitor(); timer = setInterval(refreshMonitor, 15000); }
    history.replaceState(null, "", `#${name}`);
  }

  // ---- monitoring ----
  function setBadge(cls, text) {
    const b = $("d-badge");
    b.className = `badge ${cls}`;
    b.textContent = text;
  }

  function renderBars(cols) {
    const box = $("d-bars");
    box.replaceChildren();
    for (const [name, c] of Object.entries(cols)) {
      const row = document.createElement("div");
      row.className = "bar-row";
      const n = document.createElement("span");
      n.className = "name";
      const nice = { prediction: "predicted duration", hour: "pickup hour", weekday: "pickup weekday" }[name] || name;
      n.textContent = c.counts === false ? `${nice} (info only)` : nice;
      const track = document.createElement("div");
      track.className = "track";
      const scale = c.threshold * 2; // threshold sits at the middle of the track
      const fill = document.createElement("div");
      fill.className = `fill${c.counts === false ? " info" : c.drifted ? " bad" : ""}`;
      fill.style.width = `${Math.min(100, (c.score / scale) * 100)}%`;
      const mark = document.createElement("div");
      mark.className = "mark";
      mark.style.left = "50%";
      track.append(fill, mark);
      const num = document.createElement("span");
      num.className = "num";
      num.textContent = c.score.toFixed(2);
      row.append(n, track, num);
      box.appendChild(row);
    }
  }

  function renderHistory(runs) {
    const box = $("d-history");
    if (!runs.length) return;
    const W = 720, H = 200, L = 40, R = 12, T = 12, B = 28;
    const ns = "http://www.w3.org/2000/svg";
    const el = (tag, attrs, text) => {
      const e = document.createElementNS(ns, tag);
      for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
      if (text !== undefined) e.textContent = text;
      return e;
    };
    const x = (i) => L + (runs.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (runs.length - 1));
    const y = (v) => T + (1 - v) * (H - T - B);
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Drift share per run" });
    for (const v of [0, 0.25, 0.5, 0.75, 1]) {
      svg.append(el("line", { class: v === 0.5 ? "limit" : "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) }));
      svg.append(el("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }, `${v * 100}%`));
    }
    svg.append(el("polyline", { class: "line", points: runs.map((r, i) => `${x(i)},${y(r.drift_share)}`).join(" ") }));
    runs.forEach((r, i) => {
      const dot = el("circle", { class: `dot${r.drift_detected ? " bad" : ""}`, cx: x(i), cy: y(r.drift_share), r: 4.5 });
      const when = new Date(r.generated_at).toLocaleString();
      dot.append(el("title", {}, `${when}: ${Math.round(r.drift_share * 100)}% drifted, ${r.current_rows} requests`));
      svg.append(dot);
    });
    const first = new Date(runs[0].generated_at), last = new Date(runs[runs.length - 1].generated_at);
    svg.append(el("text", { x: L, y: H - 8 }, first.toLocaleString()));
    if (runs.length > 1) svg.append(el("text", { x: W - R, y: H - 8, "text-anchor": "end" }, last.toLocaleString()));
    box.replaceChildren(svg);
  }

  async function refreshMonitor() {
    fetch("api/monitoring/drift/history")
      .then((h) => (h.ok ? h.json() : []))
      .then(renderHistory)
      .catch(() => {});
    try {
      const m = await (await fetch("api/model")).json();
      $("m-version").textContent = fmtVersion(m.version);
      $("m-name").textContent = m.name;
    } catch { $("m-version").textContent = "–"; }
    const r = await fetch("api/monitoring/drift").catch(() => null);
    if (!r || !r.ok) {
      setBadge("wait", "Waiting");
      $("d-when").textContent = "No drift run yet";
      return;
    }
    const d = await r.json();
    $("d-when").textContent = `Checked ${new Date(d.generated_at).toLocaleTimeString()}`;
    $("d-rows").textContent = `${d.current_rows.toLocaleString()} requests in window`;
    if (d.status !== "ok") {
      setBadge("wait", "Collecting data");
      $("d-share").textContent = "–";
      return;
    }
    setBadge(d.drift_detected ? "bad" : "ok", d.drift_detected ? "Drift detected" : "Stable");
    $("d-share").textContent = `${Math.round(d.drift_share * 100)}%`;
    renderBars(d.columns);
    const frame = $("report");
    if (frame.hidden) {
      // Unhide first: the report measures its container at load and renders nothing in a display:none frame.
      frame.hidden = false;
      $("report-empty").hidden = true;
      frame.src = "api/monitoring/drift/report";
    }
  }

  async function pollStatus() {
    const s = $("api-status");
    try {
      const r = await fetch("api/ready");
      if (!r.ok) throw new Error();
      s.className = "status ok";
      s.lastElementChild.textContent = "model online";
    } catch {
      s.className = "status down";
      s.lastElementChild.textContent = "model offline";
    }
  }

  async function init() {
    await loadZones();
    const updPu = bindZone("pu", "pu-hint"), updDo = bindZone("do", "do-hint");
    setZone("pu", "East Harlem North");
    setZone("do", "Upper East Side North");
    updPu(); updDo();
    refreshDistance();
    initWhen();
    $("form").addEventListener("submit", submit);
    $("swap").addEventListener("click", () => {
      [$("pu").value, $("do").value] = [$("do").value, $("pu").value];
      updPu(); updDo();
    });
    $("manual").addEventListener("change", () => {
      $("manual-box").hidden = !manualOn();
      $("auto-dist").hidden = manualOn();
      if (manualOn()) $("dist").focus();
    });
    for (const b of document.querySelectorAll("[data-preset]")) {
      b.addEventListener("click", () => {
        const [a, c] = PRESETS[b.dataset.preset];
        setZone("pu", a); setZone("do", c);
        refreshDistance().then(() => $("form").requestSubmit());
      });
    }
    for (const t of document.querySelectorAll(".tab")) t.addEventListener("click", () => showTab(t.dataset.tab));
    window.addEventListener("hashchange", () => showTab(location.hash.slice(1)));
    showTab(location.hash.slice(1));
    pollStatus();
    setInterval(pollStatus, 20000);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
