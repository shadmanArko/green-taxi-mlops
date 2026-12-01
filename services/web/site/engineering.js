"use strict";
// Renders the Engineering page from data/*.json. No innerHTML anywhere: everything is built with
// createElement/textContent (strict CSP, no XSS surface).
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const $ = (id) => document.getElementById(id);

  function el(tag, props = {}, kids = []) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null) continue;
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else n.setAttribute(k, v);
    }
    for (const kid of [].concat(kids)) if (kid) n.append(kid);
    return n;
  }
  function sv(tag, props = {}, kids = []) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(props)) {
      if (k === "text") n.textContent = v;
      else if (k === "class") n.setAttribute("class", v);
      else n.setAttribute(k, v);
    }
    for (const kid of [].concat(kids)) if (kid) n.append(kid);
    return n;
  }

  let REPO = "";
  const gh = (path) => `${REPO}/${path.endsWith("/") ? "tree" : "blob"}/main/${path.replace(/\/$/, "")}`;
  const codeLink = (path) => el("a", { href: gh(path), target: "_blank", rel: "noopener", text: path.split("/").slice(-1)[0] || path });

  const ICONS = {
    clipboard: "M9 4h6a1 1 0 0 1 1 1v1h2a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h2V5a1 1 0 0 1 1-1zm0 3H7v12h10V7h-2M9 12h6M9 16h4",
    database: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.300-8-3zm0 0v6c0 1.700 3.600 3 8 3s8-1.300 8-3V6M4 12v6c0 1.700 3.600 3 8 3s8-1.300 8-3v-6",
    chart: "M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-8",
    loop: "M4 12a8 8 0 0 1 13.700-5.700L20 8.500M20 4v4.500h-4.500M20 12a8 8 0 0 1-13.700 5.700L4 15.500M4 20v-4.500h4.500",
    code: "M8 8l-5 4 5 4M16 8l5 4-5 4M14 5l-4 14",
    layout: "M4 5h16v14H4zM4 10h16M9 10v9",
    pulse: "M3 12h4l2-6 4 12 2-6h6",
    server: "M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01",
    shield: "M12 3l8 3v6c0 4.500-3.300 7.800-8 9-4.700-1.200-8-4.500-8-9V6zM9 12l2 2 4-4",
    check: "M5 12l4.500 4.500L19 7",
  };
  function icon(name) {
    return sv("svg", { viewBox: "0 0 24 24", width: 24, height: 24, "aria-hidden": "true" }, [
      sv("path", { d: ICONS[name] || ICONS.check, fill: "none", stroke: "currentColor", "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round" }),
    ]);
  }

  let REQS = [];
  let ADRS = new Map();
  const ownerLabel = (o) => ({ ML: "Data science", Data: "Data engineering", Web: "Front end", API: "Software engineering", "CI/CD": "DevOps & platform", DevOps: "DevOps & platform", Docs: "Documentation", Quality: "Quality", MLOps: "MLOps", Monitoring: "Monitoring", Security: "Security", Architecture: "Requirements & architecture" }[o] || o);

  // ---------------- hero ----------------
  function renderHero(eng, req) {
    const facts = $("facts");
    const total = req.functional.length + req.non_functional.length;
    const done = [...req.functional, ...req.non_functional].filter((r) => r.status === "done").length;
    const values = { requirements: String(total), adrs: String(req.counts.adrs), tests: String(req.counts.tests) };
    for (const f of eng.hero_facts) {
      const label = f.key === "requirements" && done < total ? `requirements, ${done} verified` : f.label;
      facts.append(el("div", { class: "fact" }, [el("b", { text: f.value ?? values[f.key] }), el("span", { text: label })]));
    }
    for (const s of ["Data", "Train", "Gate", "Ship", "Serve", "Watch"]) $("flow").append(el("li", { text: s }));
  }

  // ---------------- requirements ----------------
  function renderRequirements(req) {
    $("req-goal").textContent = req.goal;
    REQS = [...req.functional.map((r) => ({ ...r, kind: "functional" })), ...req.non_functional.map((r) => ({ ...r, kind: "non-functional" }))];
    const counts = {};
    for (const r of REQS) counts[r.status] = (counts[r.status] || 0) + 1;
    drawDonut(counts, REQS.length);
    const legend = $("req-legend");
    for (const [s, label] of [["done", "verified"], ["partial", "partly verified"], ["planned", "planned"]]) {
      if (counts[s]) legend.append(el("div", {}, [el("i", { class: s }), `${counts[s]} ${label}`]));
    }
    const filters = $("req-filters");
    const depts = [...new Set(REQS.map((r) => ownerLabel(r.owner)))]; // CI/CD and DevOps share one filter
    const defs = [["all", "All"], ["functional", "Functional"], ["non-functional", "Non-functional"], ...depts.map((d) => [`dept:${d}`, d])];
    for (const [key, text] of defs) {
      const b = el("button", { class: "chipbtn", type: "button", "aria-pressed": String(key === "all"), "data-f": key, text });
      b.addEventListener("click", () => setFilter(key));
      filters.append(b);
    }
    paintReqs("all");
  }

  function drawDonut(counts, total) {
    const svg = $("req-donut");
    const R = 46, C = 2 * Math.PI * R;
    svg.append(sv("circle", { cx: 60, cy: 60, r: R, fill: "none", stroke: "var(--line)", "stroke-width": 14 }));
    let offset = 0;
    for (const [s, color] of [["done", "var(--brand)"], ["partial", "var(--amber)"], ["planned", "var(--line)"]]) {
      if (!counts[s]) continue;
      const len = (counts[s] / total) * C;
      svg.append(sv("circle", { cx: 60, cy: 60, r: R, fill: "none", stroke: color, "stroke-width": 14, "stroke-dasharray": `${len} ${C - len}`, "stroke-dashoffset": -offset, transform: "rotate(-90 60 60)" }));
      offset += len;
    }
    svg.append(sv("text", { x: 60, y: 62, "text-anchor": "middle", "font-size": 26, "font-weight": 800, fill: "var(--ink)", text: String(counts.done || 0) }));
    svg.append(sv("text", { x: 60, y: 80, "text-anchor": "middle", "font-size": 10, fill: "var(--muted)", text: `of ${total} verified` }));
  }

  function setFilter(key) {
    for (const b of document.querySelectorAll("#req-filters .chipbtn")) b.setAttribute("aria-pressed", String(b.dataset.f === key));
    paintReqs(key);
  }

  function paintReqs(key) {
    const list = $("req-list");
    list.replaceChildren();
    const rows = REQS.filter((r) => key === "all" || r.kind === key || key === `dept:${ownerLabel(r.owner)}`);
    for (const r of rows) {
      const card = el("div", { class: `req ${r.kind === "non-functional" ? "nf" : ""}`, id: `req-${r.id}` }, [
        el("header", {}, [el("span", { class: "id", text: r.id }), el("span", { class: `badge-s ${r.status}`, text: r.status === "done" ? "verified" : r.status }), el("span", { class: "owner", text: ownerLabel(r.owner) })]),
        el("p", { text: r.title }),
        el("div", { class: "links" }, r.implemented_in.slice(0, 4).map((p) => codeLink(p))),
        el("div", { class: "evi", text: `Evidence: ${r.evidence.join(" · ")}` }),
      ]);
      list.append(card);
    }
  }

  function showReq(id) {
    setFilter("all");
    const card = $(`req-${id}`);
    if (!card) return;
    card.scrollIntoView({ block: "center", behavior: "smooth" });
    card.classList.add("flash");
    setTimeout(() => card.classList.remove("flash"), 1800);
  }

  // ---------------- departments ----------------
  function renderDepartments(eng) {
    const grid = $("dept-grid");
    for (const d of eng.departments) {
      const more = el("div", { class: "more", id: `dept-more-${d.id}`, hidden: "" }, [
        el("ul", {}, d.did.map((t) => el("li", { text: t }))),
        el("div", { class: "row" }, ["Covers:", ...d.reqs.map((id) => reqChip(id))]),
        d.adrs.length ? el("div", { class: "row" }, ["Decisions:", ...d.adrs.map((n) => adrLink(n))]) : null,
        el("div", { class: "row" }, ["Code:", el("span", { class: "links" }, d.code.map((p) => codeLink(p)))]),
      ]);
      const btn = el("button", { class: "toggle", type: "button", "aria-expanded": "false", "aria-controls": `dept-more-${d.id}`, text: "How it was done" });
      btn.addEventListener("click", () => {
        const open = more.hidden;
        more.hidden = !open;
        btn.setAttribute("aria-expanded", String(open));
        btn.textContent = open ? "Hide details" : "How it was done";
      });
      grid.append(el("article", { class: "dept" }, [
        el("div", { class: "head" }, [el("div", { class: "ico" }, icon(d.icon)), el("div", {}, [el("h3", { text: d.name }), el("p", { class: "tag", text: d.tagline })])]),
        el("div", { class: "chips" }, d.tech.map((t) => el("span", { class: "chip2", text: t }))),
        btn,
        more,
      ]));
    }
  }

  function reqChip(id) {
    const b = el("button", { class: "reqchip", type: "button", text: id, title: "Show this requirement" });
    b.addEventListener("click", () => showReq(id));
    return b;
  }
  function adrLink(n) {
    const a = ADRS.get(n);
    return a ? el("a", { class: "pill", href: gh(a.file), target: "_blank", rel: "noopener", title: a.title, text: `ADR-${String(n).padStart(4, "0")}` }) : null;
  }

  // ---------------- architecture ----------------
  const W = 164, H = 88;
  let COMPONENTS = [];
  let selected = null;

  function renderHLD(eng) {
    COMPONENTS = eng.components;
    const svg = $("hld");
    svg.append(sv("defs", {}, [sv("marker", { id: "arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 7, markerHeight: 7, orient: "auto-start-reverse" }, [sv("path", { d: "M0 0L10 5L0 10z", fill: "var(--muted)" })])]));
    svg.append(sv("rect", { class: "lane", x: 4, y: 22, width: 952, height: 288, rx: 16 }));
    svg.append(sv("text", { class: "lane-label", x: 24, y: 44, text: "Build time: laptop or CI" }));
    svg.append(sv("rect", { class: "lane lane-run", x: 4, y: 318, width: 952, height: 244, rx: 16 }));
    svg.append(sv("text", { class: "lane-label", x: 24, y: 340, text: "Run time: home lab" }));
    const byId = Object.fromEntries(COMPONENTS.map((c) => [c.id, c]));
    for (const [a, b, label] of eng.edges) drawEdge(svg, byId[a], byId[b], label);
    for (const c of COMPONENTS) {
      const lines = wrap(c.short, 25);
      const g = sv("g", { class: `node ${c.layer}`, tabindex: 0, role: "button", "aria-label": `${c.name}: ${c.short}. Open low-level design.`, "data-id": c.id }, [
        sv("rect", { x: c.x, y: c.y, width: W, height: H, rx: 12 }),
        sv("text", { class: "t", x: c.x + 14, y: c.y + 28, text: c.name }),
        ...lines.map((ln, i) => sv("text", { class: "s", x: c.x + 14, y: c.y + 47 + i * 14, text: ln })),
        sv("text", { class: "hint", x: c.x + 14, y: c.y + H - 8, text: "click for details" }),
      ]);
      g.addEventListener("click", () => select(c.id, true));
      g.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); select(c.id, true); } });
      svg.append(g);
    }
  }

  function wrap(text, max) {
    const out = [];
    let line = "";
    for (const w of text.split(" ")) {
      if ((line + " " + w).trim().length > max && line) { out.push(line); line = w; } else line = (line + " " + w).trim();
    }
    if (line) out.push(line);
    return out.slice(0, 2);
  }

  function drawEdge(svg, a, b, label) {
    let d, lx, ly;
    const ax = a.x + W / 2, ay = a.y + H / 2, bx = b.x + W / 2, by = b.y + H / 2;
    if (Math.abs(ay - by) < 10) {
      const right = bx > ax;
      const x1 = right ? a.x + W : a.x, x2 = right ? b.x : b.x + W;
      d = `M${x1} ${ay}H${x2}`; lx = (x1 + x2) / 2; ly = ay - 8;
    } else if (Math.abs(ax - bx) < 10) {
      const down = by > ay;
      const y1 = down ? a.y + H : a.y, y2 = down ? b.y : b.y + H;
      d = `M${ax} ${y1}V${y2}`; lx = ax + 6; ly = (y1 + y2) / 2;
    } else {
      d = `M${ax} ${a.y + H}V${by}H${b.x}`; lx = ax + 8; ly = by - 8;
    }
    const horizontal = Math.abs(ay - by) < 10;
    svg.append(sv("path", { class: "edge", d, "marker-end": "url(#arrow)" }, [sv("title", { text: label })]));
    // Short horizontal gaps have no room for text; their meaning is in the tooltip and the LLD.
    if (!horizontal) svg.append(sv("text", { class: "edge-label", x: lx, y: ly, "text-anchor": "start", text: label }));
  }

  function select(id, scroll) {
    const c = COMPONENTS.find((x) => x.id === id);
    if (!c) return;
    selected = id;
    for (const n of document.querySelectorAll("#hld .node")) n.classList.toggle("sel", n.dataset.id === id);
    renderLLD(c);
    history.replaceState(null, "", `#lld-${id}`);
    if (scroll) $("lld").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderLLD(c) {
    const box = $("lld");
    box.hidden = false;
    box.className = `card lld ${c.layer === "run" ? "run-layer" : ""}`;
    box.replaceChildren();
    const idx = COMPONENTS.findIndex((x) => x.id === c.id);
    const nav = el("div", { class: "nav" });
    for (const [label, j] of [["Previous", idx - 1], ["Next", idx + 1]]) {
      const target = COMPONENTS[(j + COMPONENTS.length) % COMPONENTS.length];
      const b = el("button", { class: "chipbtn", type: "button", text: `${label}: ${target.name}` });
      b.addEventListener("click", () => select(target.id, false));
      nav.append(b);
    }
    box.append(
      el("div", { class: "lhead" }, [el("span", { class: `layer ${c.layer}`, text: c.layer === "run" ? "Run time" : "Build time" }), el("h3", { text: c.name }), nav]),
      el("p", { class: "purpose", text: c.purpose }),
      el("h4", { text: "How it works, step by step" }),
      el("ol", { class: "steps" }, c.steps.map((s) => el("li", { text: s }))),
      el("div", { class: "lgrid" }, [
        el("div", {}, [el("h4", { text: "Interfaces and contracts" }), el("dl", { class: "kv" }, c.interfaces.map(([k, v]) => el("div", {}, [el("dt", { text: k }), el("dd", { text: v })])))]),
        el("div", {}, [el("h4", { text: "Key numbers and settings" }), el("dl", { class: "kv" }, c.params.map(([k, v]) => el("div", {}, [el("dt", { text: k }), el("dd", { text: v })])))]),
      ]),
      el("h4", { text: "What happens when things go wrong" }),
      el("table", { class: "fail" }, [el("tbody", {}, c.failure.map(([k, v]) => el("tr", {}, [el("td", { text: k }), el("td", { text: v })])))]),
      el("h4", { text: "Requirements, decisions, tests and code" }),
      el("div", { class: "qrow" }, [...c.reqs.map((id) => reqChip(id)), ...c.adrs.map((n) => adrLink(n))]),
      el("div", { class: "qrow" }, c.tests.map((t) => el("span", { class: "testname", text: t }))),
      el("div", { class: "links" }, c.code.map((p) => codeLink(p))),
    );
  }

  // ---------------- results ----------------
  function bars(svg, rows, { max, unit = "", labelW = 150, cls = () => "" }) {
    const barH = 24, gap = 16, x0 = labelW + 8, wMax = 460 - x0 - 60;
    rows.forEach((r, i) => {
      const y = 10 + i * (barH + gap);
      svg.append(sv("text", { class: "barlabel", x: 0, y: y + 17, text: r.name }));
      svg.append(sv("rect", { class: `bar ${cls(r)}`, x: x0, y, width: Math.max(2, (r.value / max) * wMax), height: barH, rx: 5 }));
      svg.append(sv("text", { class: "barval", x: x0 + (r.value / max) * wMax + 8, y: y + 17, text: `${r.value.toFixed(2)}${unit}` }));
    });
    return 10 + rows.length * (barH + gap);
  }

  function renderResults(eng) {
    const r = eng.results;
    const svg = $("chart-models");
    const rows = r.models.map((m) => ({ name: m.name, value: m.rmse }));
    bars(svg, rows, { max: 10, cls: (x) => (x.name.startsWith("Mean") ? "dim" : "") });
    const x0 = 158, wMax = 460 - x0 - 60;
    const mx = x0 + (r.with_true_distance.rmse / 10) * wMax;
    svg.append(sv("line", { class: "marker", x1: mx, x2: mx, y1: 4, y2: 140 }));
    svg.append(sv("text", { class: "note", x: 0, y: 160, text: `Dashed line: ${r.with_true_distance.rmse.toFixed(2)} min when the real metered distance is supplied.` }));
    svg.append(sv("text", { class: "note", x: 0, y: 176, text: "Mean baseline always predicts the average trip." }));

    const s2 = $("chart-slices");
    const rows2 = [
      ...r.by_source.map((x) => ({ name: `${x.name} (${Math.round(x.share * 100)}%)`, value: x.rmse, kind: x.name.startsWith("Map") ? "warn" : "" })),
      ...r.by_band.map((x) => ({ name: x.name, value: x.rmse, kind: x.name.startsWith("Long") ? "warn" : "run" })),
    ];
    bars(s2, rows2, { max: 10, labelW: 170, cls: (x) => x.kind });

    const ops = r.operations;
    const tiles = [
      [`${ops.p95_ms.toFixed(0)} ms`, "p95 prediction latency on the home lab"],
      [`${ops.idle_mb} MB`, "memory while nobody is using it"],
      [`${ops.cold_s.toFixed(1)} s`, "first request after sleeping"],
      [`${ops.image_gb_before.toFixed(1)} → ${ops.image_gb_after.toFixed(1)} GB`, "API image size after trimming"],
    ];
    for (const [v, l] of tiles) $("ops").append(el("div", { class: "fact" }, [el("b", { text: v }), el("span", { text: l })]));
  }

  // ---------------- stack & journey ----------------
  function renderStack(eng) {
    for (const g of eng.tech) {
      $("stack-grid").append(el("div", { class: "stack-group" }, [el("h3", { text: g.group }), el("ul", {}, g.items.map((i) => el("li", {}, [el("b", { text: i.name }), el("span", { text: i.why })])))]));
    }
  }
  function renderTimeline(eng) {
    for (const t of eng.timeline) {
      $("timeline").append(el("li", {}, [el("span", { class: "ph", text: t.phase }), el("h3", { text: t.title }), el("p", { text: t.summary })]));
    }
  }

  async function init() {
    const [eng, req] = await Promise.all([fetch("data/engineering.json").then((r) => r.json()), fetch("data/requirements.json").then((r) => r.json())]);
    REPO = eng.repo;
    ADRS = new Map(req.adrs.map((a) => [a.n, a]));
    for (const id of ["gh-top", "gh-hero", "gh-end"]) $(id).href = REPO;
    $("docs-end").href = gh("docs/model-card.md");
    renderHero(eng, req);
    renderRequirements(req);
    renderDepartments(eng);
    renderHLD(eng);
    renderResults(eng);
    renderStack(eng);
    renderTimeline(eng);
    const m = location.hash.match(/^#lld-(.+)$/);
    if (m) select(m[1], true);
    window.addEventListener("hashchange", () => { const h = location.hash.match(/^#lld-(.+)$/); if (h && h[1] !== selected) select(h[1], true); });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
