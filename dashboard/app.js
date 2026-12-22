/* Sponsor Scout dashboard. Plain JS, no libraries. Data comes from data.js (window.DATA), exported by src/export_dashboard.py */
const D = window.DATA;
const C = { s1: "#2a78d6", s2: "#eb6834", s3: "#1baf7a", s4: "#eda100", s5: "#e87ba4", other: "#b4b2aa",
            neg: "#d14a4a", mid: "#d9d7d0", pos: "#2a78d6" };
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmtSubs = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : Math.round(n / 1e3) + "k";
const dash = v => (v === null || v === undefined || v === "" ? "–" : v);
const statusClass = s => "b-" + String(s).split(" ")[0];

/* ---------- tabs ---------- */
function show(tab) {
  $$(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".panel").forEach(p => p.classList.toggle("active", p.id === tab));
  history.replaceState(null, "", "#" + tab);
  window.scrollTo({ top: 0 });
}
$$(".tabs button").forEach(b => b.addEventListener("click", () => show(b.dataset.tab)));
document.addEventListener("click", e => { const g = e.target.closest("[data-goto]"); if (g) { e.preventDefault(); show(g.dataset.goto); } });

/* ---------- tooltip ---------- */
const tip = $("#tip");
document.addEventListener("mousemove", e => {
  const t = e.target.closest("[data-tip]");
  if (!t) { tip.classList.remove("show"); return; }
  tip.innerHTML = t.dataset.tip;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - 290) + "px";
  tip.style.top = (e.clientY + 14) + "px";
  tip.classList.add("show");
});

/* ---------- chart helpers (horizontal bars drawn in HTML) ---------- */
function legend(items) {
  return `<div class="hc-legend">${items.map(([c, l]) => `<span><i style="background:${c}"></i>${esc(l)}</span>`).join("")}</div>`;
}
function stackH(el, rows, { max, legendItems, labelWidth = 150, axisAt } = {}) {
  max = max ?? Math.max(...rows.map(r => r.segs.reduce((a, s) => a + s.v, 0))) * 1.5;   // room for the value label
  el.style.setProperty("--lw", labelWidth + "px");
  el.innerHTML = (legendItems ? legend(legendItems) : "") + rows.map(r => {
    let left = 0;
    const segs = r.segs.map(s => {
      const w = (s.v / max) * 100, html = `<div class="hc-seg" style="left:${left}%;width:${w}%;background:${s.c}" data-tip="${esc(s.tip)}"></div>`;
      left += w; return html;
    }).join("");
    const axis = axisAt !== undefined ? `<div class="hc-axis" style="left:${(axisAt / max) * 100}%"></div>` : "";
    return `<div class="hc-row"><div class="hc-label" title="${esc(r.label)}">${esc(r.label)}</div>
      <div class="hc-track">${axis}${segs}<div class="hc-val" style="left:${left}%">${esc(r.text ?? "")}</div></div></div>`;
  }).join("");
}
function divergeH(el, rows, { labelWidth = 170 } = {}) {
  // rows: {label, neg, neu, pos, n}; neutral is split around the centre line
  el.style.setProperty("--lw", labelWidth + "px");
  el.innerHTML = legend([[C.neg, "Negative"], [C.mid, "Neutral"], [C.pos, "Positive"]]) + rows.map(r => {
    const half = 45, sc = v => (v / 100) * half;  // each side gets 45% of the track
    const c = 50, nl = c - sc(r.neu / 2) - sc(r.neg), ml = c - sc(r.neu / 2);
    const t = `${esc(r.label)}: ${r.pos}% positive · ${r.neu}% neutral · ${r.neg}% negative (${r.n} comments)`;
    return `<div class="hc-row"><div class="hc-label">${esc(r.label)} <span class="sub" style="display:inline">(n=${r.n})</span></div><div class="hc-track">
      <div class="hc-axis" style="left:50%"></div>
      <div class="hc-seg" style="left:${nl}%;width:${sc(r.neg)}%;background:${C.neg}" data-tip="${t}"></div>
      <div class="hc-seg" style="left:${ml}%;width:${sc(r.neu)}%;background:${C.mid}" data-tip="${t}"></div>
      <div class="hc-seg" style="left:${c + sc(r.neu / 2)}%;width:${sc(r.pos)}%;background:${C.pos}" data-tip="${t}"></div>
      <div class="hc-val" style="right:${100 - nl}%">${r.neg}%</div><div class="hc-val" style="left:${c + sc(r.neu / 2) + sc(r.pos)}%">${r.pos}%</div>
    </div></div>`;
  }).join("");
}
function ciH(el, rows, { min = -65, max = 15, labelWidth = 210 } = {}) {
  const x = v => ((v - min) / (max - min)) * 100;
  el.style.setProperty("--lw", labelWidth + "px");
  el.innerHTML = rows.map(r => {
    const t = `${esc(r.label)}: ${r.est > 0 ? "+" : ""}${r.est}% views (95% range ${r.lo}% to ${r.hi}%)`;
    return `<div class="hc-row" style="margin:18px 0"><div class="hc-label">${esc(r.label)}</div><div class="hc-track">
      <div class="hc-axis" style="left:${x(0)}%"></div>
      <div class="hc-line" style="left:${x(r.lo)}%;width:${x(r.hi) - x(r.lo)}%" data-tip="${t}"></div>
      <div class="hc-dot" style="left:${x(r.est)}%" data-tip="${t}"></div>
      <div class="hc-val" style="left:${x(r.est)}%;top:-18px;font-weight:700;transform:translateX(-50%)">${r.est > 0 ? "+" : ""}${r.est}%</div>
    </div></div>`;
  }).join("") + `<div class="hc-note" style="margin-left:${labelWidth + 10}px">Dashed line = the creator's usual views (0%). Hover for the range.</div>`;
}

/* ---------- compact tables: first n rows, then a Show all button ---------- */
function compact(table, n, noun) {
  const wrap = table.closest(".table-wrap"), rows = $$("tbody tr", table);
  if (wrap.nextElementSibling?.classList.contains("show-all")) wrap.nextElementSibling.remove();
  if (rows.length <= n) return;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "show-all";
  const draw = () => {
    const open = wrap.dataset.open === "1";
    rows.forEach((r, i) => { r.hidden = !open && i >= n; });
    btn.textContent = open ? "Show fewer ▴" : `Show all ${rows.length} ${noun} ▾`;
    btn.setAttribute("aria-expanded", open);
  };
  btn.addEventListener("click", () => {
    wrap.dataset.open = wrap.dataset.open === "1" ? "0" : "1"; draw();
    if (wrap.dataset.open === "0") wrap.scrollIntoView({ block: "center" });
  });
  wrap.after(btn); draw();
}

/* ---------- overview ---------- */
function formatText(f) {
  const v = f.view_effect_vs_unsponsored;
  return `videos entirely about a sponsor get about ${Math.abs(v.dedicated_video_pct)}% fewer views than the creator's usual. A short ad read gets about ${Math.abs(v.ad_segment_pct)}% fewer, ${
    v.ad_segment_clear_difference ? "a clear but smaller drop" : "too small a gap to be sure of"}.`;
}
function overview() {
  const f = D.overview.facts;
  $("#client-chip").innerHTML = `Demo client: <b>${esc(D.overview.client)}</b> (fictional) · ${esc(D.overview.client_description)}`;
  $("#client-line").innerHTML = `Demo client: <b>${esc(D.overview.client)}</b>, a fictional ${esc(D.overview.client_description)}. Competitors: ${D.overview.competitors.map(esc).join(", ")}.`;
  const k = [
    [f.sponsorship_rate.pct_sponsored + "%", `of ${f.dataset.long_form_videos.toLocaleString()} long-form tech videos carry paid promotion`],
    [f.sponsors.brands, `brands bought ${f.sponsors.sponsorships.toLocaleString()} sponsor slots in 6 months`],
    [f.view_effect_vs_unsponsored.dedicated_video_pct + "%", "views on whole sponsored videos vs the creator's usual (ad segments: no clear drop)"],
    [f.sponsorship_rate.named_sponsor_but_paid_box_not_ticked_pct + "%", "named a sponsor but didn't tick YouTube's paid-promotion box"],
  ];
  $("#kpis").innerHTML = k.map(([v, l]) => `<div class="kpi"><div class="v">${esc(v)}</div><div class="l">${esc(l)}</div></div>`).join("");
  const crowd = f.most_crowded_creators[0];
  const ft = formatText(f); $("#format-takeaway").textContent = ft[0].toUpperCase() + ft.slice(1);
  $("#refreshed").textContent = `View counts last updated ${D.overview.refreshed}.`;
  const comp = D.competitors.summary.filter(c => c.creators).sort((a, b) => b.videos - a.videos)[0];
  $("#findings").innerHTML = [
    `<b>Format matters:</b> ${formatText(f)}`,
    `<b>AI tools are the new big sponsor</b> (${f.sponsors.ai_tool_pct}% of sponsor reads); VPNs, the "classic" YouTube sponsor, are only ${f.sponsors.vpn_security_pct}%.`,
    `<b>Audiences differ:</b> developer viewers are the warmest to sponsors (${f.viewer_reception_pct.developer.positive}% positive); AI-channel viewers push back most (${f.viewer_reception_pct.ai.negative}% negative).`,
    `<b>Competitors crowd onto the same creators:</b> ${esc(crowd.creator)} had ${crowd.ai_tool_sponsors_6m} AI-tool sponsors in 6 months, and ranks ${crowd.overall_shortlist_rank} of ${crowd.out_of} on fit.`,
    `<b>For ${esc(D.overview.client)}:</b> ${esc(comp.competitor)} is the only rival buying YouTube at scale (${comp.creators} creators); ${D.creators.filter(c => c.status === "Available").length} good-fit creators are still available.`,
  ].map(x => `<li>${x}</li>`).join("");
}

/* ---------- creators ---------- */
const STATUS_ORDER = ["Available", "Worked with a competitor", "Unproven", "Crowded", "With a competitor recently", "Not a fit for this client"];
const STATUS_HELP = { "Available": "good fit, no competitor deal in 60 days", "Worked with a competitor": "open to this kind of product",
  "Unproven": "promising, not enough data", "Crowded": "8+ AI-tool sponsors in 6 months", "With a competitor recently": "competitor deal in the last 60 days",
  "Not a fit for this client": "outside the client's audience" };
let sortKey = "status", sortDir = 1;
function creators() {
  const segs = [...new Set(D.creators.map(c => c.segment))];
  $("#c-segment").innerHTML += segs.map(s => `<option>${esc(s)}</option>`).join("");
  $("#c-status").innerHTML += STATUS_ORDER.map(s => `<option>${esc(s)}</option>`).join("");
  $("#status-legend").innerHTML = STATUS_ORDER.map(s => `<span><span class="badge ${statusClass(s)}">${esc(s)}</span> ${esc(STATUS_HELP[s])}</span>`).join("");
  $("#c-more").addEventListener("change", e => $("#c-table").classList.toggle("compact", !e.target.checked));
  ["#c-search", "#c-segment", "#c-status"].forEach(id => $(id).addEventListener("input", renderCreators));
  $$("#c-table th[data-sort]").forEach(th => th.addEventListener("click", () => {
    sortDir = sortKey === th.dataset.sort ? -sortDir : (th.classList.contains("num") ? -1 : 1); sortKey = th.dataset.sort; renderCreators();
  }));
  renderCreators();
}
function renderCreators() {
  const q = $("#c-search").value.toLowerCase(), seg = $("#c-segment").value, st = $("#c-status").value;
  const rows = D.creators.filter(c => (!q || (c.name + c.handle).toLowerCase().includes(q)) && (!seg || c.segment === seg) && (!st || c.status === st));
  rows.sort((a, b) => {
    if (sortKey === "status") return (STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status)) * sortDir || (b.fit ?? -1) - (a.fit ?? -1);
    const x = a[sortKey], y = b[sortKey];
    if (x === null || x === undefined) return 1; if (y === null || y === undefined) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
  });
  $("#c-table tbody").innerHTML = rows.map(c => `<tr data-h="${esc(c.handle)}">
    <td><b>${esc(c.name)}</b><span class="sub">${esc(c.handle)}${c.source !== "tracked" ? " · found via competitors" : ""}</span></td>
    <td class="num">${fmtSubs(c.subscribers)}</td><td>${esc(c.segment)}</td>
    <td><span class="badge ${statusClass(c.status)}">${esc(c.status)}</span></td>
    <td class="num">${dash(c.fit)}</td><td class="num more">${c.pct_sponsored != null ? c.pct_sponsored + "%" : "–"}</td>
    <td class="num">${c.viewers_positive_pct != null ? c.viewers_positive_pct + "%" : "–"}</td>
    <td class="more">${esc(dash(c.ad_segment_views))}</td><td class="more">${esc(dash(c.brand_video_views))}</td><td class="more">${esc(dash(c.last_competitor_deal))}</td></tr>`).join("");
  $$("#c-table tbody tr").forEach(tr => tr.addEventListener("click", () => profile(tr.dataset.h)));
  compact($("#c-table"), 10, "creators");
}
function profile(handle) {
  const c = D.creators.find(x => x.handle === handle);
  const labels = { reach: "Reach", engagement: "Engagement", reception: "Viewers like ads", ad_tolerance: "Ad tolerance", availability: "Availability", consistency: "Consistency" };
  const bars = Object.entries(labels).map(([k, l]) => {
    const v = c.scores?.[k];
    return `<div class="row"><span>${l}</span><div class="track">${v != null ? `<div class="fill" style="width:${v}%"></div>` : ""}</div><span>${v ?? "–"}</span></div>`;
  }).join("");
  const comp = D.competitors.activity.filter(a => a.handle === c.handle || a.channel === c.name);
  $("#drawer-body").innerHTML = `
    <h2>${esc(c.name)}</h2>
    <p class="muted">${esc(c.handle)} · ${fmtSubs(c.subscribers)} subscribers · ${esc(c.segment)}${c.country ? " · " + esc(c.country) : ""}</p>
    <p><span class="badge ${statusClass(c.status)}">${esc(c.status)}</span> <span class="muted">${esc(STATUS_HELP[c.status] || "")}</span></p>
    <a class="btn" href="https://www.youtube.com/${esc(c.handle)}" target="_blank" rel="noopener">Open channel ↗</a>
    <div class="kv">
      <div><b>${dash(c.fit)}</b>Fit score (0–100)</div>
      <div><b>${c.pct_sponsored != null ? c.pct_sponsored + "%" : "–"}</b>of videos sponsored</div>
      <div><b>${esc(dash(c.ad_segment_views))}</b>Ad segment views vs usual</div>
      <div><b>${esc(dash(c.brand_video_views))}</b>Brand video views vs usual</div>
      <div><b>${c.viewers_positive_pct != null ? c.viewers_positive_pct + "%" : "–"}</b>viewer comments about ads that are positive</div>
      <div><b>${dash(c.distinct_sponsors)}</b>different sponsors in 6 months</div>
    </div>
    ${c.source === "tracked" ? `<h3>Fit score breakdown</h3><div class="bars">${bars}</div>` : `<p class="muted">Found by searching for the client's competitors, so only their competitor deal is measured.</p>`}
    ${c.recent_sponsors?.length ? `<h3 class="mt">Recent sponsors</h3><table class="data small"><tbody>${c.recent_sponsors.map(s =>
      `<tr><td>${esc(s.date)}</td><td><b>${esc(s.brand)}</b></td><td class="muted">${esc(s.category)}</td></tr>`).join("")}</tbody></table>` : ""}
    ${comp.length ? `<h3 class="mt">Deals with ${esc(D.competitors.client)}'s competitors</h3><table class="data small"><tbody>${comp.map(a =>
      `<tr><td>${esc(a.published)}</td><td><b>${esc(a.competitor)}</b></td><td>${esc(a.deal_type.replace("_", " / "))}</td><td class="num">${a.perf_index != null ? a.perf_index + "×" : "too new"}</td></tr>`).join("")}</tbody></table>` : ""}`;
  $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false");
}
$("#drawer .close").addEventListener("click", () => { $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") $("#drawer .close").click(); });

/* ---------- competitors ---------- */
function competitors() {
  const K = D.competitors, compColor = {}; K.competitors.forEach((c, i) => compColor[c] = [C.s1, C.s2, C.s3, C.s4, C.s5][i % 5]);
  $("#comp-title").textContent = `Competitors of ${K.client}`;
  const nw = K.new_7d.length ? K.new_7d : K.new_30d;
  $("#newbox").innerHTML = `<b>🆕 New ${K.new_7d.length ? "this week" : "this month"}:</b> ` + (nw.length ? nw.map(d =>
    `${esc(d.competitor)} → <b>${esc(d.creator)}</b> (${esc(d.subscribers)}, ${esc(d.deal)}, ${esc(d.date)})`).join(" · ") : "no new competitor deals.");
  const sum = [...K.summary].sort((a, b) => (b.creators || 0) - (a.creators || 0));
  const counts = c => { const a = K.activity.filter(x => x.competitor === c), seen = {};
    a.forEach(x => seen[x.channel] = x.deal_type); const v = Object.values(seen);
    return { sp: v.filter(x => x === "sponsored").length, af: v.filter(x => x !== "sponsored").length }; };
  stackH($("#ch-reach"), sum.map(s => { const n = counts(s.competitor); return { label: s.competitor,
    text: n.sp + n.af ? `${n.sp + n.af} creator${n.sp + n.af === 1 ? "" : "s"}` : "none found on YouTube",
    segs: [{ v: n.sp, c: C.s1, tip: `${s.competitor}: ${n.sp} paid sponsorships` }, { v: n.af, c: C.s3, tip: `${s.competitor}: ${n.af} affiliate / partner links` }] }; }),
    { legendItems: [[C.s1, "Paid sponsorship"], [C.s3, "Affiliate / partner link"]], labelWidth: 100 });
  $("#comp-summary").innerHTML = sum.map(s => s.creators ? `<div class="comp"><b class="name">${esc(s.competitor)}</b>: ${s.creators} creator${s.creators > 1 ? "s" : ""} (${esc(s.size_range)}), mostly ${esc(s.niches)}, ${esc(s.deal)}.<br>
      <span class="muted">Typical deal: ${esc(s.offers)} · views vs usual: ${s.views_vs_usual ?? "–"}× · ${esc(s.reaction)}</span><br><span class="muted">e.g. ${esc(s.creator_list)}</span></div>`
    : `<div class="comp"><b class="name">${esc(s.competitor)}</b>: <span class="muted">not sponsoring on YouTube right now.</span></div>`).join("");
  const res = {}; K.activity.filter(a => a.perf_index != null).forEach(a => { const k = a.channel + "|" + a.competitor; (res[k] = res[k] || []).push(a.perf_index); });
  const rows = Object.entries(res).map(([k, v]) => { const [ch, comp] = k.split("|"); const m = v.sort((a, b) => a - b)[Math.floor(v.length / 2)];
    return { label: `${ch} (${comp})`, m, comp, n: v.length }; }).sort((a, b) => b.m - a.m);
  stackH($("#ch-results"), rows.map(r => ({ label: r.label, text: r.m.toFixed(1) + "×",
    segs: [{ v: Math.min(r.m, 3), c: compColor[r.comp], tip: `${r.label}: ${r.m.toFixed(2)}× the creator's usual views (${r.n} video${r.n > 1 ? "s" : ""})` }] })),
    { max: 3.4, axisAt: 1, labelWidth: 230, legendItems: K.competitors.filter(c => rows.some(r => r.comp === c)).map(c => [compColor[c], c]) });
  $("#act-table tbody").innerHTML = K.activity.map(a => `<tr><td>${esc(a.published)}</td><td><b>${esc(a.competitor)}</b></td>
    <td>${esc(a.channel)}<span class="sub">${fmtSubs(a.subscribers)}${a.source === "discovered" ? " · found via search" : ""}</span></td><td>${esc(a.niche)}</td>
    <td>${esc(a.deal_type.replace("_", " / "))}</td><td class="num">${a.perf_index != null ? a.perf_index + "×" : "too new"}</td>
    <td><a href="https://www.youtube.com/watch?v=${esc(a.video_id)}" target="_blank" rel="noopener">${esc((a.title || "").slice(0, 60))}</a></td></tr>`).join("");
  compact($("#act-table"), 8, "sponsorships");
  $("#watch").innerHTML = `<b>⚠️ Watch out:</b> ${esc(K.watch_out)}`;
}

/* ---------- market ---------- */
function market() {
  const M = D.market;
  ciH($("#ch-format"), M.format_effect.map(r => ({ label: r.label, est: Math.round(r.effect_pct), lo: Math.round(r.ci_low_pct), hi: Math.round(r.ci_high_pct) })));
  const tone = (rows, key) => { const g = {}; rows.forEach(r => { (g[r[key]] = g[r[key]] || { negative: 0, neutral: 0, positive: 0 })[r.tone] += r.n; });
    return Object.entries(g).map(([label, t]) => { const n = t.negative + t.neutral + t.positive;
      return { label, n, neg: Math.round(100 * t.negative / n), neu: Math.round(100 * t.neutral / n), pos: Math.round(100 * t.positive / n) }; }); };
  divergeH($("#ch-reception"), tone(M.reception_by_segment, "segment").sort((a, b) => (b.pos - b.neg) - (a.pos - a.neg)), { labelWidth: 150 });
  const cats = ["AI tool", "Dev tool", "Hardware", "Hosting / cloud", "Productivity SaaS"], cc = [C.s1, C.s2, C.s3, C.s4, C.s5, C.other];
  stackH($("#ch-catseg"), M.segments.map(seg => { const r = M.category_by_segment.filter(x => x.segment === seg), tot = r.reduce((a, x) => a + x.n, 0);
    const val = c => r.filter(x => c === "Other" ? !cats.includes(x.category) : x.category === c).reduce((a, x) => a + x.n, 0);
    return { label: seg, segs: [...cats, "Other"].map((c, i) => ({ v: 100 * val(c) / tot, c: cc[i], tip: `${seg}: ${c} ${Math.round(100 * val(c) / tot)}% of sponsor reads` })) }; }),
    { max: 100, labelWidth: 110, legendItems: [...cats, "Other"].map((c, i) => [cc[i], c]) });
  stackH($("#ch-brands"), M.top_brands.slice(0, 12).map(b => ({ label: b.brand, text: `${b.creators} creators · ${b.videos} videos`,
    segs: [{ v: b.creators, c: C.s1, tip: `${b.brand} (${b.category}): ${b.creator_list}` }] })), { labelWidth: 120 });
  const rxCats = [...new Set(M.brand_reactions.map(r => r.category))];
  $("#rx-cat").innerHTML = rxCats.map(c => `<option ${c === "AI tool" ? "selected" : ""}>${esc(c)}</option>`).join("");
  const drawRx = () => divergeH($("#ch-brandrx"), tone(M.brand_reactions.filter(r => r.category === $("#rx-cat").value), "brand")
    .filter(r => r.n >= 10).sort((a, b) => (b.pos - b.neg) - (a.pos - a.neg)), { labelWidth: 170 });
  $("#rx-cat").addEventListener("input", drawRx); drawRx();
  const names = { none_stated: "No deal stated", percent_off: "% off", promo_code: "Promo code", free_trial: "Free trial", limited_time: "Limited time",
    free_download_or_plan: "Free plan / download", free_credits: "Free credits", money_off: "$ off", giveaway: "Giveaway" };
  const tot = M.offers.find(o => o.offer === "none_stated") ? M.top_brands && M.offers.reduce((a, o) => Math.max(a, o.n), 0) : 1;
  stackH($("#ch-offers"), M.offers.map(o => ({ label: names[o.offer] || o.offer, text: o.n.toLocaleString(),
    segs: [{ v: o.n, c: o.offer === "none_stated" ? C.other : C.s1, tip: `${names[o.offer]}: ${o.n} sponsor reads` }] })), { labelWidth: 130 });
  $("#rate-table").innerHTML = `<table class="data small"><thead><tr><th>Creator type</th><th class="num">Videos sponsored</th><th class="num">Sponsor named, box not ticked</th></tr></thead><tbody>${
    M.sponsor_rate_by_segment.map(r => `<tr><td>${esc(r.segment)}</td><td class="num">${Math.round(100 * r.sponsored / r.videos)}% of ${r.videos}</td><td class="num">${r.gap_pct}%</td></tr>`).join("")}</tbody></table>`;
}

/* ---------- categories + digest ---------- */
function categories() {
  $("#cat-grid").innerHTML = [...D.categories].sort((a, b) => b.sponsorships - a.sponsorships).map(c => `<div class="cat"><h3>${esc(c.name)}</h3>
    <div class="n">${c.sponsorships} creator–brand pairs</div><p class="muted">${esc(c.definition)}</p>
    <div class="chips">${c.examples.map(e => `<span class="chip">${esc(e)}</span>`).join("")}</div></div>`).join("");
  const d = D.overview.digest;
  $("#digest-meta").innerHTML = `What ${esc(D.overview.client)} would receive: a <b>${esc(d.cadence)}</b> update for ${esc(d.period)}.
    Weekly when competitors make 3+ moves in a week, otherwise monthly. Subject line: “${esc(d.subject)}”`;
}

overview(); creators(); competitors(); market(); categories();
const start = location.hash.slice(1); if (start && $("#" + start)?.classList.contains("panel")) show(start);

/* ---------- live run ---------- */
const liveStatus = (html, err = false) => { const el = $("#live-status"); el.innerHTML = html; el.classList.toggle("err", err); };
function renderRun(r) {
  const sum = r.summary || [], sp = r.sponsorships || [];
  const card = s => s.creators ? `<div class="comp-card"><b>${esc(s.competitor)}</b><div class="big">${s.creators} creator${s.creators > 1 ? "s" : ""}</div>
      ${s.paid} paid · ${s.affiliate} affiliate · ${esc(s.size_range)} subscribers<br><span class="muted">Mostly ${esc(s.niches || "")}</span><br>
      Views vs creator's usual: <b>${s.views_vs_usual != null ? s.views_vs_usual + "×" : "not enough unbiased data"}</b>
      <span class="muted">(${s.views_sample} newest-first video${s.views_sample === 1 ? "" : "s"})</span><br>
      <span class="muted">Viewers: ${esc(s.reaction)}</span></div>`
    : `<div class="comp-card"><b>${esc(s.competitor)}</b><div class="big">0</div><span class="muted">No YouTube sponsorships found in the last 90 days.</span></div>`;
  $("#live-result").innerHTML = `
    <div class="card"><h3>Results for ${esc(r.brand)}${r.description ? ` <span class="muted">(${esc(r.description)})</span>` : ""}</h3>
      <p class="muted">${r.competitors.length ? `Competitors: ${r.competitors.map(esc).join(", ")} · ` : ""}run ${esc(r.run_id)} · ${r.cost ? `${r.cost.seconds}s, ${r.cost.youtube_units} YouTube units, ${r.cost.claude_calls} small AI checks` : ""}</p>
      ${(r.suggested || []).length ? `<div class="newbox"><b>We picked these competitors for you.</b> Not quite right? Run it again with your own.
        <ul class="findings" style="margin:6px 0 0">${r.suggested.map(c => `<li><b>${esc(c.name)}</b>: ${esc(c.why)}${c.tracked_creators_sponsored ? ` <span class="muted">(already sponsors ${c.tracked_creators_sponsored} of our 42 tracked creators)</span>` : ""}</li>`).join("")}</ul>
        <span class="muted">Suggested by AI from the product description, so check them.</span></div>` : ""}
      ${r.note ? `<p><b>${esc(r.note)}</b></p>` : ""}
      <div class="comp-cards">${sum.map(card).join("")}</div>
      <div class="hchart" id="live-chart"></div></div>
    ${sp.length ? `<div class="card"><h3>Every sponsorship found (${sp.length})</h3><div class="table-wrap"><table class="data"><thead><tr>
      <th>Date</th><th>Competitor</th><th>Creator</th><th>Niche</th><th>Deal</th><th class="num">Views vs usual</th><th class="num">Viewer comments</th><th>Video</th></tr></thead><tbody>
      ${sp.map(s => `<tr><td>${esc(s.published)}</td><td><b>${esc(s.competitor)}</b></td><td>${esc(s.creator)}<span class="sub">${fmtSubs(s.subscribers)}</span></td>
        <td>${esc(s.niche)}</td><td>${esc((s.deal_type || "").replace("_", " / "))}</td>
        <td class="num">${s.views_vs_usual != null ? s.views_vs_usual + "×" + (s.unbiased_sample ? "" : " *") : "too new / few"}</td>
        <td class="num">${s.comments ? `${s.positive}+ / ${s.negative}−` : "–"}</td>
        <td><a href="https://www.youtube.com/watch?v=${esc(s.video_id)}" target="_blank" rel="noopener">${esc((s.title || "").slice(0, 55))}</a></td></tr>`).join("")}
      </tbody></table></div>
      <p class="foot">* Found by "most relevant" search, which favours popular videos, so it's shown but not used for the competitor's typical result. Views vs usual needs the video to be 14+ days old and the creator to have 6+ recent videos.</p></div>` : ""}
    ${(r.still_free || []).length ? `<div class="card"><h3>Tracked creators none of these competitors have sponsored</h3>
      <p class="muted">From the 42 tech creators Sponsor Scout tracks, ranked by fit score.</p>
      <div class="table-wrap"><table class="data"><thead><tr><th>Creator</th><th>Segment</th><th class="num">Subscribers</th><th class="num">Fit</th><th class="num">Videos sponsored</th></tr></thead><tbody>
      ${r.still_free.map(c => `<tr><td><a href="https://www.youtube.com/${esc(c.handle)}" target="_blank" rel="noopener"><b>${esc(c.creator)}</b></a></td><td>${esc(c.segment)}</td>
        <td class="num">${fmtSubs(c.subscribers)}</td><td class="num">${c.fit}</td><td class="num">${c.pct_sponsored != null ? c.pct_sponsored + "%" : "–"}</td></tr>`).join("")}
      </tbody></table></div></div>` : ""}`;
  const spTable = $("#live-result table"); if (sp.length && spTable) compact(spTable, 8, "sponsorships");
  const withCreators = sum.filter(s => s.creators);
  if (withCreators.length) stackH($("#live-chart"), sum.map(s => ({ label: s.competitor,
    text: s.creators ? `${s.creators} creator${s.creators > 1 ? "s" : ""}` : "none found",
    segs: [{ v: s.paid || 0, c: C.s1, tip: `${s.competitor}: ${s.paid || 0} paid sponsorships` }, { v: s.affiliate || 0, c: C.s3, tip: `${s.competitor}: ${s.affiliate || 0} affiliate / partner links` }] })),
    { legendItems: [[C.s1, "Paid sponsorship"], [C.s3, "Affiliate / partner link"]], labelWidth: 110 });
  $("#live-result").scrollIntoView({ behavior: "smooth" });
}
$$("[data-example]").forEach(b => b.addEventListener("click", async () => {
  try { renderRun(await (await fetch(`runs/${b.dataset.example}.json`)).json()); liveStatus(""); }
  catch { liveStatus("The example can only load on the live website.", true); }
}));
$("#live-form").addEventListener("submit", async e => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  $("#live-go").disabled = true;
  liveStatus(`<span class="spinner"></span>Starting…`);
  try {
    if (!f.competitors.trim() && f.description.trim().length < 8) throw new Error("Name a competitor, or say what the product does so we can find them.");
    const r = await fetch("api/run", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || "Could not start the run.");
    const t0 = Date.now(), labels = { starting: "Starting", queued: "Waiting in line", in_progress: "Analysing YouTube", saving: "Saving results" };
    const poll = async () => {
      const s = await (await fetch(`api/status?id=${encodeURIComponent(j.runId)}`)).json();
      if (s.state === "done") { liveStatus(`✅ Done in ${Math.round((Date.now() - t0) / 1000)}s.`); renderRun(s.result); $("#live-go").disabled = false; return; }
      if (s.state === "failed") throw new Error("The run failed (" + (s.detail || "unknown") + "). Please try again later.");
      liveStatus(`<span class="spinner"></span>${labels[s.state] || s.state}… ${Math.round((Date.now() - t0) / 1000)}s (usually 3–5 minutes)`);
      setTimeout(() => poll().catch(err => { liveStatus(err.message, true); $("#live-go").disabled = false; }), 10000);
    };
    await poll();
  } catch (err) { liveStatus(esc(err.message), true); $("#live-go").disabled = false; }
});
