const $ = (id) => document.getElementById(id),
  view = $("view");
const esc = (s) =>
  String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
let cfg,
  pin = "",
  localeIndex = 0,
  queue = [],
  timer,
  notice,
  credentials,
  active;
const t = (...a) => a[localeIndex],
  cat = (k) => cfg.cats[k].subcategory,
  dep = (k) => cfg.deps[k].department_name;
const date = (s) =>
  new Date(s).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  });
function warn(s) {
  $("toast").textContent = s;
  $("toast").hidden = false;
  clearTimeout(notice);
  notice = setTimeout(() => ($("toast").hidden = true), 4500);
}
async function api(path, data = {}, auth = false) {
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Pin": auth ? pin : "" },
    body: JSON.stringify(data),
  });
  const v = await r.json();
  if (!r.ok) {
    if (auth && v.error.includes("PIN")) pin = "";
    warn(v.error);
    throw Error(v.error);
  }
  return v;
}
function page(n, html) {
  clearInterval(timer);
  active = n;
  document
    .querySelectorAll("nav button")
    .forEach((b, i) => b.classList.toggle("active", i === n));
  view.innerHTML = html;
  scrollTo(0, 0);
}
const tag = (s, a = false) =>
  '<span class="tag ' + (a ? "amber" : "") + '">' + esc(s) + "</span>";
const opts = (arr, val, fn) =>
  arr
    .map(
      (k) =>
        '<option value="' +
        esc(k) +
        '" ' +
        (k === val ? "selected" : "") +
        ">" +
        esc(fn(k)) +
        "</option>",
    )
    .join("");
const examples = [
  [
    "Please register a record check for my delayed certificate in Nanded.",
    "Someone is harassing a woman near the bus stop in Nanded.",
    "There are large potholes on the main road in Loha.",
  ],
  [
    "नांदेड येथे प्रमाणपत्र तपासणीची नोंद करा.",
    "नांदेड येथे महिलेची छेड काढली जात आहे.",
    "लोहा येथे मुख्य रस्त्यावर मोठे खड्डे आहेत.",
  ],
  [
    "नांदेड में प्रमाणपत्र जांच का अनुरोध दर्ज करें।",
    "नांदेड में एक महिला को परेशान किया जा रहा है।",
    "लोहा में सड़क पर बड़े गड्ढे हैं।",
  ],
];
function home(text = "") {
  page(
    0,
    `<div class="hero row"><div><div class="eyebrow">NANDED &nbsp; / &nbsp; CITIZEN SERVICES</div><h1>${t("Report a local issue", "तुमची तक्रार नोंदवा", "अपनी शिकायत दर्ज करें")}</h1></div><select class="compact" aria-label="Language" onchange="localeIndex=+this.value;home($('msg').value)">${opts([0, 1, 2], localeIndex, (i) => ["English", "मराठी", "हिन्दी"][i])}</select></div>
 <div class="grid"><section class="card"><h3><i>✓</i> &nbsp; Nivaran Assistant</h3>
 <div class="bubble">${t("What happened, and in which taluka? Type or speak in your own words. You can review everything before submitting.", "काय झालं आणि कोणत्या तालुक्यात? लिहा किंवा बोलून सांगा. पाठवण्याआधी तपशील तपासा.", "क्या हुआ और किस तहसील में? लिखें या बोलें। भेजने से पहले जानकारी जाँच लें।")}</div>
 <div class="compose"><textarea id="msg" maxlength="1500" placeholder="${t("Describe the issue here…", "इथे तक्रार लिहा…", "यहाँ शिकायत लिखें…")}">${esc(text)}</textarea><div class="row"><button onclick="voice()">◉ &nbsp; ${t("Speak", "बोला", "बोलें")}</button><button class="primary" onclick="draft()">${t("Review draft", "तपशील तपासा", "विवरण देखें")} &nbsp; →</button></div></div>
 <div class="steps">${[t("Certificate", "प्रमाणपत्र", "प्रमाणपत्र"), t("Safety concern", "सुरक्षा", "सुरक्षा"), t("Potholes", "खड्डे", "गड्ढे")].map((s, i) => `<button onclick="$('msg').value=examples[localeIndex][${i}]">+ ${s}</button>`).join("")}</div>
 <small>${t("Use fictional details only. Leave out names, phone numbers and exact addresses.", "फक्त काल्पनिक माहिती द्या. नाव, फोन व अचूक पत्ता टाळा.", "केवल काल्पनिक जानकारी दें। नाम, फोन और पूरा पता न लिखें।")}</small></section>
 <aside><div class="card dark"><div class="eyebrow" style="color:#98e2cb">DISTRICT COVERAGE</div><h2>Nanded, Maharashtra</h2><p>${cfg.towns.length} talukas &nbsp; · &nbsp; ${Object.keys(cfg.deps).length} departments</p>
 <svg viewBox="0 0 380 125" aria-hidden="true"><circle cx="294" cy="59" r="39" fill="#f4bf74"/><path fill="#286360" d="M0 88Q86 16 180 75T380 57V125H0"/><path fill="#498e80" d="M0 92Q80 120 204 80T380 78V125H0"/><g fill="#b3dec9"><path d="M38 100V51H48V40H56V51H66V71H82V45Q99 16 116 45V71H131V51H140V40H149V51H158V100Z"/><path d="M168 100V79L191 59L214 79V100Z"/></g><path stroke="#113d3e" stroke-width="7" stroke-dasharray="6 8" d="M50 85H150"/><path fill="#1e5554" d="M0 89Q191 120 380 82V125H0"/><path fill="none" stroke="#78c4b6" stroke-width="2" d="M43 111H201M225 111H275M255 103H347M90 119H302"/></svg></div>
 <div class="card"><h3>${t("Already filed a report?", "आधीच तक्रार केली आहे?", "शिकायत दर्ज कर चुके हैं?")}</h3><p>${t("Use your reference and private code to see updates.", "क्रमांक आणि गुप्त कोड वापरा.", "क्रमांक और निजी कोड का उपयोग करें।")}</p><button onclick="track()">${t("Track a case", "स्थिती पहा", "स्थिति देखें")} →</button></div></aside></div>`,
  );
}
function voice() {
  const R = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!R) return warn("Voice unavailable. Type your complaint instead.");
  if (
    !confirm(
      "Your browser may send audio to a speech provider. Use fictional details. Continue?",
    )
  )
    return;
  const r = new R();
  r.lang = ["en-IN", "mr-IN", "hi-IN"][localeIndex];
  r.onstart = () => warn("Listening…");
  r.onerror = () => warn("Voice unavailable. Please type.");
  r.onresult = (e) => {
    $("msg").value += " " + e.results[0][0].transcript;
    $("toast").hidden = true;
  };
  r.start();
}
let original;
let lastDraft = null;
async function draft() {
  original = $("msg").value;
  const x = await api("draft", { text: original });
  lastDraft = x;
  const missMsgs = [];
  if (x.missing?.includes("taluka"))
    missMsgs.push(
      t(
        "Which taluka is this in? Please select below.",
        "हा प्रकार कोणत्या तालुक्यातील आहे? खाली निवडा.",
        "यह समस्या किस तहसील में है? नीचे चुनें।",
      ),
    );
  if (x.missing?.includes("category"))
    missMsgs.push(
      t(
        "Category confidence is low — please pick the closest category.",
        "प्रकाराची खात्री कमी आहे — कृपया जवळचा प्रकार निवडा.",
        "श्रेणी स्पष्ट नहीं है — कृपया सबसे निकट की श्रेणी चुनें।",
      ),
    );
  page(
    0,
    `<section class="card narrow"><div class="eyebrow">01 &nbsp; / &nbsp; CONVERSATIONAL REVIEW</div><h2>${t("Is this correct?", "तपशील बरोबर आहेत का?", "क्या जानकारी सही है?")}</h2><div class="bubble">${esc(original)}</div>
 ${missMsgs.length ? `<div class="missing-box"><b>${t("Needs your input:", "आवश्यक माहिती:", "ज़रूरी जानकारी:")}</b> ${missMsgs.join(" ")}</div>` : ""}
 <label>${t("Taluka", "तालुका", "तहसील")}<select id="town"><option value="">${t("Which taluka?", "कोणता तालुका?", "कौन सी तहसील?")}</option>${opts(cfg.towns, x.town, (k) => k + " " + (cfg.aliases?.[k] || ""))}</select></label>
 <label>${t("Suggested category", "सुचवलेला प्रकार", "सुझाई गई श्रेणी")}<select id="category" onchange="policy()"><option value="">Choose a category</option>${opts(Object.keys(cfg.cats), x.confidence ? x.category : "", cat)}</select></label>
 <div id="rule"></div><div class="row"><button onclick="home(original)">← ${t("Edit", "बदला", "बदलें")}</button><button class="primary" onclick="submitCase(this)">${t("Confirm & submit", "तक्रार पाठवा", "शिकायत भेजें")}</button></div></section>`,
  );
  policy(x);
}
function payload() {
  return {
    text: original,
    town: $("town").value,
    category: $("category").value,
    llm_summary: lastDraft?.llm_summary || "",
    llm_model: lastDraft?.llm_model || "",
  };
}
async function policy(x) {
  if (!$("category").value) {
    $("rule").innerHTML =
      "<p>Please choose the closest category. An officer will review unclear reports.</p>";
    return;
  }
  x = x || (await api("draft", payload()));
  if (x.llm_summary) lastDraft = x;
  const pf = x.policy_flags || {};
  $("rule").innerHTML =
    `<div class="flag-row">${tag(x.priority)} ${tag(x.sentiment || "Neutral")} ${tag(x.manual ? t("Officer review", "अधिकारी तपासणी", "अधिकारी समीक्षा") : t("Routine", "नियमित", "सामान्य"), x.manual)} ${x.llm_model ? tag("AI: " + x.llm_model) : ""} ${pf.sensitive ? '<span class="tag red">Sensitive</span>' : ""} ${pf.identity_hiding ? '<span class="tag red">Identity hidden</span>' : ""} &nbsp; <small>${x.confidence}% match</small></div>
    ${x.llm_summary ? `<div class="bubble" style="margin:8px 0;background:#eef6ff"><b>AI Summary (${esc(x.llm_model)}):</b> ${esc(x.llm_summary)}</div>` : ""}
    <div class="bubble" style="margin:10px 0 16px"><b>${dep(x.dept)}</b> · ${x.sla} days demo SLA · ${x.risk ?? 0}% historical late risk<br><small>${esc(x.reason)}${x.protected ? " · Raw text will be withheld" : ""}</small>${x.evidence?.length ? `<br><small>Matched ${x.evidence.length} historical precedent(s): ${x.evidence.map((e) => e.id).join(", ")}</small>` : ""}</div>`;
}
async function submitCase(btn) {
  btn.disabled = true;
  try {
    credentials = await api("grievances", { ...payload(), confirmed: true });
    await showTrack();
  } finally {
    btn.disabled = false;
  }
}
function track() {
  page(
    1,
    `<section class="card narrow"><h2>${t("Track your report", "तक्रारीची स्थिती", "शिकायत की स्थिति")}</h2><label>Reference<input id="ref" placeholder="NV-…" value="${credentials?.id || ""}"></label><label>Private code<input id="secret" type="password" value="${credentials?.secret || ""}"></label><button class="primary" onclick="credentials={id:$('ref').value.trim().toUpperCase(),secret:$('secret').value.trim().toUpperCase()};showTrack()">${t("Check status", "स्थिती पहा", "स्थिति देखें")}</button></section>`,
  );
}
async function showTrack() {
  const x = await api("track", credentials);
  page(
    1,
    `<section class="card narrow"><div class="eyebrow">PRIVATE RECEIPT &nbsp; / &nbsp; SAVE BOTH CODES</div><div class="row"><h2>${x.id}</h2>${tag(x.status)}</div><p>Private code &nbsp; <code>${esc(credentials.secret)}</code></p><h3>${cat(x.category)} · ${x.town}</h3><p>${dep(x.dept)} · Target ${date(x.due)}</p>
 ${x.status === "Resolved" ? `<div class="bubble">${esc(x.resolution)}<div class="steps"><button class="primary" onclick="feedback('Confirm')">${t("Confirm resolution", "निराकरण मान्य", "समाधान स्वीकारें")}</button><button onclick="feedback('Dispute')">${t("Dispute & reopen", "पुन्हा उघडा", "फिर खोलें")}</button></div></div>` : ""}
 <h3>Updates · simulated WhatsApp</h3>${x.updates
   .slice()
   .reverse()
   .map(
     (u) =>
       `<div class="line"><small>${date(u.time)} · ${u.actor}</small><br>${esc(u.message)}</div>`,
   )
   .join(
     "",
   )}<div class="row"><button onclick="home()">New report</button><button onclick="track()">Another case</button></div></section>`,
  );
  timer = setInterval(async () => {
    const y = await api("track", credentials);
    if (active === 1 && y.updates.length !== x.updates.length) showTrack();
  }, 5000);
}
async function feedback(action) {
  await api("action", { ...credentials, action });
  showTrack();
}
function login(n) {
  page(
    n,
    `<section class="card narrow"><h2>Officer access</h2><form onsubmit="event.preventDefault();pin=$('loginCode').value;${n === 2 ? "desk" : "logs"}()"><label>Local officer PIN<input type="password" id="loginCode" required></label><button class="primary">Unlock</button></form></section>`,
  );
}
function tools() {
  return "<button onclick=\"pin='';credentials=null;home()\">Lock desk</button>";
}
let deskTab = "queue",
  stats = null,
  workOrders = [];
async function desk(id, tab = deskTab) {
  if (!pin) return login(2);
  deskTab = tab;
  try {
    [queue, stats, workOrders] = await Promise.all([
      api("queue", {}, true),
      api("stats", {}, true),
      api("work-orders", {}, true),
    ]);
  } catch {
    return login(2);
  }
  const kpiHtml = stats
    ? `<div class="kpis">
      <div class="kpi"><b>${stats.total}</b><small>Total reports</small></div>
      <div class="kpi"><b>${stats.open}</b><small>Open cases</small></div>
      <div class="kpi alert"><b>${stats.human_review}</b><small>Human review</small></div>
      <div class="kpi alert"><b>${stats.sensitive}</b><small>Sensitive / protected</small></div>
      <div class="kpi"><b>${stats.duplicates}</b><small>Duplicate signals</small></div>
      <div class="kpi alert"><b>${stats.alerts}</b><small>SLA alerts</small></div>
    </div>`
    : "";
  const tabsHtml = `<div class="tabs">
    <button class="${deskTab === "queue" ? "active" : ""}" onclick="desk(undefined,'queue')">Case queue (${queue.length})</button>
    <button class="${deskTab === "workorders" ? "active" : ""}" onclick="desk(undefined,'workorders')">Work orders (${workOrders.length})</button>
    <button class="${deskTab === "history" ? "active" : ""}" onclick="desk(undefined,'history')">History RAG (${cfg.count})</button>
    <button class="${deskTab === "departments" ? "active" : ""}" onclick="desk(undefined,'departments')">Departments (${Object.keys(cfg.deps).length})</button>
  </div>`;
  let body = "";
  if (deskTab === "queue") {
    body = `<div class="grid desk"><section class="card"><div class="row"><h3>${queue.length} reports</h3>${tag(queue.filter((x) => x.alert && !["Resolved", "Closed"].includes(x.status)).length + " alerts", true)}</div>
 <select aria-label="Filter" id="filter" onchange="list()"><option>All cases</option><option>Human review</option><option>Duplicates</option><option>Alerts</option><option>Reopened</option><option>Closed</option></select><div id="list"></div></section><section class="card" id="detail">Submit a report to begin.</section></div>`;
  } else if (deskTab === "workorders") {
    body = `<section class="card"><h3>Mock department work orders</h3><p>Generated automatically during routing or manually by officers. No real external dispatch occurs.</p>
    ${workOrders.length ? `<div style="overflow-x:auto"><table class="tbl"><thead><tr><th>Work order</th><th>Grievance</th><th>Department</th><th>Webhook</th><th>Status</th><th>Created</th></tr></thead><tbody>${workOrders.map((w) => `<tr><td><b>${esc(w.wo_id)}</b></td><td>${esc(w.grievance_id)}</td><td>${esc(cfg.deps[w.department_id]?.department_name || w.department_id)}<br><small>${esc(w.assignee)}</small></td><td><code>${esc(w.mock_webhook_id)}</code></td><td>${tag(w.status, w.status.includes("Pending"))}</td><td><small>${date(w.created)}</small></td></tr>`).join("")}</tbody></table></div>` : "<p>No work orders yet. Submit a report to generate one.</p>"}</section>`;
  } else if (deskTab === "history") {
    body = `<section class="card"><h3>Search synthetic case history (RAG)</h3><p>Query the 800 mock precedents by complaint text, taluka, ID or category. Supporting evidence only — never overrides Category Master policy.</p>
    <div class="search-bar"><input id="hq" placeholder="Search potholes, Loha, water leak, certificate…" onkeydown="if(event.key==='Enter')searchHistory()"><select id="hc"><option value="">All categories</option>${opts(Object.keys(cfg.cats), "", (k) => k + " · " + cat(k))}</select><button class="primary" onclick="searchHistory()">Search</button></div>
    <div id="hresults"></div></section>`;
  } else if (deskTab === "departments") {
    body = `<section class="card"><h3>Department directory & mock webhooks</h3><p>Synthetic routing entries loaded from <code>department_directory.csv</code>.</p>
    <div style="overflow-x:auto"><table class="tbl"><thead><tr><th>ID</th><th>Department</th><th>Scope</th><th>Channel / Webhook</th><th>Cases</th></tr></thead><tbody>${Object.values(cfg.deps).map((d) => `<tr><td><code>${esc(d.department_id)}</code></td><td><b>${esc(d.department_name)}</b><br><small>${esc(d.jurisdiction_type)}</small></td><td><small>${esc(d.service_scope)}</small></td><td>${esc(d.contact_channel)}<br><small>${esc(d.mock_webhook_id)}</small></td><td><b>${stats?.by_department?.[d.department_id] || 0}</b></td></tr>`).join("")}</tbody></table></div></section>`;
  }
  page(
    2,
    `<div class="hero row"><div><div class="eyebrow">OFFICER DESK &nbsp; / &nbsp; NANDED</div><h1>${deskTab === "queue" ? "Case queue" : deskTab === "workorders" ? "Work orders" : deskTab === "history" ? "Case memory" : "Departments"}</h1></div><div class="steps"><button onclick="desk()">Refresh</button><button onclick="logs('outbox')">Dispatch log</button>${tools()}</div></div>
    ${kpiHtml}${tabsHtml}${body}`,
  );
  if (deskTab === "queue") list(id);
  if (deskTab === "history") searchHistory();
}
async function searchHistory() {
  const q = $("hq")?.value || "";
  const category = $("hc")?.value || "";
  const rows = await api("history", { q, category, limit: 15 }, true);
  $("hresults").innerHTML = rows.length
    ? rows
        .map(
          (h) =>
            `<div class="line"><div class="row"><b>${esc(h.id)} · ${esc(h.subcategory)}</b>${tag(h.match + "% match")}</div><p style="margin:6px 0">${esc(h.text)}</p><div class="flag-row">${tag(h.taluka)} ${tag(h.status)} ${tag("SLA " + h.sla_days + "d")} ${h.sensitive === "True" ? '<span class="tag red">Sensitive</span>' : ""} ${h.ai_auto_closed === "True" ? tag("AI auto-closed") : ""}</div><small>Resolution (${esc(h.resolution_actor)}): ${esc(h.resolution_text || "Pending")}</small></div>`,
        )
        .join("")
    : "<p>No matching historical cases found.</p>";
}
function list(id) {
  const f = $("filter").value;
  const items = queue.filter(
    (x) =>
      f === "All cases" ||
      x.status === f ||
      (f === "Duplicates" && (x.group || x.matches.length)) ||
      (f === "Alerts" && x.alert && !["Resolved", "Closed"].includes(x.status)),
  );
  $("list").innerHTML =
    items
      .map(
        (x) =>
          `<button class="list" id="${x.id}" onclick="detail('${x.id}')">${cat(x.category)}<small>${x.id} · ${x.town} · ${x.confidence}%</small>${tag(x.status, x.manual)} ${x.alert && !["Resolved", "Closed"].includes(x.status) ? tag(x.alert, true) : ""}</button>`,
      )
      .join("") || "No matching cases.";
  if (items.length) detail(id || items[0].id);
  else $("detail").textContent = "No case selected.";
}
let current;
function detail(id) {
  current = id;
  const x = queue.find((y) => y.id === id);
  document
    .querySelectorAll(".list")
    .forEach((b) => b.classList.toggle("active", b.id === id));
  const done = ["Resolved", "Closed"].includes(x.status);
  const results = [...new Set(x.evidence.map((e) => e.result))];
  $("detail").innerHTML =
    `<div class="row"><div class="eyebrow">${id} &nbsp; / &nbsp; ${x.town}</div>${tag(x.priority, true)}</div>
 <h2>${cat(x.category)}</h2><p>${esc(x.description)}</p><div class="steps">${tag(x.sentiment)} ${tag(x.confidence + "% confidence")} ${tag(x.status, x.manual)} ${x.llm_model ? tag("AI: " + x.llm_model) : ""}</div>
 ${x.llm_summary ? `<div class="bubble" style="margin:8px 0;background:#eef6ff"><b>AI Summary (${esc(x.llm_model)}):</b> ${esc(x.llm_summary)}<br><small>Advisory summary — verify independently.</small></div>` : ""}
 <div class="bubble"><b>${x.reason}</b> · ${x.category} ${x.protected ? "· Identity withheld" : ""}<br>${esc(x.assignee)}${x.work_order_id ? ` · <code>${esc(x.work_order_id)}</code>` : ""}<br><small>Priority includes urgency (${x.urgent ? "yes" : "no"}) and broad impact (${x.many ? "yes" : "no"}). Estimates require review.</small></div>
 ${x.group ? tag(x.group) : x.matches.length ? `<p>${tag("Possible duplicate", true)} ${x.matches.join(", ")}<br>Same taluka and category within 7 days · similarity ≥78%</p>${done ? "" : "<button onclick=\"act('Group')\">Link incident</button>"}` : ""}
 <div class="line"><b>Target &nbsp; ${date(x.due)}</b> ${!done && x.alert ? tag(x.alert, true) : ""}<br><small>${x.late} of ${x.sample} historical resolutions exceeded ${x.sla} days (${x.risk}%).</small></div>
 <details class="line"><summary>Case memory · ${x.evidence.length} precedents</summary><p>Similar reports by topic vector. Past outcomes include ${esc(results.join(" • ") || "no close match")}. Verify independently.</p>${x.evidence.map((e) => `<p><b>${e.id} · ${e.match}%</b> ${esc(e.issue)}<br>${esc(e.result)}</p>`).join("")}</details>
 ${
   done
     ? esc(x.resolution)
     : `<div class="steps"><button class="primary" onclick="act('Start')">Start work</button><button onclick="act('Escalate')">Escalate</button><button onclick="logs('audit','${id}')">View trace</button></div>
 <details><summary>Transfer or propose resolution</summary><select aria-label="Department" id="dept">${opts(Object.keys(cfg.deps), x.dept, dep)}</select><button onclick="act('Assign')">Assign</button><input id="note" aria-label="Resolution" placeholder="Resolution for citizen review"><button onclick="act('Resolve')">Propose resolution</button></details>`
 }
 <details><summary>Update history</summary>${x.updates.map((u) => `<p>${date(u.time)} • ${esc(u.message)}</p>`).join("")}</details>`;
}
async function act(action) {
  await api(
    "action",
    { id: current, action, note: $("note")?.value, dept: $("dept")?.value },
    true,
  );
  desk(current);
}
async function logs(path = "audit", id = "") {
  if (!pin) return login(3);
  let rows;
  try {
    rows = await api(path, {}, true);
  } catch {
    return login(3);
  }
  page(
    3,
    `<div class="hero row"><div><div class="eyebrow">OBSERVABILITY &nbsp; / &nbsp; ${id || "LATEST 500"}</div><h1>${path === "audit" ? "Agent traces" : "Mock dispatches"}</h1></div><div class="steps"><button onclick="logs()">All traces</button><button onclick="logs('outbox')">Dispatch log</button>${tools()}</div></div><section class="card">${
      rows
        .filter((r) => !id || r.ref === id)
        .map(
          (r) =>
            `<div class="line"><div class="row"><b>${esc(r.tool || r.channel)}</b><small>${r.ref} · ${date(r.timestamp)}</small></div>${tag(r.actor || "SIMULATED")} ${r.policy_rule ? tag(r.policy_rule, r.policy_rule.includes("Protected") || r.policy_rule.includes("Uncertain")) : ""} ${r.model || ""} ${r.confidence != null ? r.confidence + "%" : ""} &nbsp; ${esc(r.reasoning || r.message)}</div>`,
        )
        .join("") || "No events yet."
    }</section>`,
  );
}
api("config").then((c) => {
  cfg = c;
  home();
});
