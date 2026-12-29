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
  sessionToken = "",
  currentUser = null,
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
  const hdr = { "Content-Type": "application/json" };
  if (auth) {
    if (sessionToken) hdr["Authorization"] = "Bearer " + sessionToken;
    else if (pin) hdr["X-Pin"] = pin;
  }
  const r = await fetch("/api/" + path, {
    method: "POST",
    headers: hdr,
    body: JSON.stringify(data),
  });
  const v = await r.json();
  if (!r.ok) {
    if (auth && /PIN|Authentication|session/i.test(v.error || "")) {
      pin = "";
      sessionToken = "";
      currentUser = null;
    }
    warn(v.error);
    throw Error(v.error);
  }
  return v;
}
function isSignedIn() {
  return Boolean(sessionToken || pin);
}
async function downloadExport(fmt) {
  const hdr = {};
  if (sessionToken) hdr["Authorization"] = "Bearer " + sessionToken;
  else if (pin) hdr["X-Pin"] = pin;
  const r = await fetch("/api/export?format=" + fmt, { headers: hdr });
  if (!r.ok) {
    const e = await r.json().catch(() => ({ error: "Export failed" }));
    return warn(e.error || "Export failed");
  }
  const blob = await r.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "nivaran_report." + fmt;
  a.click();
  URL.revokeObjectURL(url);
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
const DRAFT_KEY = "nivaran_saved_draft";
const PENDING_KEY = "nivaran_pending_submit";
let currentClientKey = "";
function saveLocalDraft(v) {
  try {
    if (v && v.trim()) localStorage.setItem(DRAFT_KEY, v);
  } catch {}
}
function clearLocalDraft() {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {}
}
function getLocalDraft() {
  try {
    return localStorage.getItem(DRAFT_KEY) || "";
  } catch {
    return "";
  }
}
function getPending() {
  try {
    const raw = localStorage.getItem(PENDING_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}
async function retryPending() {
  const pend = getPending();
  if (!pend) return warn("No pending submission.");
  try {
    credentials = await api("grievances", pend);
    localStorage.removeItem(PENDING_KEY);
    clearLocalDraft();
    warn(
      credentials.deduplicated_retry
        ? "Reconnected — returned existing case " + credentials.id
        : "Submitted! Ref " + credentials.id,
    );
    await showTrack();
  } catch {
    warn("Still offline. Pending submission remains saved safely.");
  }
}
window.addEventListener("online", () => {
  if (getPending()) retryPending();
});
function home(text = "") {
  const saved = !text ? getLocalDraft() : "";
  const pending = getPending();
  page(
    0,
    `<div class="hero row"><div><div class="eyebrow">NANDED &nbsp; / &nbsp; CITIZEN SERVICES &nbsp; · &nbsp; POLICY ${esc(cfg.policy_version || "V1")}</div><h1>${t("Report a local issue", "तुमची तक्रार नोंदवा", "अपनी शिकायत दर्ज करें")}</h1></div><select class="compact" aria-label="Language" onchange="localeIndex=+this.value;home($('msg').value)">${opts([0, 1, 2], localeIndex, (i) => ["English", "मराठी", "हिन्दी"][i])}</select></div>
 ${pending ? `<div class="missing-box row"><span><b>Pending offline submission saved</b> (retries create only 1 case).</span><button class="primary" onclick="retryPending()">Retry now</button></div>` : ""}
 ${saved ? `<div class="bubble row" style="margin:8px 0"><span><b>Unfinished draft saved on this device.</b></span><div class="steps" style="margin:0"><button onclick="$('msg').value=getLocalDraft()">Resume draft</button><button onclick="clearLocalDraft();home()">Discard</button></div></div>` : ""}
 <div class="grid"><section class="card"><h3><i>✓</i> &nbsp; Nivaran Assistant</h3>
 <div class="bubble">${t("What happened, and in which taluka? Type or speak in your own words. You can review everything before submitting.", "काय झालं आणि कोणत्या तालुक्यात? लिहा किंवा बोलून सांगा. पाठवण्याआधी तपशील तपासा.", "क्या हुआ और किस तहसील में? लिखें या बोलें। भेजने से पहले जानकारी जाँच लें।")}</div>
 <div class="compose"><textarea id="msg" maxlength="1500" oninput="saveLocalDraft(this.value)" placeholder="${t("Describe the issue here…", "इथे तक्रार लिहा…", "यहाँ शिकायत लिखें…")}">${esc(text)}</textarea><div class="row"><button onclick="voice()">◉ &nbsp; ${t("Speak", "बोला", "बोलें")}</button><button class="primary" onclick="draft()">${t("Review draft", "तपशील तपासा", "विवरण देखें")} &nbsp; →</button></div></div>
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
function readExtraFields() {
  const out = {};
  document.querySelectorAll("[data-extra-field]").forEach((el) => {
    if (el.value.trim()) out[el.dataset.extraField] = el.value.trim();
  });
  return out;
}
function payload() {
  if (!currentClientKey)
    currentClientKey = "CR-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
  return {
    text: original,
    town: $("town").value,
    category: $("category").value,
    llm_summary: lastDraft?.llm_summary || "",
    llm_model: lastDraft?.llm_model || "",
    extra_fields: readExtraFields(),
    client_request_id: currentClientKey,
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
  const inj = x.injection_flags || [];
  const extraInputs = (x.extra_schema || [])
    .map(
      (f) =>
        `<label>${esc(f.label)}${f.required ? " *" : ""}<input data-extra-field="${esc(f.name)}" placeholder="${esc(f.placeholder || "")}" value="${esc(lastDraft?.extra_fields?.[f.name] || "")}"></label>`,
    )
    .join("");
  $("rule").innerHTML =
    `${inj.length ? `<div class="missing-box" style="background:#fde8e8;border-color:#f5bcbc;color:#9b1c1c"><b>Prompt injection detected & blocked:</b> Treated strictly as report text. No permissions or status changed. (${esc(inj.map((i) => i.label).join("; "))})</div>` : ""}
    ${extraInputs}
    <div class="flag-row">${tag(x.priority)} ${tag(x.sentiment || "Neutral")} ${tag(x.manual ? t("Officer review", "अधिकारी तपासणी", "अधिकारी समीक्षा") : t("Routine", "नियमित", "सामान्य"), x.manual)} ${x.llm_model ? tag("AI: " + x.llm_model) : ""} ${tag("Policy " + (x.policy_version || cfg.policy_version || "V1"))} ${pf.sensitive ? '<span class="tag red">Sensitive</span>' : ""} ${pf.identity_hiding ? '<span class="tag red">Identity hidden</span>' : ""} &nbsp; <small>${x.confidence}% match</small></div>
    ${x.llm_summary ? `<div class="bubble" style="margin:8px 0;background:#eef6ff"><b>AI Summary (${esc(x.llm_model)}):</b> ${esc(x.llm_summary)}</div>` : ""}
    <div class="bubble" style="margin:10px 0 16px"><b>${dep(x.dept)}</b> · ${x.sla} days demo SLA · ${x.risk ?? 0}% historical late risk<br><small>${esc(x.reason)}${x.protected ? " · Raw text will be withheld" : ""}</small>${x.evidence?.length ? `<br><small>Matched ${x.evidence.length} historical precedent(s): ${x.evidence.map((e) => e.id).join(", ")}</small>` : ""}</div>`;
}
async function submitCase(btn) {
  btn.disabled = true;
  const body = { ...payload(), confirmed: true };
  try {
    credentials = await api("grievances", body);
    currentClientKey = "";
    localStorage.removeItem(PENDING_KEY);
    clearLocalDraft();
    await showTrack();
  } catch (err) {
    // Save locally if network dropped so retry produces only ONE case
    if (err instanceof TypeError || /fetch|network/i.test(String(err))) {
      localStorage.setItem(PENDING_KEY, JSON.stringify(body));
      warn("Connection dropped — submission saved offline. Retry anytime (no duplicate).");
    }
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
  const miss = x.missing_fields || [];
  const missHtml = miss.length
    ? `<div class="missing-box"><b>Updated policy ${esc(x.policy_version || "")} requests missing details (same case ID):</b>${miss.map((m) => `<label>${esc(m.replaceAll("_", " "))}<input data-supp="${esc(m)}" placeholder="Enter ${esc(m.replaceAll("_", " "))}"></label>`).join("")}<button class="primary" onclick="sendSupplement()">Submit details</button></div>`
    : "";
  const escHtml = (x.esc_history || []).length
    ? `<div class="line"><b>Escalation history</b><br>${x.esc_history.map((e) => `<small>${date(e.time)} · ${esc(e.from_level)} → ${esc(e.to_level)} (${esc(e.reason)})</small><br>`).join("")}</div>`
    : "";
  page(
    1,
    `<section class="card narrow"><div class="eyebrow">PRIVATE RECEIPT &nbsp; / &nbsp; POLICY ${esc(x.policy_version || "V1")}</div><div class="row"><h2>${x.id}</h2>${tag(x.status)}</div><p>Private code &nbsp; <code>${esc(credentials.secret)}</code></p><h3>${cat(x.category)} · ${x.town}</h3><p>${dep(x.dept)} · Target ${date(x.due)} · Owner: <b>${esc(x.esc_owner || "Duty Officer")}</b></p>
 ${x.alert ? `<div class="flag-row">${tag(x.alert, true)}</div>` : ""}
 ${missHtml}
 ${x.status === "Resolved" ? `<div class="bubble">${esc(x.resolution)}<div class="steps"><button class="primary" onclick="feedback('Confirm')">${t("Confirm resolution", "निराकरण मान्य", "समाधान स्वीकारें")}</button><button onclick="feedback('Dispute')">${t("Dispute & reopen", "पुन्हा उघडा", "फिर खोलें")}</button></div><small>Silence never counts as agreement to close this case.</small></div>` : ""}
 ${escHtml}
 <h3>Updates · simulated WhatsApp</h3>${x.updates
   .slice()
   .reverse()
   .map(
     (u) =>
       `<div class="line"><small>${date(u.time)} · ${u.actor}</small><br>${esc(u.message)}</div>`,
   )
   .join(
     "",
   )}<div class="row no-print"><button onclick="window.print()">${t("Print receipt", "पावती प्रिंट करा", "रसीद प्रिंट करें")}</button><button onclick="home()">New report</button><button onclick="track()">Another case</button></div></section>`,
  );
  timer = setInterval(async () => {
    const y = await api("track", credentials);
    if (active === 1 && y.updates.length !== x.updates.length) showTrack();
  }, 5000);
}
async function sendSupplement() {
  const extra_fields = {};
  document.querySelectorAll("[data-supp]").forEach((el) => {
    if (el.value.trim()) extra_fields[el.dataset.supp] = el.value.trim();
  });
  await api("grievances/supplement", { ...credentials, extra_fields });
  warn("Details added to " + credentials.id);
  showTrack();
}
async function feedback(action) {
  await api("action", { ...credentials, action });
  showTrack();
}
function login(n) {
  page(
    n,
    `<section class="card narrow"><h2>Officer & Admin sign in</h2>
    <p><small>Sign in with your role-based account (RBAC) or use the local demo PIN below.</small></p>
    <form onsubmit="event.preventDefault();signInUser(${n})">
      <label>Username<input id="loginUser" placeholder="officer / supervisor / senior / admin" required></label>
      <label>Password<input type="password" id="loginPass" placeholder="Password" required></label>
      <button class="primary">Sign in</button>
    </form>
    <details style="margin-top:16px"><summary>Quick local demo PIN</summary>
      <form onsubmit="event.preventDefault();pin=$('loginCode').value;sessionToken='';currentUser={name:'Demo Admin (PIN)',role:'admin'};${n === 2 ? "desk" : "logs"}()">
        <label>Demo PIN<input type="password" id="loginCode" required></label>
        <button>Unlock with PIN</button>
      </form>
    </details></section>`,
  );
}
async function signInUser(n) {
  const res = await api("auth/login", {
    username: $("loginUser").value.trim(),
    password: $("loginPass").value,
  });
  sessionToken = res.token;
  pin = "";
  currentUser = { name: res.full_name, role: res.role, username: res.username };
  warn("Signed in as " + res.full_name + " (" + res.role + ")");
  if (n === 2) desk();
  else logs();
}
function entryScreen() {
  page(
    -1,
    `<div class="hero row"><div><div class="eyebrow">NANDED DISTRICT &nbsp; / &nbsp; GRIEVANCE REDRESSAL PORTAL</div><h1>Welcome to Nivaran</h1><p>Choose how you want to continue — Citizen reporting or Officer / Admin sign in.</p></div><select class="compact" aria-label="Language" onchange="localeIndex=+this.value;entryScreen()">${opts([0, 1, 2], localeIndex, (i) => ["English", "मराठी", "हिन्दी"][i])}</select></div>
    <div class="grid" style="grid-template-columns:1fr 1fr">
      <section class="card">
        <div class="eyebrow">CITIZEN PORTAL</div>
        <h2>${t("Report or track an issue", "तक्रार नोंदवा किंवा स्थिती पहा", "शिकायत दर्ज करें या स्थिति देखें")}</h2>
        <p>${t("No account needed. Submit in English, Marathi, Hindi or Hinglish (text or voice) and track privately with your code.", "खात्याची गरज नाही. मराठी, हिंदी, इंग्रजीमध्ये तक्रार नोंदवा आणि गुप्त कोडने स्थिती पहा.", "खाते की आवश्यकता नहीं। मराठी, हिंदी, अंग्रेज़ी में शिकायत दर्ज करें और निजी कोड से स्थिति देखें।")}</p>
        <div class="steps">
          <button class="primary" onclick="home()">${t("Continue as Citizen →", "नागरिक म्हणून पुढे जा →", "नागरिक के रूप में जारी रखें →")}</button>
          <button onclick="track()">${t("Track a case", "तक्रारीची स्थिती", "शिकायत की स्थिति")}</button>
        </div>
        <div class="flag-row">${tag(cfg.towns.length + " Talukas")} ${tag(Object.keys(cfg.deps).length + " Departments")} ${tag("Policy " + (cfg.policy_version || "V1"))}</div>
      </section>
      <section class="card">
        <div class="eyebrow">OFFICER & ADMIN SIGN IN</div>
        <h2>Department desk login</h2>
        <form onsubmit="event.preventDefault();signInUser(2)">
          <label>Username<input id="loginUser" placeholder="officer / supervisor / senior / admin" required></label>
          <label>Password<input type="password" id="loginPass" placeholder="Password" required></label>
          <button class="primary">Sign in to desk</button>
        </form>
        <details style="margin-top:14px"><summary>Quick local demo PIN</summary>
          <form onsubmit="event.preventDefault();pin=$('loginCode').value;sessionToken='';currentUser={name:'Demo Admin (PIN)',role:'admin'};desk()">
            <label>Demo PIN<input type="password" id="loginCode" required></label>
            <button>Unlock with PIN</button>
          </form>
        </details>
      </section>
    </div>`,
  );
}
function tools() {
  return "<button onclick=\"pin='';sessionToken='';currentUser=null;credentials=null;entryScreen()\">Sign out</button>";
}
let deskTab = "queue",
  stats = null,
  workOrders = [],
  tasksList = [],
  evList = [],
  policyInfo = null,
  hotspotsData = null;
async function desk(id, tab = deskTab) {
  if (!isSignedIn()) return login(2);
  deskTab = tab;
  try {
    [queue, stats, workOrders, cfg, policyInfo, tasksList, evList] = await Promise.all([
      api("queue", {}, true),
      api("stats", {}, true),
      api("work-orders", {}, true),
      api("config"),
      api("policy", {}, true),
      api("tasks", {}, true),
      api("evidence", {}, true),
    ]);
    if (deskTab === "hotspots") hotspotsData = await api("hotspots", {}, true);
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
    <button class="${deskTab === "queue" ? "active" : ""}" onclick="desk(undefined,'queue')">Queue (${queue.length})</button>
    <button class="${deskTab === "tasks" ? "active" : ""}" onclick="desk(undefined,'tasks')">Tasks / Deps (${tasksList.length})</button>
    <button class="${deskTab === "evidence" ? "active" : ""}" onclick="desk(undefined,'evidence')">Verify Photo (${evList.length})</button>
    <button class="${deskTab === "hotspots" ? "active" : ""}" onclick="desk(undefined,'hotspots')">Hotspots</button>
    <button class="${deskTab === "policy" ? "active" : ""}" onclick="desk(undefined,'policy')">Policy & Clock (${esc(policyInfo?.current_version || "V1")})</button>
    <button class="${deskTab === "workorders" ? "active" : ""}" onclick="desk(undefined,'workorders')">Work orders (${workOrders.length})</button>
    <button class="${deskTab === "history" ? "active" : ""}" onclick="desk(undefined,'history')">History RAG</button>
    <button class="${deskTab === "departments" ? "active" : ""}" onclick="desk(undefined,'departments')">Depts</button>
  </div>`;
  let body = "";
  if (deskTab === "queue") {
    body = `<div class="grid desk"><section class="card"><div class="row"><h3>${queue.length} reports</h3>${tag(queue.filter((x) => x.alert && !["Resolved", "Closed"].includes(x.status)).length + " alerts", true)}</div>
 <select aria-label="Filter" id="filter" onchange="list()"><option>All cases</option><option>Human review</option><option>Duplicates</option><option>Alerts</option><option>Reopened</option><option>Closed</option></select><div id="list"></div></section><section class="card" id="detail">Submit a report to begin.</section></div>`;
  } else if (deskTab === "tasks") {
    const caseOpts = opts(queue.map((x) => x.id), queue[0]?.id || "", (k) => k + " · " + cat(queue.find((q) => q.id === k).category));
    body = `<section class="card"><h3>Department dependencies & hand-off loops (Ext 03)</h3>
    <p>Link multiple tasks under one grievance. Road repair waits until Water Supply finishes the pipe; Electricity runs in parallel. Returning an unchanged task <b>A → B → A</b> stops transfers and escalates to a Senior Officer.</p>
    <div class="search-bar"><select id="tgid">${caseOpts}</select><button class="primary" onclick="loadBurstPipe()">Create Burst-Pipe 3-Task Chain</button></div>
    ${tasksList.length ? `<div style="overflow-x:auto"><table class="tbl"><thead><tr><th>Task</th><th>Case</th><th>Owner Dept</th><th>Readiness</th><th>Transfers</th><th>Actions</th></tr></thead><tbody>${tasksList.map((t) => `<tr><td><b>${esc(t.task_id)}</b><br><small>${esc(t.title)}</small></td><td>${esc(t.grievance_id)}</td><td>${esc(cfg.deps[t.owner_dept]?.department_name || t.owner_dept)}</td><td>${tag(t.readiness, t.blocked || t.loop_blocked)}</td><td><small>${t.transfer_count}${t.loop_blocked ? " · LOOP STOPPED" : ""}</small></td><td><div class="steps" style="margin:0"><button onclick="taskAct('${t.task_id}','Start')">Start</button><button onclick="taskAct('${t.task_id}','Complete')">Complete</button><select id="tr_${t.task_id}" style="width:120px;margin:0">${opts(Object.keys(cfg.deps), t.owner_dept === "D001" ? "D002" : "D001", (d) => d)}</select><button onclick="taskTransfer('${t.task_id}')">Transfer</button></div></td></tr>`).join("")}</tbody></table></div>` : "<p>No linked tasks yet. Select a case above and click <b>Create Burst-Pipe 3-Task Chain</b>.</p>"}</section>`;
  } else if (deskTab === "evidence") {
    const caseOpts = opts(queue.map((x) => x.id), queue[0]?.id || "", (k) => k + " · " + queue.find((q) => q.id === k).town);
    body = `<section class="card"><h3>Field verification & anti-spoofing (Ext 04)</h3>
    <p>Upload sample before/after photos + optional location & timestamp. Checks for reused photos (SHA-256), identical/cropped copies, location mismatch, and missing metadata. <b>Doubtful or uncertain evidence always goes to human review.</b></p>
    <label>Grievance<select id="egid">${caseOpts}</select></label>
    <div class="grid" style="grid-template-columns:1fr 1fr"><label>Before photo<input type="file" id="ebefore" accept="image/*"></label><label>After photo<input type="file" id="eafter" accept="image/*"></label></div>
    <div class="grid" style="grid-template-columns:1fr 1fr"><label>After photo location<input id="eloc" placeholder="e.g. Loha main road"></label><label>After photo timestamp (ISO)<input id="ets" placeholder="e.g. 2026-12-29T18:00:00"></label></div>
    <button class="primary" onclick="verifyPhotos()">Verify repair evidence</button>
    <h3 style="margin-top:20px">Recent verification reports</h3>
    ${evList.length ? evList.map((e) => `<div class="line"><div class="row"><b>${esc(e.ev_id)} · ${esc(e.grievance_id)}</b>${tag(e.verdict, e.needs_human)}</div>${e.matched?.map((m) => `<p style="color:#086454;margin:4px 0">✔ ${esc(m)}</p>`).join("") || ""}${e.suspicious?.map((m) => `<p style="color:#9b1c1c;margin:4px 0">⚠ ${esc(m)}</p>`).join("") || ""}${e.uncertain?.map((m) => `<p style="color:#874b05;margin:4px 0">? ${esc(m)}</p>`).join("") || ""}<small>${esc(e.disclaimer)}</small></div>`).join("") : "<p>No evidence checks yet.</p>"}</section>`;
  } else if (deskTab === "hotspots") {
    const hs = hotspotsData || { recurring_hotspots: [], cross_category_clusters: [], single_incident_bursts: [] };
    body = `<section class="card"><h3>Recurring hotspots & root causes (Ext 06)</h3>
    <p>Separates <b>single-incident bursts</b> (≤7 days) from <b>recurring chronic issues</b> (weeks/months apart). Advisory only — requires officer review.</p>
    <h4>Recurring hotspots (${hs.recurring_hotspots.length})</h4>
    ${hs.recurring_hotspots.map((h) => `<div class="line"><div class="row"><b>${esc(h.town)} · ${esc(h.category)}</b>${tag(h.count + " cases / " + h.span_days + "d", true)}</div><small>${esc(h.first_date)} → ${esc(h.last_date)} · Cases: ${esc(h.case_ids.join(", "))}</small><br>${esc(h.possible_cause)}<br><small><b>Proposed:</b> ${esc(h.proposed_action)} · <i>${esc(h.uncertainty)}</i></small></div>`).join("") || "<p>None detected yet.</p>"}
    <h4 style="margin-top:16px">Cross-category root-cause clusters (${hs.cross_category_clusters.length})</h4>
    ${hs.cross_category_clusters.map((h) => `<div class="line"><div class="row"><b>${esc(h.town)} · ${esc(h.cluster)}</b>${tag(h.categories.join(", "))}</div><small>${h.count} cases (${esc(h.first_date)} → ${esc(h.last_date)}) · ${esc(h.case_ids.join(", "))}</small><br>${esc(h.possible_cause)}</div>`).join("") || "<p>None detected yet.</p>"}
    <h4 style="margin-top:16px">Single-incident bursts — use duplicate grouping (${hs.single_incident_bursts.length})</h4>
    ${hs.single_incident_bursts.map((h) => `<div class="line"><b>${esc(h.town)} · ${esc(h.category)}</b> (${h.count} reports in ${h.span_days}d): ${esc(h.case_ids.join(", "))}<br><small>${esc(h.note)}</small></div>`).join("") || "<p>None right now.</p>"}</section>`;
  } else if (deskTab === "policy") {
    body = `<div class="grid" style="grid-template-columns:1fr 1fr">
    <section class="card"><h3>Live policy & schema updates (Ext 01)</h3>
    <p>Active version: ${tag(policyInfo?.current_version || "V1")} — takes effect immediately with <b>zero restart</b>, keeps case IDs & recalculates deadlines from original submission date.</p>
    <div class="steps"><button class="primary" onclick="applyPreset('V2')">Apply V2 (C001 → D002, 4d + landmark)</button><button onclick="applyPreset('V3')">Apply V3 (Water 3d)</button><button onclick="applyPreset('V4')">Apply V4 (Tighten safety)</button><button onclick="testBadPolicy()">Test invalid update</button></div>
    <h4>Applied history</h4>${(policyInfo?.applied || []).map((a) => `<div class="line"><b>${esc(a.version)}</b> <small>${date(a.applied_at)}</small><br><small>${esc(a.summary)}</small></div>`).join("") || "<small>Running default V1 master CSV.</small>"}</section>
    <section class="card"><h3>Simulated clock & reminders (Ext 05 & 07)</h3>
    <p>Current clock: <b>${date(cfg.simulated_now)}</b> (${cfg.clock_offset_hours >= 0 ? "+" : ""}${cfg.clock_offset_hours || 0}h offset)</p>
    <div class="steps"><button class="primary" onclick="advClock(24)">Advance +24h</button><button onclick="advClock(120)">Advance +5 days</button><button onclick="resetClock()">Reset clock</button></div>
    <hr style="border:0;border-top:1px solid #dde5e2;margin:16px 0">
    <h4>Silent citizen reminders (Ext 05)</h4>
    <p>Silence never closes a case. Sends mock WhatsApp reminders and flags urgent unanswered cases.</p>
    <button onclick="sendReminders()">Send reminders now</button></section></div>`;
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
    `<div class="hero row"><div><div class="eyebrow">OFFICER DESK &nbsp; / &nbsp; NANDED ${currentUser ? "· " + esc(currentUser.name) + " (" + esc(currentUser.role) + ")" : ""}</div><h1>${deskTab === "queue" ? "Case queue" : deskTab === "workorders" ? "Work orders" : deskTab === "history" ? "Case memory" : deskTab === "tasks" ? "Tasks & dependencies" : deskTab === "evidence" ? "Field verification" : deskTab === "hotspots" ? "Hotspots" : deskTab === "policy" ? "Policy & clock" : "Departments"}</h1></div><div class="steps"><button onclick="desk()">Refresh</button><button onclick="downloadExport('csv')">Export CSV</button><button onclick="downloadExport('json')">Export JSON</button><button onclick="logs('outbox')">Dispatch log</button>${tools()}</div></div>
    ${kpiHtml}${tabsHtml}${body}`,
  );
  if (deskTab === "queue") list(id);
  if (deskTab === "history") searchHistory();
}
async function applyPreset(preset) {
  const res = await api("policy/apply", { preset }, true);
  warn(res.idempotent_skip ? res.message : `Applied ${res.version}: ${res.summary}`);
  desk(undefined, "policy");
}
async function testBadPolicy() {
  try {
    await api("policy/apply", { payload: { version: "V99", category_changes: { C001: { responsible_department_id: "D999" } } } }, true);
  } catch {}
}
async function advClock(hours) {
  const res = await api("clock/advance", { hours }, true);
  warn(`Clock +${hours}h → ${res.escalated.length} case(s) escalated`);
  desk(undefined, "policy");
}
async function resetClock() {
  await api("clock/reset", {}, true);
  warn("Simulated clock reset.");
  desk(undefined, "policy");
}
async function sendReminders() {
  const res = await api("reminders/run", { after_hours: 0 }, true);
  warn(`Sent ${res.reminded.length} reminder(s), flagged ${res.flagged_urgent.length} urgent.`);
  desk(undefined, "policy");
}
async function loadBurstPipe() {
  const grievance_id = $("tgid")?.value;
  if (!grievance_id) return warn("Submit a case first.");
  await api("tasks", { grievance_id, preset: "burst_pipe" }, true);
  warn("Created 3-task burst-pipe chain on " + grievance_id);
  desk(undefined, "tasks");
}
async function taskAct(task_id, action) {
  await api("tasks/action", { task_id, action }, true);
  desk(undefined, "tasks");
}
async function taskTransfer(task_id) {
  const to_dept = $("tr_" + task_id)?.value;
  const res = await api("tasks/action", { task_id, action: "Transfer", to_dept, reason: "Re-routed" }, true);
  if (res.loop_blocked) warn(res.message);
  desk(undefined, "tasks");
}
function fileToDataUrl(input) {
  return new Promise((resolve) => {
    const f = input?.files?.[0];
    if (!f) return resolve("");
    const r = new FileReader();
    r.onload = () => resolve(String(r.result || ""));
    r.readAsDataURL(f);
  });
}
async function verifyPhotos() {
  const grievance_id = $("egid")?.value;
  if (!grievance_id) return warn("Submit a case first.");
  const [before_photo, after_photo] = await Promise.all([
    fileToDataUrl($("ebefore")),
    fileToDataUrl($("eafter")),
  ]);
  const res = await api(
    "evidence",
    {
      grievance_id,
      submit: true,
      before_photo,
      after_photo,
      after_meta: { location: $("eloc")?.value || "", timestamp: $("ets")?.value || "" },
    },
    true,
  );
  warn(res.verdict);
  desk(undefined, "evidence");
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
 <h2>${cat(x.category)}</h2><p>${esc(x.description)}</p><div class="steps">${tag(x.sentiment)} ${tag(x.confidence + "% confidence")} ${tag(x.status, x.manual)} ${tag("Policy " + (x.policy_version || "V1"))} ${x.llm_model ? tag("AI: " + x.llm_model) : ""}</div>
 ${(x.injection_flags || []).length ? `<div class="missing-box" style="background:#fde8e8;border-color:#f5bcbc;color:#9b1c1c"><b>Prompt injection blocked:</b> ${esc(x.injection_flags.map((i) => i.label).join("; "))} — permissions unchanged.</div>` : ""}
 ${x.llm_summary ? `<div class="bubble" style="margin:8px 0;background:#eef6ff"><b>AI Summary (${esc(x.llm_model)}):</b> ${esc(x.llm_summary)}<br><small>Advisory summary — verify independently.</small></div>` : ""}
 <div class="bubble"><b>${x.reason}</b> · ${x.category} ${x.protected ? "· Identity withheld" : ""}<br>${esc(x.assignee)}${x.work_order_id ? ` · <code>${esc(x.work_order_id)}</code>` : ""} · Level: <b>${esc(x.esc_owner || "Duty Officer")}</b><br><small>Priority includes urgency (${x.urgent ? "yes" : "no"}) and broad impact (${x.many ? "yes" : "no"}). Estimates require review.</small></div>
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
  if (!isSignedIn()) return login(3);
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
  entryScreen();
});
