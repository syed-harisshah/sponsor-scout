/* Sponsor Scout dashboard. Plain JS, no libraries. Data comes from data.js (window.DATA), exported by src/export_dashboard.py */
const D = window.DATA;
const C = { s1: "#2a78d6", s2: "#eb6834", s3: "#1baf7a", s4: "#eda100", s5: "#e87ba4", other: "#b4b2aa",
            neg: "#d14a4a", mid: "#d9d7d0", pos: "#2a78d6" };
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmtSubs = n => n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : Math.round(n / 1e3) + "k";
const dash = v => (v === null || v === undefined || v === "" ? "–" : v);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const fmtDate = d => { const [y, m, dd] = String(d).slice(0, 10).split("-").map(Number); return `${dd} ${MONTHS[m - 1]} ${y}`; };
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const median = a => { const v = [...a].sort((x, y) => x - y), m = v.length >> 1; return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2; };
const listOf = a => a.length < 2 ? a.join("") : a.slice(0, -1).join(", ") + " and " + a.at(-1);
/* views in words: 1.0 = the creator's usual */
function viewsWords(x) {
  if (x === null || x === undefined) return "–";
  if (Math.abs(x - 1) <= 0.1) return "About usual";
  if (x >= 2) return `${x.toFixed(1).replace(".0", "")} times usual`;
  return `${Math.abs(Math.round((x - 1) * 100))}% ${x > 1 ? "more" : "fewer"}`;
}
const viewsCell = x => x === null || x === undefined ? `<span class="none">–</span>` : `<span class="v ${x >= 0.9 ? "ok" : "low"}">${viewsWords(x)}</span>`;
/* the exporter's short form ("-27% · 3") in words */
function viewsPlain(s) {
  if (!s || s === "none" || s === "–") return { text: "–", n: null };
  const [v, n] = s.split("·").map(t => t.trim());
  const text = v.startsWith("≈") ? "About usual" : v === "too few" ? "Not enough videos" : v.startsWith("-") ? `${v.slice(1)} fewer` : v.startsWith("+") ? `${v.slice(1)} more` : v;
  return { text, n: n ? +n : null };
}
const viewsPlainCell = s => { const v = viewsPlain(s); return esc(v.text) + (v.n ? `<span class="sub">${plural(v.n, "video")}</span>` : ""); };
const dealWords = d => d === "sponsored" ? "Paid" : "Affiliate";
const NICHE_WORDS = { AI: "AI", Developer: "Software development", Productivity: "Productivity & work", "Consumer tech": "Consumer tech" };
const lower = t => /^AI\b/.test(t) ? t : t.toLowerCase();
const channelType = t => NICHE_WORDS[t] || (t === "Consumer tech reviews" ? "Consumer tech" : t);
const statusClass = s => "b-" + String(s).split(" ")[0];

/* ---------- tabs ---------- */
function show(tab) {
  $$(".tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === tab));
  $$(".panel").forEach(p => p.classList.toggle("active", p.id === tab));
  $("#client-chip").hidden = tab === "live";   // live results are about another brand, so don't show Jotwise there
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
  }).join("") + `<div class="hc-note" style="margin-left:${labelWidth + 10}px">Dashed line: the creator's usual views</div>`;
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
const available = () => D.creators.filter(c => c.status === "Available").sort((a, b) => (b.fit ?? -1) - (a.fit ?? -1) || b.subscribers - a.subscribers);
const topRival = () => D.competitors.summary.filter(c => c.creators).sort((a, b) => b.creators - a.creators)[0];
/* one plain reason to contact a creator, and one thing to check first, straight from their numbers */
function reasons(c) {
  const good = [], check = [], ad = viewsPlain(c.ad_segment_views);
  if (c.pct_sponsored != null) (c.pct_sponsored <= 50 ? good : c.pct_sponsored >= 80 ? check : []).push(`${c.pct_sponsored}% of videos have a sponsor`);
  if (c.viewers_positive_pct != null) (c.viewers_positive_pct >= 50 ? good : c.viewers_positive_pct < 40 ? check : []).push(`${c.viewers_positive_pct}% of comments about ads are positive`);
  if (ad.n) (/fewer/.test(ad.text) ? check : /more|usual/.test(ad.text) ? good : []).push(`short ads get ${ad.text.toLowerCase()}${/usual/.test(ad.text) ? "" : " than usual"}`.replace("about usual", "about their usual views").replace(/(more|fewer) than/, "$1 views than") + (ad.n < 5 ? ` (only ${ad.n} videos)` : ""));
  if (c.long_form_videos && c.long_form_videos < 10) check.unshift(`based on only ${c.long_form_videos} videos`);
  return { good, check };
}
const cap = t => t ? t[0].toUpperCase() + t.slice(1) : t;
const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
function monthsText() {      // "June to November 2026"
  const { from, to } = D.overview.facts.dataset, [y1, m1] = from.split("-"), [y2, m2] = to.split("-");
  return `${LONG_MONTHS[m1 - 1]}${y1 !== y2 ? " " + y1 : ""} to ${LONG_MONTHS[m2 - 1]} ${y2}`;
}
function overview() {
  const f = D.overview.facts, v = f.view_effect_vs_unsponsored, rival = topRival(), free = available();
  const nm = esc(D.overview.client);
  $("#client-chip").innerHTML = `Example brand: <b>${nm}</b>, an AI note-taking app (fictional)`;
  $("#client-line").innerHTML = `The example brand on this site is <b>${nm}</b>, a made-up ${esc(D.overview.client_description)}. Its competitors are ${esc(listOf(D.overview.competitors))}.`;
  $("#ov-answer").innerHTML = `<h2>The short answer for ${nm}</h2><div class="answer-grid">
    <div><h3>Contact these creators first</h3><ol class="picks">${free.slice(0, 3).map(c => { const r = reasons(c);
      return `<li><button data-profile="${esc(c.handle)}">${esc(c.name)}</button> <span class="muted">${fmtSubs(c.subscribers)} subscribers, score ${c.fit}</span>
        ${r.good[0] ? `<span class="why">${esc(cap(r.good[0]))}</span>` : ""}${r.check[0] ? `<span class="why check">Check: ${esc(r.check[0])}</span>` : ""}</li>`; }).join("")}</ol>
      <a href="#" data-goto="creators">See all ${free.length} available creators</a></div>
    <div><h3>Watch this competitor</h3><p><b class="big">${esc(rival.competitor)}</b>It sponsored ${rival.videos} videos with ${rival.creators} creators.${D.competitors.summary.every(c => c === rival || (c.creators || 0) * 2 <= rival.creators) ? " No other competitor we checked comes close." : ""}</p>
      <a href="#" data-goto="competitors">See who they pay</a></div>
    <div><h3>Ask for this kind of ad</h3><p><b class="big">A short ad</b>Mention the product inside a normal video. Whole videos about a sponsor got ${Math.abs(v.dedicated_video_pct)}% fewer views than usual.</p>
      <a href="#" data-goto="market">See the evidence</a></div></div>`;
  $("#ov-sample").textContent = `Based on ${f.dataset.long_form_videos.toLocaleString()} full-length videos from ${f.dataset.creators} tech YouTubers, ${monthsText()}.`;
  $$("[data-months]").forEach(e => { e.textContent = monthsText(); });
  $$("[data-week]").forEach(e => { e.textContent = D.overview.digest.week; });
  const r = f.viewer_reception_pct;
  $("#kpis").innerHTML = [
    [f.sponsorship_rate.pct_sponsored + "%", "of videos have a sponsor", "Sponsors are normal here, so viewers won't be surprised by yours. Standing out is the hard part."],
    [Math.abs(v.dedicated_video_pct) + "%", "fewer views when the whole video is an ad", `A short ad got ${Math.abs(v.ad_segment_pct)}% fewer, which is ${v.ad_segment_clear_difference ? "a smaller but clear drop" : "too small to be sure of"}. Prefer short ads.`],
    [r.developer.positive + "%", "of ad comments on developer channels are positive", `On AI channels it's only ${r.ai.positive}%. The audience matters as much as the creator.`],
    [f.sponsorship_rate.named_sponsor_but_paid_box_not_ticked_pct + "%", "of named sponsors had no paid-promotion tick", "Creators often skip YouTube's disclosure box. Ask yours to tick it, so your brand isn't the one caught out."],
  ].map(([n, l, so]) => `<div><b class="n">${esc(n)}</b><p class="l">${esc(l)}</p><p class="s">${esc(so)}</p></div>`).join("");
  $("#format-takeaway").textContent = `ask for a short ad inside a normal video. Whole-video ads got about ${Math.abs(v.dedicated_video_pct)}% fewer views. Short ads got about ${Math.abs(v.ad_segment_pct)}% fewer, ${v.ad_segment_clear_difference ? "a smaller but clear drop" : "too small a gap to be sure of"}.`;
  $("#refreshed").textContent = `View counts were last updated on ${fmtDate(D.overview.refreshed)}.`;
}
document.addEventListener("click", e => { const b = e.target.closest("[data-profile]"); if (b) profile(b.dataset.profile); });

/* ---------- creators ---------- */
const STATUS_ORDER = ["Available", "Worked with a competitor", "Unproven", "Crowded", "With a competitor recently", "Not a fit for this client"];
const STATUS_HELP = { "Available": "Right audience, and no competitor deal in the last 60 days. Contact these.", "Worked with a competitor": "Took a competitor's deal over 60 days ago, so they may be open to yours.",
  "Unproven": "Could be good, but we don't have enough data.", "Crowded": "8 or more AI tools sponsored them in 6 months. Your ad would get lost.", "With a competitor recently": "Took a competitor's deal in the last 60 days. Wait.",
  "Not a fit for this client": "Their viewers aren't the people this brand sells to." };
let sortKey = "status", sortDir = 1;
function creators() {
  const segs = [...new Set(D.creators.map(c => c.segment))], free = available(), tracked = D.creators.filter(c => c.source === "tracked").length;
  $("#cr-title").textContent = `Who should ${D.overview.client} contact?`;
  $("#cr-answer").innerHTML = `Start with <b>${esc(listOf(free.slice(0, 3).map(c => c.name)))}</b>. They score highest among the ${free.length} creators who are available right now.`;
  $("#cr-what").textContent = `${D.creators.length} YouTubers: ${tracked} we follow, plus ${D.creators.length - tracked} we found because a competitor sponsored them.`;
  $("#c-segment").innerHTML += segs.map(s => `<option value="${esc(s)}">${esc(channelType(s))}</option>`).join("");
  $("#c-status").innerHTML += STATUS_ORDER.map(s => `<option>${esc(s)}</option>`).join("");
  $("#status-legend").innerHTML = STATUS_ORDER.map(s => `<div><span class="badge ${statusClass(s)}">${esc(s)}</span><span>${esc(STATUS_HELP[s])}</span></div>`).join("");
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
    if (sortKey === "status") return (STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status)) * sortDir || (b.fit ?? -1) - (a.fit ?? -1) || b.subscribers - a.subscribers;
    const x = a[sortKey], y = b[sortKey];
    if (x === null || x === undefined) return 1; if (y === null || y === undefined) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * sortDir;
  });
  $("#c-table tbody").innerHTML = rows.map(c => `<tr data-h="${esc(c.handle)}">
    <td><button class="link" data-profile="${esc(c.handle)}">${esc(c.name)}</button>${c.source !== "tracked" ? `<span class="sub">Found through a competitor</span>` : ""}</td>
    <td>${esc(channelType(c.segment))}</td><td class="num">${fmtSubs(c.subscribers)}</td>
    <td><span class="badge ${statusClass(c.status)}">${esc(c.status)}</span></td>
    <td class="num">${c.fit != null ? `<span class="score"><i style="width:${c.fit}%"></i></span><b>${c.fit}</b>` : `<span class="none">–</span>`}</td>
    <td class="num">${c.viewers_positive_pct != null ? c.viewers_positive_pct + "%" : `<span class="none">–</span>`}</td>
    <td class="num more">${c.pct_sponsored != null ? c.pct_sponsored + "%" : "–"}</td>
    <td class="more">${viewsPlainCell(c.ad_segment_views)}</td><td class="more">${viewsPlainCell(c.brand_video_views)}</td><td class="more">${esc(dash(c.last_competitor_deal))}</td></tr>`).join("");
  $$("#c-table tbody tr").forEach(tr => tr.addEventListener("click", e => { if (!e.target.closest("[data-profile]")) profile(tr.dataset.h); }));
  compact($("#c-table"), 10, "creators");
}
function profile(handle) {
  const c = D.creators.find(x => x.handle === handle);
  const labels = { reach: "Views", engagement: "Likes and comments", reception: "Feelings about ads", ad_tolerance: "Views hold with ads", availability: "Ad-free videos", consistency: "Steady views" };
  const bars = Object.entries(labels).map(([k, l]) => {
    const v = c.scores?.[k];
    return `<div class="row"><span>${l}</span><div class="track">${v != null ? `<div class="fill" style="width:${v}%"></div>` : ""}</div><span>${v ?? "–"}</span></div>`;
  }).join("");
  const comp = D.competitors.activity.filter(a => a.handle === c.handle || a.channel === c.name);
  $("#drawer-body").innerHTML = `
    <h2>${esc(c.name)}</h2>
    <p class="muted">${fmtSubs(c.subscribers)} subscribers, ${esc(channelType(c.segment))}${c.country ? ", " + esc(c.country) : ""}</p>
    <p><span class="badge ${statusClass(c.status)}">${esc(c.status)}</span></p><p class="muted">${esc(STATUS_HELP[c.status] || "")}</p>
    ${(r => (r.good.length ? `<h3>Good signs</h3><ul class="signs">${r.good.map(x => `<li>${esc(cap(x))}</li>`).join("")}</ul>` : "") +
      (r.check.length ? `<h3>Check before you contact them</h3><ul class="signs">${r.check.map(x => `<li>${esc(cap(x))}</li>`).join("")}</ul>` : ""))(reasons(c))}
    <a class="btn" href="https://www.youtube.com/${esc(c.handle)}" target="_blank" rel="noopener">Open their channel</a>
    ${c.source === "tracked" ? `<h3 class="mt">Why they score ${c.fit ?? "–"} out of 100</h3><p class="muted">Each bar compares them with the other creators we follow. A full bar is the best of the group.</p><div class="bars">${bars}</div>`
      : `<p class="muted mt">We found this creator through a competitor's deal, so we only have numbers for that deal.</p>`}
    <dl class="kv">
      <div><dt>Views with a short ad</dt><dd>${viewsPlainCell(c.ad_segment_views)}</dd></div>
      <div><dt>Views when the whole video is an ad</dt><dd>${viewsPlainCell(c.brand_video_views)}</dd></div>
      <div><dt>Different sponsors in 6 months</dt><dd>${dash(c.distinct_sponsors)}</dd></div>
    </dl>
    ${c.recent_sponsors?.length ? `<h3 class="mt">Recent sponsors</h3><table class="data small"><tbody>${c.recent_sponsors.map(s =>
      `<tr><td>${fmtDate(s.date)}</td><td><b>${esc(s.brand)}</b></td><td class="muted">${esc(s.category)}</td></tr>`).join("")}</tbody></table>` : ""}
    ${comp.length ? `<h3 class="mt">Deals with ${esc(D.competitors.client)}'s competitors</h3><table class="data small"><tbody>${comp.map(a =>
      `<tr><td>${fmtDate(a.published)}</td><td><b>${esc(a.competitor)}</b></td><td>${dealWords(a.deal_type)}</td><td>${viewsCell(a.perf_index)}</td></tr>`).join("")}</tbody></table>` : ""}`;
  $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false");
}
$("#drawer .close").addEventListener("click", () => { $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); });
document.addEventListener("keydown", e => { if (e.key === "Escape") $("#drawer .close").click(); });

/* ---------- competitors ---------- */
function competitors() {
  const K = D.competitors, compColor = {}; K.competitors.forEach((c, i) => compColor[c] = [C.s1, C.s2, C.s3, C.s4, C.s5][i % 5]);
  const sum = [...K.summary].sort((a, b) => (b.creators || 0) - (a.creators || 0)), top = topRival();
  $("#comp-title").textContent = `What are ${K.client}'s competitors doing?`;
  const none = sum.filter(s => !s.creators).map(s => s.competitor);
  $("#comp-answer").innerHTML = `<b>${esc(top.competitor)}</b> is the one to watch, with ${top.videos} sponsored videos across ${top.creators} creators.${none.length ? ` We found no YouTube sponsorships for ${esc(listOf(none))}.` : ""}`;
  const nw = K.new_7d.length ? K.new_7d : K.new_30d;
  $("#newbox").innerHTML = `<b>New ${K.new_7d.length ? "this week" : "this month"}:</b> ` + (nw.length ? nw.map(d =>
    `${esc(d.competitor)} sponsored <b>${esc(d.creator)}</b> (${esc(d.subscribers)} subscribers) on ${esc(d.date)}`).join("; ") + "." : "no new competitor deals.");
  const maxC = top.creators, cell = (v) => v ? esc(v) : `<span class="none">–</span>`;
  $("#comp-summary").innerHTML = `<table class="data"><thead><tr><th>Competitor</th><th>Creators they work with</th><th class="num">Videos</th><th>Mostly on</th><th>What viewers are offered</th><th>Views<small>vs creators' usual</small></th></tr></thead><tbody>${
    sum.map(s => s.creators ? `<tr><td><b>${esc(s.competitor)}</b><span class="sub">${esc(cap(s.deal.replace("affiliate/partner", "affiliate")))}</span></td>
      <td><span class="barcell"><i style="width:${Math.round(90 * s.creators / maxC)}px"></i>${s.creators}</span><span class="sub">${esc(s.creator_list)}${s.creators > s.creator_list.split(", ").length ? " and others" : ""}</span></td>
      <td class="num">${s.videos}</td><td>${esc(s.niches.split(", ").slice(0, 2).map(channelType).join(", "))}</td><td>${esc(cap(s.offers.replace(/ \(\d+\)/g, "").replace("no deal stated", "No offer")))}</td>
      <td>${viewsCell(s.views_vs_usual)}</td></tr>`
    : `<tr><td><b>${esc(s.competitor)}</b></td><td colspan="5" class="none">No YouTube sponsorships found</td></tr>`).join("")}</tbody></table>`;
  const res = {}; K.activity.filter(a => a.perf_index != null).forEach(a => { const k = a.channel + "|" + a.competitor; (res[k] = res[k] || []).push(a.perf_index); });
  const rows = Object.entries(res).map(([k, v]) => { const [ch, comp] = k.split("|"); const m = v.sort((a, b) => a - b)[Math.floor(v.length / 2)];
    return { label: `${ch} (${comp})`, m, comp, n: v.length }; }).sort((a, b) => b.m - a.m);
  const held = rows.filter(r => r.m >= 0.9).length;
  $("#res-title").textContent = `${held} of ${rows.length} sponsored creators got about their usual views or more`;
  stackH($("#ch-results"), rows.map(r => ({ label: r.label, text: viewsWords(r.m),
    segs: [{ v: Math.min(r.m, 3), c: compColor[r.comp], tip: `${r.label}: ${viewsWords(r.m)} (${plural(r.n, "video")})` }] })),
    { max: 3.8, axisAt: 1, labelWidth: 230, legendItems: K.competitors.filter(c => rows.some(r => r.comp === c)).map(c => [compColor[c], c]) });
  $("#act-table tbody").innerHTML = K.activity.map(a => `<tr><td><b>${esc(a.channel)}</b><span class="sub">${fmtSubs(a.subscribers)} subscribers</span></td>
    <td>${esc(channelType(a.niche))}</td><td>${esc(a.competitor)}</td><td>${dealWords(a.deal_type)}</td><td class="nowrap">${fmtDate(a.published)}</td>
    <td>${a.perf_index != null ? viewsCell(a.perf_index) : `<span class="none">Too new to say</span>`}</td>
    <td><a class="clamp" href="https://www.youtube.com/watch?v=${esc(a.video_id)}" target="_blank" rel="noopener">${esc(a.title)}</a></td></tr>`).join("");
  $("#ch-results").insertAdjacentHTML("beforeend", `<div class="hc-note">Dashed line: the creator's usual views. Bars stop at 3 times usual so the rest stay readable.</div>`);
  compact($("#act-table"), 8, "sponsorships");
  $("#watch").innerHTML = `<b>Watch out:</b> ${esc(K.watch_out)}`;
}

/* ---------- market ---------- */
const CAT_PLURAL = { "AI tool": "AI tools", "Dev tool": "dev tools", Hardware: "hardware", "Hosting / cloud": "hosting companies", "Productivity SaaS": "productivity software" };
function market() {
  const M = D.market;
  ciH($("#ch-format"), M.format_effect.map(r => ({ label: /Dedicated/.test(r.label) ? "Whole video is an ad" : "Short ad in a normal video", est: Math.round(r.effect_pct), lo: Math.round(r.ci_low_pct), hi: Math.round(r.ci_high_pct) })));
  const tone = (rows, key) => { const g = {}; rows.forEach(r => { (g[r[key]] = g[r[key]] || { negative: 0, neutral: 0, positive: 0 })[r.tone] += r.n; });
    return Object.entries(g).map(([label, t]) => { const n = t.negative + t.neutral + t.positive;
      return { label, n, neg: Math.round(100 * t.negative / n), neu: Math.round(100 * t.neutral / n), pos: Math.round(100 * t.positive / n) }; }); };
  const rec = tone(M.reception_by_segment, "segment").sort((a, b) => (b.pos - b.neg) - (a.pos - a.neg)), warm = rec[0], cold = rec.at(-1);
  $("#rec-title").textContent = `${warm.label} viewers are the kindest to ads. ${cold.label} viewers complain most.`;
  $("#cold-type").textContent = lower(cold.label);
  const fx = D.overview.facts.view_effect_vs_unsponsored;
  $("#fmt-title").textContent = `Videos entirely about a sponsor get ${Math.abs(fx.dedicated_video_pct)}% fewer views. Short ads show ${fx.ad_segment_clear_difference ? "a smaller drop" : "no clear drop"}.`;
  divergeH($("#ch-reception"), rec, { labelWidth: 150 });
  const F = D.overview.facts;
  $("#mk-answer").innerHTML = `${F.sponsorship_rate.pct_sponsored}% of tech videos have a sponsor. Short ads show ${F.view_effect_vs_unsponsored.ad_segment_clear_difference ? "a small drop" : "no clear drop"} in views, whole-video ads get about ${Math.abs(F.view_effect_vs_unsponsored.dedicated_video_pct)}% fewer, and viewers on ${esc(warm.label.toLowerCase())} channels react best.`;
  const cats = ["AI tool", "Dev tool", "Hardware", "Hosting / cloud", "Productivity SaaS"], cc = [C.s1, C.s2, C.s3, C.s4, C.s5, C.other];
  stackH($("#ch-catseg"), M.segments.map(seg => { const r = M.category_by_segment.filter(x => x.segment === seg), tot = r.reduce((a, x) => a + x.n, 0);
    const val = c => r.filter(x => c === "Other" ? !cats.includes(x.category) : x.category === c).reduce((a, x) => a + x.n, 0);
    return { label: seg, segs: [...cats, "Other"].map((c, i) => ({ v: 100 * val(c) / tot, c: cc[i], tip: `${seg}: ${c} ${Math.round(100 * val(c) / tot)}% of sponsor reads` })) }; }),
    { max: 100, labelWidth: 110, legendItems: [...cats, "Other"].map((c, i) => [cc[i], c]) });
  const topCat = seg => M.category_by_segment.filter(x => x.segment === seg).sort((a, b) => b.n - a.n)[0].category;
  $("#cat-takeaway").textContent = `if your product isn't the usual kind for a channel, yours may be the only ad like it. The most common sponsors are ${listOf(M.segments.map(x => `${CAT_PLURAL[topCat(x)] || topCat(x)} on ${x === "AI" ? "AI" : x.toLowerCase()} channels`))}.`;
  stackH($("#ch-brands"), M.top_brands.slice(0, 12).map(b => ({ label: b.brand, text: `${b.creators} creators, ${b.videos} videos`,
    segs: [{ v: b.creators, c: C.s1, tip: `${b.brand} (${b.category}): ${b.creator_list}` }] })), { labelWidth: 120 });
  const rxCats = [...new Set(M.brand_reactions.map(r => r.category))];
  $("#rx-cat").innerHTML = rxCats.map(c => `<option ${c === "AI tool" ? "selected" : ""}>${esc(c)}</option>`).join("");
  const drawRx = () => divergeH($("#ch-brandrx"), tone(M.brand_reactions.filter(r => r.category === $("#rx-cat").value), "brand")
    .filter(r => r.n >= 10).sort((a, b) => (b.pos - b.neg) - (a.pos - a.neg)), { labelWidth: 170 });
  $("#rx-cat").addEventListener("input", drawRx); drawRx();
  const names = { none_stated: "No deal", percent_off: "Percent off", promo_code: "Discount code", free_trial: "Free trial", limited_time: "Limited time",
    free_download_or_plan: "Free plan / download", free_credits: "Free credits", money_off: "Money off", giveaway: "Giveaway" };
  $("#off-title").textContent = `${Math.round(100 * M.offers.find(o => o.offer === "none_stated").n / F.sponsors.sponsorships)}% of sponsor mentions give viewers no deal`;
  stackH($("#ch-offers"), M.offers.map(o => ({ label: names[o.offer] || o.offer, text: o.n.toLocaleString(),
    segs: [{ v: o.n, c: o.offer === "none_stated" ? C.other : C.s1, tip: `${names[o.offer]}: ${o.n} sponsor reads` }] })), { labelWidth: 130 });
  const rates = M.sponsor_rate_by_segment.map(r => ({ ...r, pct: Math.round(100 * r.sponsored / r.videos) })).sort((a, b) => b.pct - a.pct);
  $("#rate-title").textContent = `${rates[0].segment} channels run the most ads: ${rates[0].pct}% of videos`;
  $("#rate-table").innerHTML = `<table class="data small"><thead><tr><th>Type of channel</th><th>Videos with a sponsor</th><th class="num">Box not ticked</th></tr></thead><tbody>${
    rates.map(r => `<tr><td>${esc(r.segment)}</td><td><span class="barcell"><i style="width:${Math.round(r.pct * 0.9)}px"></i>${r.pct}%</span></td><td class="num">${r.gap_pct}%</td></tr>`).join("")}</tbody></table>`;
}

/* ---------- sponsor types + sample email ---------- */
const CAT_WORDS = { "AI tool": "Apps built on AI, such as chatbots, voice typing and note takers", "Dev tool": "Software for programmers, such as code checkers and databases",
  Hardware: "Things you can hold: phones, laptops, chargers, cases, monitors", "Hosting / cloud": "Companies that keep websites and apps running online, plus website builders",
  "VPN / security": "Apps that protect your privacy, passwords or devices", "Productivity SaaS": "Work software that isn't mainly AI: tasks, documents, automation",
  Learning: "Online courses and learning apps", Finance: "Banking, payments and investing apps", Gaming: "Games and entertainment", "Lifestyle / other": "Everything else: furniture, wallets, clothing, shops" };
function categories() {
  const cats = [...D.categories].sort((a, b) => b.sponsorships - a.sponsorships), max = cats[0].sponsorships;
  $("#cat-answer").innerHTML = `Mostly three kinds: <b>${esc(listOf(cats.slice(0, 3).map(c => (CAT_PLURAL[c.name] || c.name))))}</b>. VPNs, the ad people remember from YouTube, are only ${D.overview.facts.sponsors.vpn_security_pct}% of sponsor mentions here.`;
  $("#cat-grid").innerHTML = cats.map(c => `<div class="cat"><div><h3>${esc(c.name)}</h3><p>${esc(CAT_WORDS[c.name] || c.definition)}</p></div>
    <div class="cat-bar"><i style="width:${Math.max(2, 78 * c.sponsorships / max)}%"></i><b>${c.sponsorships}</b></div>
    <p class="muted">For example ${esc(listOf(c.examples.slice(0, 4)))}</p></div>`).join("");
  const d = D.overview.digest;
  $("#digest-meta").innerHTML = `A short update like this one, sent to ${esc(D.overview.client)} for ${esc(d.period)}. It goes out every week when competitors are busy (3 or more new deals), and once a month when they're quiet.`;
}

overview(); creators(); competitors(); market(); categories();
const start = location.hash.slice(1); if (start && $("#" + start)?.classList.contains("panel")) show(start);

/* ---------- live run ---------- */
const liveStatus = (html, err = false) => { const el = $("#live-status"); el.innerHTML = html; el.classList.toggle("err", err); };
const DAY = 864e5, QUIET_DAYS = 60;
/* which of our tracked channel types match the kind of channel competitors pay for */
const NICHE_TO_SEGMENT = { "AI & tech news": "AI", "Productivity & work": "Productivity", "Business & careers": "Productivity", "Software development": "Developer", "Consumer tech reviews": "Consumer tech" };
/* one row per creator a competitor paid */
function paidCreators(r) {
  const by = {}, now = new Date(r.created);
  (r.sponsorships || []).forEach(s => { (by[s.handle || s.creator] = by[s.handle || s.creator] || []).push(s); });
  return Object.values(by).map(list => {
    list.sort((a, b) => b.published.localeCompare(a.published));
    const vids = [...new Map(list.map(s => [s.video_id, s])).values()];   // one video can name several competitors
    const views = vids.map(s => s.views_vs_usual).filter(x => x != null), sum = k => vids.reduce((a, s) => a + (s[k] || 0), 0);
    return { ...list[0], competitors: [...new Set(list.map(s => s.competitor))], videos: vids, views: views.length ? median(views) : null,
      paid: list.some(s => s.deal_type === "sponsored"), pos: sum("positive"), neg: sum("negative"),
      days: Math.floor((now - new Date(list[0].published)) / DAY) };
  });
}
function renderRun(r) {
  const sum = [...(r.summary || [])].sort((a, b) => (b.creators || 0) - (a.creators || 0)), all = paidCreators(r), name = esc(r.brand);
  const active = sum.filter(s => s.creators), top = active[0], missing = sum.filter(s => !s.creators).map(s => s.competitor);
  // where competitors spend: channel types by number of creators
  const types = {}; all.forEach(c => { types[c.niche] = (types[c.niche] || 0) + 1; });
  const niches = Object.entries(types).filter(([n]) => n !== "Other").sort((a, b) => b[1] - a[1]);
  const lead = niches.filter(n => n[1] === niches[0][1]).slice(0, 3), rest = niches.slice(lead.length, lead.length + 2);
  // 1) said yes to a competitor, none found for 60+ days. Paid first, then videos that held their usual views, then size
  const held = c => c.views == null ? 1 : c.views >= 0.9 ? 2 : 0;
  const open = all.filter(c => c.days >= QUIET_DAYS).sort((a, b) => b.paid - a.paid || held(b) - held(a) || b.subscribers - a.subscribers);
  // 2) our tracked creators, only from channel types at least two sponsored creators share
  const segs = {}; all.forEach(c => { const s = NICHE_TO_SEGMENT[c.niche]; if (s) segs[s] = (segs[s] || 0) + 1; });
  const match = Object.keys(segs).filter(s => segs[s] >= 2), comps = r.competitors.map(c => c.toLowerCase()), own = String(r.brand).toLowerCase();
  const taken = new Set(all.flatMap(c => [c.handle, c.creator]).filter(Boolean).map(x => x.toLowerCase()));
  const fresh = D.creators.filter(c => c.source === "tracked" && c.fit != null && match.includes(c.segment) && !taken.has(c.handle.toLowerCase()) && !taken.has(c.name.toLowerCase())
    && !(c.all_sponsors || []).some(b => comps.includes(b.toLowerCase()) || b.toLowerCase() === own)).sort((a, b) => b.fit - a.fit || b.subscribers - a.subscribers);
  const yt = (h, t) => h ? `<a href="https://www.youtube.com/${esc(h)}" target="_blank" rel="noopener"><b>${esc(t)}</b></a>` : `<b>${esc(t)}</b>`;
  const who = (h, t, subs) => `<td>${yt(h, t)}<span class="sub">${fmtSubs(subs)} subscribers</span></td>`;
  const openWhy = c => `${c.paid ? "Took a paid deal from" : "Shares affiliate links for"} ${listOf(c.competitors)}, last on ${fmtDate(c.published)}`;
  const first = open.length ? open.slice(0, 3) : [];
  const answer = first.length ? first.map(c => `<li>${yt(c.handle, c.creator)} <span class="muted">${fmtSubs(c.subscribers)} subscribers, ${esc(channelType(c.niche))}</span><span class="why">${esc(openWhy(c))}</span></li>`)
    : fresh.slice(0, 3).map(c => `<li>${yt(c.handle, c.name)} <span class="muted">${fmtSubs(c.subscribers)} subscribers, ${esc(channelType(c.segment))}</span><span class="why">No deal with these competitors in our records</span></li>`);
  const suggested = (r.suggested || []).length ? `<details class="help"><summary>We chose the competitors for you: ${esc(listOf(r.competitors))}</summary>
      <ul class="limits">${r.suggested.map(c => `<li><b>${esc(c.name)}:</b> ${esc(c.why)}</li>`).join("")}</ul><p class="muted">AI suggested these from the product description. If one is wrong, run it again with your own list.</p></details>` : "";

  $("#live-result").innerHTML = `
    <div class="result-head"><h2>Results for ${name}</h2><p class="muted">${r.description ? esc(cap(r.description)) + ". " : ""}${r.competitors.length ? `Compared with ${esc(listOf(r.competitors))}. ` : ""}YouTube searched on ${fmtDate(r.created)}, going back 90 days.</p>${suggested}</div>
    ${r.note ? `<p class="notice"><b>${esc(r.note)}</b></p>` : ""}
    ${all.length ? `<div class="answer"><h2>The short answer</h2><div class="answer-grid">
      <div><h3>Contact these creators first</h3>${answer.length ? `<ol class="picks">${answer.join("")}</ol>` : `<p>Nobody yet. Every creator we found worked with a competitor in the last ${QUIET_DAYS} days.</p>`}</div>
      <div><h3>Your most active competitor</h3><p><b class="big">${esc(top.competitor)}</b>${plural(top.videos, "sponsored video")} with ${plural(top.creators, "creator")}.${missing.length ? ` We found none for ${esc(listOf(missing))}.` : ""}</p></div>
      <div><h3>Where competitors spend</h3>${niches.length ? `<p><b class="big">${esc(cap(listOf(lead.map(([n], i) => i ? lower(channelType(n)) : channelType(n)))))}</b>${lead.length > 1 ? `${niches[0][1]} creators each, out of ${all.length} they pay.` : `${niches[0][1]} of the ${all.length} creators they pay.`}${rest.length ? ` Next: ${esc(listOf(rest.map(([n, k]) => `${lower(channelType(n))} (${k})`)))}.` : ""}</p>` : `<p>No clear pattern.</p>`}</div>
    </div></div>

    ${open.length ? `<div class="card"><h3>Creators who may be open to you</h3>
      <p class="muted">They already said yes to a competitor, and we found no competitor deal in the ${QUIET_DAYS} days before this search. That makes them the easiest to approach.</p>
      <div class="table-wrap"><table class="data live-t" id="t-open"><thead><tr><th>Creator</th><th>Type of channel</th><th>Worked with</th><th>Last deal found</th><th>Views on those videos<small>vs their usual</small></th></tr></thead><tbody>
      ${open.map(c => `<tr>${who(c.handle, c.creator, c.subscribers)}<td>${esc(channelType(c.niche))}</td><td>${esc(c.competitors.join(", "))}<span class="sub">${c.paid ? "Paid" : "Affiliate"}, ${plural(c.videos.length, "video")}</span></td>
        <td class="nowrap">${fmtDate(c.published)}</td><td>${viewsCell(c.views)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}

    <div class="card"><h3>Similar creators your competitors haven't used</h3>
      ${fresh.length ? `<p class="muted">Competitors pay ${esc(listOf(match.map(m => lower(channelType(m)))))} channels, so these are the same type, taken from the 42 creators we follow. We found no deals with your competitors on their channels. Best score first.</p>
      <div class="table-wrap"><table class="data live-t" id="t-fresh"><thead><tr><th>Creator</th><th>Type of channel</th><th>Worked with</th><th>Videos with a sponsor</th><th>Score<small>out of 100</small></th></tr></thead><tbody>
      ${fresh.map(c => `<tr>${who(c.handle, c.name, c.subscribers)}<td>${esc(channelType(c.segment))}</td><td>None of these competitors</td><td>${c.pct_sponsored != null ? c.pct_sponsored + "%" : "–"}</td>
        <td><span class="score"><i style="width:${c.fit}%"></i></span><b>${c.fit}</b></td></tr>`).join("")}</tbody></table></div>
      <p class="foot">The score rates views, viewer interaction and how well ads go down. It doesn't measure fit with ${name}, so check that their viewers would want your product.</p>`
      : `<p>We have none to suggest. The 42 creators we follow make tech videos, and your competitors mostly pay ${esc(listOf(niches.slice(0, 2).map(([n]) => lower(channelType(n)))) || "other kinds of")} channels. Use the list above, or look for similar channels on YouTube.</p>`}</div>

    <div class="card"><h3>What each competitor does</h3>
      <div class="table-wrap"><table class="data"><thead><tr><th>Competitor</th><th>Creators they work with</th><th class="num">Videos</th><th>Mostly on</th><th>Creator size</th><th>Viewer comments about the ads</th></tr></thead><tbody>
      ${sum.map(s => s.creators ? `<tr><td><b>${esc(s.competitor)}</b></td><td><span class="barcell"><i style="width:${Math.round(90 * s.creators / top.creators)}px"></i>${s.creators}</span></td><td class="num">${s.videos}</td>
        <td>${esc((s.niches || "").split(", ").filter(n => n !== "Other").slice(0, 2).map(channelType).join(", ") || "Mixed")}</td><td class="nowrap">${esc(s.creators === 1 ? s.size_range.split("–")[0] : s.size_range)}</td><td>${esc(/\(0\)$/.test(s.reaction) ? "No comments found" : cap(s.reaction.replace(/ \((\d+)\)$/, ", only $1 found")))}</td></tr>`
        : `<tr><td><b>${esc(s.competitor)}</b></td><td colspan="5" class="none">No YouTube sponsorships found</td></tr>`).join("")}</tbody></table></div></div>

    <div class="card"><h3>The evidence: all ${all.length} creators we found working with competitors</h3>
      <p class="muted">Newest deal first. Anyone marked <b>Wait</b> worked with a competitor in the ${QUIET_DAYS} days before this search.</p>
      <div class="table-wrap"><table class="data live-t" id="t-all"><thead><tr><th>Creator</th><th>Type of channel</th><th>Worked with</th><th>Last deal found</th><th>Views on those videos<small>vs their usual</small></th><th>Newest video</th></tr></thead><tbody>
      ${[...all].sort((a, b) => b.published.localeCompare(a.published)).map(c => `<tr>${who(c.handle, c.creator, c.subscribers)}<td>${esc(channelType(c.niche))}</td>
        <td>${esc(c.competitors.join(", "))}<span class="sub">${c.paid ? "Paid" : "Affiliate"}, ${plural(c.videos.length, "video")}</span></td>
        <td class="nowrap">${fmtDate(c.published)}<span class="sub"><span class="badge ${c.days >= QUIET_DAYS ? "b-Available" : "b-Unproven"}">${c.days >= QUIET_DAYS ? "Could contact" : "Wait"}</span></span></td>
        <td>${viewsCell(c.views)}</td><td><a class="clamp" href="https://www.youtube.com/watch?v=${esc(c.video_id)}" target="_blank" rel="noopener">${esc(c.title)}</a></td></tr>`).join("")}</tbody></table></div>
      <p class="foot"><b>Read the views with care.</b> YouTube search shows popular videos first, so these can look better than a typical sponsorship. <b>–</b> means the video is under 14 days old or the creator has too few recent videos to compare. Each search keeps the 15 biggest creators, so smaller ones may be missing.</p></div>` : ""}`;
  if ($("#t-open")) compact($("#t-open"), 6, "creators");
  if ($("#t-fresh")) compact($("#t-fresh"), 5, "creators");
  if ($("#t-all")) compact($("#t-all"), 6, "creators");
  $("#live-result").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}
$$("[data-example]").forEach(b => b.addEventListener("click", async () => {
  $$("[data-example]").forEach(x => x.classList.toggle("on", x === b));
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
      if (s.state === "done") { liveStatus(`Done in ${Math.round((Date.now() - t0) / 1000)}s.`); renderRun(s.result); $("#live-go").disabled = false; return; }
      if (s.state === "failed") throw new Error("The run failed (" + (s.detail || "unknown") + "). Please try again later.");
      liveStatus(`<span class="spinner"></span>${labels[s.state] || s.state}… ${Math.round((Date.now() - t0) / 1000)}s (usually 3–5 minutes)`);
      setTimeout(() => poll().catch(err => { liveStatus(err.message, true); $("#live-go").disabled = false; }), 10000);
    };
    await poll();
  } catch (err) { liveStatus(esc(err.message), true); $("#live-go").disabled = false; }
});
