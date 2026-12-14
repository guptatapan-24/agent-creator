// Agent Control Center front end (plain JS, no build step).
const S = { meta: null, agents: [], sel: null, tab: "overview", lastEv: 0, events: [], showThinking: true,
  creating: false, dashEv: 0, dashEvents: [], summary: null, openRun: null };
const $ = (q, el = document) => el.querySelector(q);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString([], { hour12: false }) : "—");
const fmtDate = (ts) => (ts ? new Date(ts * 1000).toLocaleString([], { hour12: false }) : "—");
const ago = (ts) => {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};
const until = (ts) => {
  if (!ts) return "—";
  const s = ts - Date.now() / 1000;
  if (s <= 0) return "now";
  if (s < 3600) return `in ${Math.ceil(s / 60)} min`;
  if (s < 86400) return `in ${Math.round(s / 3600)} h (${fmtTime(ts).slice(0, 5)})`;
  return fmtDate(ts);
};
const dur = (a, b) => { if (!a || !b) return "—"; const s = b - a; return s < 60 ? `${s.toFixed(1)}s` : `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`; };
const fmtInterval = (s) => (s % 86400 === 0 ? `${s / 86400} day(s)` : s % 3600 === 0 ? `${s / 3600} hour(s)` : s % 60 === 0 ? `${s / 60} min` : `${s}s`);
const MODE_LABEL = { on_demand: "Chat / on demand", scheduled: "Scheduled", once: "One-off task" };
const scheduleText = (a) => a.mode !== "scheduled" ? MODE_LABEL[a.mode] : a.schedule_type === "daily" ? `Daily at ${a.schedule_times}` : `Every ${fmtInterval(a.interval_seconds)}`;
const BUSY = new Set(["stopping", "restarting", "starting"]);
const toolLabel = (k) => S.meta.tools.find((t) => t.key === k)?.label || k;

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : (j.detail || []).map((d) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ");
    } catch {}
    throw new Error(msg);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  clearTimeout(toast.h);
  toast.h = setTimeout(() => t.classList.add("hidden"), 4000);
}

function download(name, data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const current = () => S.agents.find((a) => a.id === S.sel);

// ------------------------------------------------------------------ sidebar
function renderSidebar() {
  const running = S.agents.filter((a) => a.desired_state === "running").length;
  const busy = S.agents.filter((a) => a.status === "working").length;
  $("#stats").innerHTML = `
    <div class="stat"><b>${S.agents.length}</b><span>agents</span></div>
    <div class="stat"><b>${running}</b><span>running</span></div>
    <div class="stat"><b>${busy}</b><span>working</span></div>`;
  const f = $("#search").value.toLowerCase();
  $("#agentList").innerHTML = `<li data-home class="${!S.sel && !S.creating ? "active" : ""}"><span class="dot home"></span><div>Dashboard</div></li>` +
    (S.agents.filter((a) => a.name.toLowerCase().includes(f))
      .map((a) => `<li data-id="${a.id}" class="${a.id === S.sel ? "active" : ""}">
        <span class="dot ${esc(a.status)}"></span>
        <div><div>${esc(a.name)}</div><div class="meta">${esc(a.status)} · ${esc(scheduleText(a))}</div></div></li>`)
      .join("") || `<li class="meta">No agents yet</li>`);
}

// ------------------------------------------------------------------ dashboard
function renderDashboard() {
  const main = $("#main");
  main.innerHTML = `
    <div class="head"><div><h1>Dashboard</h1><div class="desc">All your agents at a glance.</div></div>
      <div class="actions">
        <button data-dash="start-all">▶ Start all</button><button data-dash="stop-all">■ Stop all</button>
        <button data-dash="import">⇪ Import agent</button><button class="primary" data-dash="new">+ New agent</button>
        <input type="file" id="importFile" accept=".json,application/json" class="hidden">
      </div></div>
    <div id="sumCards" class="cards" style="margin-top:16px"></div>
    <h3 class="section">Agents</h3>
    <div id="agentCards" class="agent-cards"></div>
    <h3 class="section">Recent activity (all agents)</h3>
    <div class="panel feed" id="dashFeed"><span class="hint">Loading…</span></div>`;
  $("#importFile").onchange = importFile;
  S.dashEv = 0; S.dashEvents = [];
  updateDashboard();
  pollDashFeed();
}

function updateDashboard() {
  const sc = $("#sumCards"), ac = $("#agentCards");
  if (!sc || !ac) return;
  const s = S.summary || {};
  sc.innerHTML = [["Agents", s.agents], ["Running", s.running], ["Working now", s.working], ["Runs (24 h)", s.runs_24h],
    ["Failed runs (24 h)", s.errors_24h], ["Tokens (24 h)", (s.tokens_24h || 0).toLocaleString()]]
    .map(([k, v]) => `<div class="card"><div class="k">${k}</div><div class="v">${esc(v ?? "—")}</div></div>`).join("");
  if (!S.agents.length) {
    ac.innerHTML = `<div class="empty-card">No agents yet. Click <b>+ New agent</b> and pick a template: you can have a working agent in under a minute.</div>`;
    return;
  }
  ac.innerHTML = S.agents.map((a) => {
    const on = a.desired_state === "running";
    const lr = a.last_run;
    return `<div class="agent-card" data-open="${a.id}">
      <div class="ac-top"><span class="dot ${esc(a.status)}"></span><b>${esc(a.name)}</b><span class="badge ${esc(a.status)}">${esc(a.status)}</span></div>
      <div class="hint ac-desc">${esc(a.description || "No description")}</div>
      <div class="ac-meta"><span>${esc(scheduleText(a))}</span>${a.next_run_at ? `<span>next ${until(a.next_run_at)}</span>` : ""}</div>
      <div class="ac-meta"><span>Last run: ${lr ? `<span class="rs ${esc(lr.status)}">${esc(lr.status)}</span> ${ago(lr.finished_at)}` : "none yet"}</span><span>${a.runs} runs</span></div>
      <div class="ac-actions">
        ${on ? `<button data-quick="stop" data-id="${a.id}" ${BUSY.has(a.status) ? "disabled" : ""}>■ Stop</button>` : `<button data-quick="start" data-id="${a.id}" ${BUSY.has(a.status) ? "disabled" : ""}>▶ Start</button>`}
        ${a.mode !== "once" ? `<button data-quick="chat" data-id="${a.id}">💬 Chat</button>` : ""}
        ${a.task ? `<button data-quick="run" data-id="${a.id}">⚡ Run</button>` : ""}
      </div></div>`;
  }).join("");
}

async function pollDashFeed() {
  const f = $("#dashFeed");
  if (!f) return;
  const evs = await api(`/api/activity?after=${S.dashEv}&limit=60`);
  if (evs.length || !S.dashEv) {
    S.dashEvents.push(...evs);
    if (evs.length) S.dashEv = evs[evs.length - 1].id;
    S.dashEvents = S.dashEvents.slice(-60);
    f.innerHTML = S.dashEvents.slice().reverse().map((e) => evHtml(e, true)).join("") || `<span class="hint">No activity yet.</span>`;
  }
}

async function importFile(e) {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    const created = await api("/api/agents/import", { method: "POST", body: data });
    toast(`Imported ${created.map((a) => a.name).join(", ")} (stopped; start when ready)`);
    await refresh();
    select(created[0].id, "configure");
  } catch (err) { toast(`Import failed: ${err.message}`, true); }
  e.target.value = "";
}

// ------------------------------------------------------------------ agent view
function select(id, tab = "overview") {
  S.sel = id; S.tab = tab; S.lastEv = 0; S.events = []; S.creating = false; S.openRun = null;
  if (id) history.replaceState(null, "", "#" + id); else history.replaceState(null, "", "#");
  renderSidebar(); renderMain();
}

function renderMain() {
  const main = $("#main");
  if (S.creating) return renderForm(null, main);
  const a = current();
  if (!a) return renderDashboard();
  main.innerHTML = headHtml(a) + `
    <div class="tabs">
      ${[["overview", "Overview"], ["activity", "Live activity"], ["chat", "Chat"], ["runs", "Runs"], ["configure", "Configure"], ["files", "Files & memory"], ["log", "Process log"]]
        .map(([t, l]) => `<button data-tab="${t}" class="${S.tab === t ? "active" : ""}">${l}</button>`).join("")}
    </div>
    <div id="tabBody"></div>`;
  renderTab();
}

function headHtml(a) {
  const on = a.desired_state === "running";
  const busy = BUSY.has(a.status);
  return `<div id="agentHead">
    <div class="head">
      <div>
        <h1>${esc(a.name)} <span class="badge ${esc(a.status)}">${esc(a.status)}</span></h1>
        <div class="desc">${esc(a.description || "No description")} · <span class="hint">${a.id} · v${a.version}</span></div>
      </div>
      <div class="actions">
        ${on ? `<button data-act="stop" ${a.status === "stopping" ? "disabled" : ""}>■ ${a.status === "stopping" ? "Stopping…" : "Stop"}</button>`
             : `<button class="primary" data-act="start" ${busy ? "disabled" : ""}>▶ ${a.status === "stopping" ? "Stopping…" : "Start"}</button>`}
        <button data-act="restart" ${busy ? "disabled" : ""}>↻ Restart</button>
        ${a.task ? `<button data-act="run">⚡ Run task now</button>` : ""}
        <button data-act="duplicate" title="Make a copy with the same settings">⧉ Duplicate</button>
        <button data-act="export" title="Download this agent's settings as a file">⇩ Export</button>
        <button class="danger" data-act="delete">Delete</button>
      </div>
    </div></div>`;
}

function renderTab() {
  const a = current();
  const body = $("#tabBody");
  if (!a || !body) return;
  if (S.tab === "overview") {
    body.innerHTML = `<div id="ovCards"></div>
      <div class="panel"><h3>What it does</h3>
        <div class="hint">Instructions</div><div class="pre">${esc(a.system_prompt || "(default)")}</div>
        ${a.task ? `<div class="hint" style="margin-top:10px">Task</div><div class="pre">${esc(a.task)}</div>` : ""}
        <div class="hint" style="margin-top:10px">Tools</div>
        <div>${[...a.tools.map(toolLabel), ...a.custom_tools.map((t) => t.name + " (webhook)")].map((x) => `<span class="badge">${esc(x)}</span>`).join(" ") || "none"}</div>
      </div>
      <div class="panel"><h3>Recent activity</h3><div class="feed" id="miniFeed">Loading…</div></div>`;
    updateOverview();
  } else if (S.tab === "activity") {
    body.innerHTML = `<div class="feed-tools">
        <label class="check"><input type="checkbox" id="thk" ${S.showThinking ? "checked" : ""}> show reasoning</label>
        <span class="hint">Updates live. Newest at the bottom.</span></div>
      <div class="feed panel" id="feed"></div>`;
    $("#thk").onchange = (e) => { S.showThinking = e.target.checked; drawFeed(); };
    S.lastEv = 0; S.events = [];
    pollEvents();
  } else if (S.tab === "chat") {
    if (a.mode === "once") { body.innerHTML = `<p class="hint">One-off agents don't chat. Switch the mode under Configure to talk to it.</p>`; return; }
    body.innerHTML = `<div class="chat" id="chat"></div>
      <div class="composer"><textarea id="chatIn" placeholder="Message ${esc(a.name)}… (Enter to send, Shift+Enter for a new line)"></textarea>
        <div style="display:flex;flex-direction:column;gap:6px"><button class="primary" id="sendBtn">Send</button>
        <button id="clearMem" title="Forget previous conversation">Clear chat memory</button></div></div>
      <p class="hint">${a.memory ? "Chat memory is on: the agent remembers earlier messages until cleared." : "Chat memory is off: each message is handled on its own."}</p>`;
    const send = async () => {
      const v = $("#chatIn").value.trim();
      if (!v) return;
      $("#chatIn").value = "";
      try { await api(`/api/agents/${a.id}/messages`, { method: "POST", body: { content: v } }); pollChat(); } catch (e) { toast(e.message, true); }
    };
    $("#sendBtn").onclick = send;
    $("#chatIn").onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } };
    $("#clearMem").onclick = async () => { await api(`/api/agents/${a.id}/clear-memory`, { method: "POST" }); toast("Chat memory cleared"); };
    $("#chatIn").focus();
    pollChat();
  } else if (S.tab === "runs") {
    loadRuns(a);
  } else if (S.tab === "configure") {
    renderForm(a, body);
  } else if (S.tab === "files") {
    loadFiles(a);
  } else if (S.tab === "log") {
    body.innerHTML = `<p class="hint">Raw output of the agent's process (useful when it crashes).</p><pre class="log" id="log">Loading…</pre>`;
    api(`/api/agents/${a.id}/log`).then((t) => { const l = $("#log"); if (l) { l.textContent = t; l.scrollTop = l.scrollHeight; } });
  }
}

function updateOverview() {
  const a = current(), el = $("#ovCards");
  if (!a || !el) return;
  const cards = [
    ["Status", a.status], ["Process", a.worker_pid || a.pid ? `pid ${a.worker_pid || a.pid}` : "not running"],
    ["Schedule", scheduleText(a)], ["Next run", a.mode === "scheduled" ? until(a.next_run_at) : "—"],
    ["Model", a.model], ["Temperature", a.temperature], ["Runs", a.runs],
    ["Tokens in / out", `${a.tokens_in.toLocaleString()} / ${a.tokens_out.toLocaleString()}`],
    ["Queued messages", a.pending], ["Auto-restarts", a.restarts],
    ["Last activity", ago(a.last_activity)], ["Heartbeat", ago(a.last_heartbeat)],
  ];
  el.innerHTML = `<div class="cards">${cards.map(([k, v]) => `<div class="card"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("")}</div>
    ${a.last_error ? `<div class="error-box"><b>Last error:</b> ${esc(a.last_error)}</div>` : ""}`;
  api(`/api/agents/${a.id}/events?limit=8`).then((evs) => {
    const m = $("#miniFeed");
    if (m) m.innerHTML = evs.length ? evs.map((e) => evHtml(e)).join("") : `<span class="hint">Nothing yet.</span>`;
  });
}

function evHtml(e, withAgent = false) {
  return `<div class="ev ${esc(e.kind)} ${withAgent ? "wide" : ""}"><span class="t">${fmtTime(e.ts)}</span>
    ${withAgent ? `<a href="#" class="agent-link" data-open="${esc(e.agent_id)}">${esc(e.agent_name)}</a>` : ""}
    <span class="kind">${esc(e.kind.replace(/_/g, " "))}</span><span class="body">${esc(e.summary)}</span></div>`;
}

function drawFeed() {
  const f = $("#feed");
  if (!f) return;
  const nearBottom = f.scrollHeight - f.scrollTop - f.clientHeight < 80;
  const evs = S.events.filter((e) => S.showThinking || e.kind !== "thinking");
  f.innerHTML = evs.map((e) => evHtml(e)).join("") || `<span class="hint">No activity yet. Start the agent, run its task, or chat with it.</span>`;
  if (nearBottom) f.scrollTop = f.scrollHeight;
}

async function pollEvents() {
  const a = current();
  if (!a || S.tab !== "activity") return;
  const evs = await api(`/api/agents/${a.id}/events?after=${S.lastEv}`);
  if (evs.length || !S.lastEv) {
    S.events.push(...evs);
    if (evs.length) S.lastEv = evs[evs.length - 1].id;
    S.events = S.events.slice(-1000);
    drawFeed();
  }
}

async function pollChat() {
  const a = current(), el = $("#chat");
  if (!a || !el) return;
  const msgs = (await api(`/api/agents/${a.id}/messages`)).filter((m) => m.kind === "chat" || m.kind === "agent");
  const html = msgs.map((m) => `<div class="msg user ${m.kind === "agent" ? "from-agent" : ""}">${esc(m.content)}</div>` +
    (m.status === "done" ? `<div class="msg agent">${esc(m.response || "(no text reply)")}</div>`
      : m.status === "error" ? `<div class="msg agent err">${esc(m.response)}</div>`
      : `<div class="msg agent pending">${m.status === "processing" ? "working… (see Live activity)" : a.desired_state === "running" ? "queued…" : "queued — agent is starting…"}</div>`)).join("");
  if (el.dataset.h !== html) { el.innerHTML = html || `<span class="hint">Say hello to start.</span>`; el.dataset.h = html; $("#main").scrollTop = 1e9; }
}

async function loadRuns(a) {
  const body = $("#tabBody");
  const runs = await api(`/api/agents/${a.id}/runs`);
  if (!body || S.tab !== "runs") return;
  body.innerHTML = runs.length ? `<p class="hint">Every task run and chat reply, newest first. Click a run to see each step.</p>
    <table class="runs"><thead><tr><th>#</th><th>Started</th><th>Source</th><th>Input</th><th>Status</th><th>Duration</th><th>Model calls</th><th>Tools</th><th>Tokens</th></tr></thead>
    <tbody>${runs.map((r) => `<tr data-run="${r.id}" class="${S.openRun === r.id ? "open" : ""}"><td>${r.id}</td><td>${fmtDate(r.started_at)}</td><td>${esc(r.source)}</td>
      <td class="clip">${esc(r.input)}</td><td><span class="rs ${esc(r.status)}">${esc(r.status)}</span></td><td>${r.finished_at ? dur(r.started_at, r.finished_at) : "running…"}</td>
      <td>${r.steps}</td><td>${r.tool_calls}</td><td>${(r.tokens_in + r.tokens_out).toLocaleString()}</td></tr>
      ${S.openRun === r.id ? `<tr class="run-detail"><td colspan="9"><div class="pre result"><b>Result:</b> ${esc(r.result || "—")}</div><div class="feed" id="runFeed">Loading…</div></td></tr>` : ""}`).join("")}</tbody></table>`
    : `<p class="hint">No runs yet.</p>`;
  if (S.openRun) {
    const evs = await api(`/api/runs/${S.openRun}/events`);
    const f = $("#runFeed");
    if (f) f.innerHTML = evs.map((e) => evHtml(e)).join("") || `<span class="hint">No steps recorded.</span>`;
  }
}

async function loadFiles(a) {
  const body = $("#tabBody");
  const [files, mem] = await Promise.all([api(`/api/agents/${a.id}/files`), api(`/api/agents/${a.id}/memory`)]);
  if (!body || S.tab !== "files") return;
  body.innerHTML = `
    <div class="panel"><h3>Workspace files</h3>
      <p class="hint">The agent's private folder (needs the "Workspace files" tool). On disk: <code>data\\workspaces\\${a.id}</code></p>
      ${files.length ? `<table class="files">${files.map((f) => `<tr><td><a href="#" data-file="${esc(f.path)}">${esc(f.path)}</a></td><td class="hint">${f.size.toLocaleString()} bytes</td><td class="hint">${fmtDate(f.modified)}</td><td><button class="small danger" data-delfile="${esc(f.path)}">Delete</button></td></tr>`).join("")}</table>` : `<p>No files yet.</p>`}
      <pre class="log hidden" id="fileView"></pre></div>
    <div class="panel"><h3>Long-term memory</h3>
      <p class="hint">Facts the agent saved with the "Long-term memory" tool. They survive restarts.</p>
      ${mem.length ? `<table class="files">${mem.map((m) => `<tr><td><b>${esc(m.key)}</b></td><td>${esc(m.value)}</td><td class="hint">${ago(m.updated_at)}</td><td><button class="small danger" data-forget="${esc(m.key)}">Forget</button></td></tr>`).join("")}</table>
        <button class="danger" id="forgetAll" style="margin-top:8px">Forget everything</button>` : `<p>Nothing remembered yet.</p>`}</div>`;
  const enc = (p) => p.split("/").map(encodeURIComponent).join("/");
  body.querySelectorAll("[data-file]").forEach((l) => (l.onclick = async (e) => {
    e.preventDefault();
    const v = $("#fileView");
    v.textContent = await api(`/api/agents/${a.id}/files/${enc(l.dataset.file)}`);
    v.classList.remove("hidden");
  }));
  body.querySelectorAll("[data-delfile]").forEach((b) => (b.onclick = async () => {
    if (!confirm(`Delete ${b.dataset.delfile}?`)) return;
    await api(`/api/agents/${a.id}/files/${enc(b.dataset.delfile)}`, { method: "DELETE" });
    loadFiles(a);
  }));
  body.querySelectorAll("[data-forget]").forEach((b) => (b.onclick = async () => {
    await api(`/api/agents/${a.id}/memory?key=${encodeURIComponent(b.dataset.forget)}`, { method: "DELETE" });
    loadFiles(a);
  }));
  const fa = $("#forgetAll");
  if (fa) fa.onclick = async () => { if (confirm("Forget everything this agent remembered?")) { await api(`/api/agents/${a.id}/memory`, { method: "DELETE" }); loadFiles(a); } };
}

// ------------------------------------------------------------------ create / edit form
const DEFAULTS = { name: "", description: "", model: "remai", temperature: 0.7, max_tokens: 4096, system_prompt: "", mode: "on_demand", task: "",
  schedule_type: "interval", interval_seconds: 3600, schedule_times: "09:00", max_steps: 15, tools: ["current_time"], custom_tools: [], auto_restart: true, memory: true };

function renderForm(a, target, preset, tplKey) {
  const isNew = !a;
  const d = { ...DEFAULTS, ...(a || preset || {}) };
  if (!d.model) d.model = S.meta.models[0].id;
  const unit = d.interval_seconds % 86400 === 0 ? 86400 : d.interval_seconds % 3600 === 0 ? 3600 : d.interval_seconds % 60 === 0 ? 60 : 1;
  const cats = [...new Set(S.meta.templates.map((t) => t.category))];
  const toolCats = [...new Set(S.meta.tools.map((t) => t.category))];
  const feat = S.meta.features || {};
  const toolNote = (t) => t.key === "send_email" && !feat.smtp ? `<small class="warn">Not set up yet: set ACC_SMTP_HOST etc. (see README)</small>`
    : t.key === "send_email" && feat.email_me ? `<small>"Email me" goes to ${esc(feat.email_me)}</small>`
    : t.key === "web_search" && feat.brave_search ? `<small>Using Brave Search</small>` : "";
  target.innerHTML = `
    ${isNew ? `<h1 style="margin-top:0">Create a new agent</h1>
      <label>Start from a template</label>
      <select id="tpl">${cats.map((c) => `<optgroup label="${esc(c)}">${S.meta.templates.filter((t) => t.category === c).map((t) => `<option value="${t.key}" ${tplKey === t.key ? "selected" : ""}>${esc(t.label)}</option>`).join("")}</optgroup>`).join("")}</select>`
      : `<p class="hint">Saving creates a new configuration version. A running agent is restarted so the change takes effect.</p>`}
    <form id="agentForm" autocomplete="off">
      <div class="grid2">
        <div><label>Name</label><input name="name" required maxlength="80" value="${esc(d.name)}"></div>
        <div><label>Short description <span class="hint">(optional; other agents see it)</span></label><input name="description" value="${esc(d.description)}"></div>
      </div>
      <label>Instructions / personality <span class="hint">— who the agent is and how it should behave</span></label>
      <textarea name="system_prompt" rows="5" placeholder="e.g. You are a friendly support agent for our product. Always answer in under 100 words.">${esc(d.system_prompt)}</textarea>

      <div class="grid2">
        <div><label>How it runs</label>
          <select name="mode">
            <option value="on_demand" ${d.mode === "on_demand" ? "selected" : ""}>Chat / on demand — waits for messages</option>
            <option value="scheduled" ${d.mode === "scheduled" ? "selected" : ""}>Scheduled — repeats a task automatically</option>
            <option value="once" ${d.mode === "once" ? "selected" : ""}>One-off — runs a task once, then stops</option>
          </select></div>
        <div id="schedBox"><label>Schedule</label>
          <div class="row-inline">
            <select name="schedule_type" style="width:auto">
              <option value="interval" ${d.schedule_type === "interval" ? "selected" : ""}>every</option>
              <option value="daily" ${d.schedule_type === "daily" ? "selected" : ""}>daily at</option></select>
            <span id="intervalBox" class="row-inline"><input name="interval_n" type="number" min="1" value="${d.interval_seconds / unit}" style="width:90px">
              <select name="interval_unit" style="width:auto">${[[60, "minutes"], [3600, "hours"], [86400, "days"], [1, "seconds"]].map(([v, l]) => `<option value="${v}" ${unit === v ? "selected" : ""}>${l}</option>`).join("")}</select></span>
            <input name="schedule_times" id="timesBox" placeholder="09:00, 18:30" value="${esc(d.schedule_times)}" title="Times of day (24-hour, this computer's time zone), separated by commas">
          </div></div>
      </div>
      <label>Task <span class="hint" id="taskHint"></span></label>
      <textarea name="task" rows="3" placeholder="e.g. Check https://status.example.com and write a one-line summary to status-log.md">${esc(d.task)}</textarea>

      <label>Tools the agent may use</label>
      ${toolCats.map((c) => `<div class="tool-cat">${esc(c)}</div><div class="tool-grid">${S.meta.tools.filter((t) => t.category === c).map((t) => `
        <label class="tool-opt ${t.warning ? "risky" : ""}"><input type="checkbox" name="tool" value="${t.key}" ${d.tools.includes(t.key) ? "checked" : ""}>
          <span>${esc(t.label)}<small>${esc(t.desc)}</small>${t.warning ? `<small class="warn">⚠ ${esc(t.warning)}</small>` : ""}${toolNote(t)}</span></label>`).join("")}</div>`).join("")}

      <label>Custom tools (webhooks) <span class="hint">— connect the agent to your own systems: it calls your URL with the parameters you define</span></label>
      <div id="ctools"></div>
      <button type="button" id="addTool" style="margin-top:8px">+ Add custom tool</button>

      <details style="margin-top:16px"><summary><b>Advanced</b></summary>
        <div class="grid2">
          <div><label>Model <span class="hint">— remai unless your organisation has a premium model</span></label><input name="model" list="modelList" value="${esc(d.model)}"><datalist id="modelList">${S.meta.models.map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("")}</datalist></div>
          <div><label>Temperature <span class="hint">— 0 = focused and repeatable, 1+ = more creative</span></label><input name="temperature" type="number" min="0" max="2" step="0.1" value="${d.temperature}"></div>
          <div><label>Max tokens per reply <span class="hint">— longer replies cost more REM Credits</span></label><input name="max_tokens" type="number" min="16" max="64000" value="${d.max_tokens}"></div>
          <div><label>Max steps per run <span class="hint">— limit on model calls per task</span></label><input name="max_steps" type="number" min="1" max="100" value="${d.max_steps}"></div>
          <div><label class="check"><input type="checkbox" name="auto_restart" ${d.auto_restart ? "checked" : ""}> Restart automatically if it crashes</label>
            <label class="check"><input type="checkbox" name="memory" ${d.memory ? "checked" : ""}> Remember earlier chat messages</label></div>
        </div>
      </details>

      <div class="form-actions">
        <button class="primary" type="submit">${isNew ? "Create agent" : "Save changes"}</button>
        ${isNew ? `<label class="check"><input type="checkbox" name="start" checked> start it right away</label>` : `<label class="check"><input type="checkbox" name="restart" checked> restart now if running</label>`}
        <button type="button" id="cancelForm">Cancel</button>
      </div>
    </form>`;
  const form = $("#agentForm", target);
  d.custom_tools.forEach((t) => addCustomTool(t, target));
  $("#addTool", target).onclick = () => addCustomTool(undefined, target);
  const sync = () => {
    const m = form.mode.value, daily = form.schedule_type.value === "daily";
    $("#schedBox", target).style.visibility = m === "scheduled" ? "visible" : "hidden";
    $("#intervalBox", target).style.display = daily ? "none" : "";
    $("#timesBox", target).style.display = daily ? "" : "none";
    $("#taskHint", target).textContent = m === "on_demand" ? "(optional — used by the “Run task now” button)" : "(required — what the agent does each run)";
  };
  form.mode.onchange = sync; form.schedule_type.onchange = sync; sync();
  if (isNew) {
    $("#tpl", target).onchange = (e) => {
      const t = S.meta.templates.find((x) => x.key === e.target.value);
      renderForm(null, target, { ...DEFAULTS, tools: [], ...t.config }, t.key);
    };
  }
  $("#cancelForm", target).onclick = () => { S.creating = false; S.tab = "overview"; renderSidebar(); renderMain(); };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = {
      name: form.name.value.trim(), description: form.description.value.trim(), system_prompt: form.system_prompt.value,
      mode: form.mode.value, task: form.task.value, model: form.model.value.trim() || "remai",
      temperature: +form.temperature.value, max_tokens: +form.max_tokens.value,
      schedule_type: form.schedule_type.value, schedule_times: form.schedule_times.value.trim(),
      interval_seconds: Math.max(10, Math.round(+form.interval_n.value * +form.interval_unit.value)),
      max_steps: +form.max_steps.value, auto_restart: form.auto_restart.checked, memory: form.memory.checked,
      tools: [...form.querySelectorAll("input[name=tool]:checked")].map((x) => x.value),
      custom_tools: readCustomTools(target),
    };
    if (body.mode !== "scheduled" || body.schedule_type !== "daily") body.schedule_times = body.schedule_times || "";
    const risky = body.tools.filter((k) => S.meta.tools.find((t) => t.key === k)?.warning);
    if (risky.length && !(a && risky.every((k) => a.tools.includes(k))) &&
        !confirm(`This agent can use: ${risky.map(toolLabel).join(", ")}.\n\n${risky.map((k) => S.meta.tools.find((t) => t.key === k).warning).join("\n")}\n\nContinue?`)) return;
    try {
      if (isNew) {
        body.start = form.start.checked;
        const created = await api("/api/agents", { method: "POST", body });
        toast(`Created ${created.name}${body.start ? " and started it" : ""}`);
        await refresh();
        select(created.id, created.mode === "on_demand" ? "chat" : "activity");
      } else {
        body.restart = form.restart.checked;
        const upd = await api(`/api/agents/${a.id}`, { method: "PUT", body });
        toast(`Saved v${upd.version}${body.restart && a.desired_state === "running" ? " — restarting" : ""}`);
        await refresh();
        S.tab = "overview"; renderMain();
      }
    } catch (err) { toast(err.message, true); }
  };
}

function addCustomTool(t = { name: "", description: "", url: "", method: "POST", headers: "", params: [] }, root = document) {
  const box = document.createElement("div");
  box.className = "ctool";
  box.innerHTML = `
    <div class="row">
      <input data-f="name" placeholder="tool_name (e.g. create_ticket)" value="${esc(t.name)}">
      <input data-f="url" placeholder="https://your-api.example.com/endpoint" value="${esc(t.url)}">
      <select data-f="method">${["POST", "GET", "PUT"].map((m) => `<option ${t.method === m ? "selected" : ""}>${m}</option>`).join("")}</select>
    </div>
    <input data-f="description" style="margin-top:6px" placeholder="When should the agent use this tool? (e.g. Create a support ticket for a customer issue)" value="${esc(t.description)}">
    <textarea data-f="headers" style="margin-top:6px;min-height:38px" placeholder="Optional headers, one per line, e.g. Authorization: Bearer …">${esc(t.headers)}</textarea>
    <div class="hint" style="margin-top:6px">Parameters the agent fills in:</div>
    <div data-params></div>
    <div style="margin-top:6px;display:flex;gap:6px"><button type="button" data-addp>+ Parameter</button><button type="button" class="danger" data-rm>Remove tool</button></div>`;
  const addParam = (p = { name: "", type: "string", description: "", required: true }) => {
    const r = document.createElement("div");
    r.className = "param-row";
    r.innerHTML = `<input data-p="name" placeholder="name" value="${esc(p.name)}">
      <select data-p="type">${["string", "number", "integer", "boolean"].map((x) => `<option ${p.type === x ? "selected" : ""}>${x}</option>`).join("")}</select>
      <input data-p="description" placeholder="what it means" value="${esc(p.description)}">
      <label><input type="checkbox" data-p="required" ${p.required ? "checked" : ""}> required</label>
      <button type="button" title="remove">×</button>`;
    r.querySelector("button").onclick = () => r.remove();
    box.querySelector("[data-params]").append(r);
  };
  (t.params || []).forEach(addParam);
  box.querySelector("[data-addp]").onclick = () => addParam();
  box.querySelector("[data-rm]").onclick = () => box.remove();
  $("#ctools", root).append(box);
}

function readCustomTools(root) {
  return [...root.querySelectorAll(".ctool")].map((b) => {
    const g = (f) => b.querySelector(`[data-f=${f}]`).value.trim();
    return {
      name: g("name"), url: g("url"), method: g("method"), description: g("description"), headers: b.querySelector("[data-f=headers]").value,
      params: [...b.querySelectorAll(".param-row")].map((r) => ({
        name: r.querySelector("[data-p=name]").value.trim(), type: r.querySelector("[data-p=type]").value,
        description: r.querySelector("[data-p=description]").value, required: r.querySelector("[data-p=required]").checked,
      })).filter((p) => p.name),
    };
  }).filter((t) => t.name || t.url);
}

// ------------------------------------------------------------------ actions & polling
async function act(kind, id = S.sel) {
  const a = S.agents.find((x) => x.id === id);
  if (!a) return;
  try {
    if (kind === "delete") {
      if (!confirm(`Delete "${a.name}"? This stops it and removes its history, memory and files.`)) return;
      await api(`/api/agents/${a.id}`, { method: "DELETE" });
      toast(`Deleted ${a.name}`);
      S.sel = null;
    } else if (kind === "run") {
      await api(`/api/agents/${a.id}/run`, { method: "POST" });
      toast("Task queued");
      if (S.sel === id) S.tab = "activity";
    } else if (kind === "duplicate") {
      const c = await api(`/api/agents/${a.id}/duplicate`, { method: "POST" });
      toast(`Created ${c.name} (stopped)`);
      await refresh(); select(c.id, "configure"); return;
    } else if (kind === "export") {
      const data = await api(`/api/agents/${a.id}/export`);
      download(`${a.name.replace(/[^\w-]+/g, "_")}.agent.json`, data);
      toast("Exported. Webhook header values were replaced with <set me>.");
      return;
    } else {
      await api(`/api/agents/${a.id}/${kind}`, { method: "POST" });
      toast({ start: "Starting…", stop: "Stopping…", restart: "Restarting…" }[kind]);
    }
    await refresh(); renderMain();
  } catch (e) { toast(e.message, true); }
}

async function dashAction(kind) {
  try {
    if (kind === "new") { S.creating = true; S.sel = null; renderSidebar(); renderMain(); return; }
    if (kind === "import") { $("#importFile").click(); return; }
    if (kind === "stop-all" && !confirm("Stop every running agent?")) return;
    const r = await api(`/api/agents/${kind}`, { method: "POST" });
    toast(kind === "start-all" ? `Starting ${r.started} agent(s)` : `Stopping ${r.stopped} agent(s)`);
    await refresh(); updateDashboard();
  } catch (e) { toast(e.message, true); }
}

async function refresh() {
  [S.agents, S.summary] = await Promise.all([api("/api/agents"), api("/api/summary")]);
  renderSidebar();
}

async function tick() {
  try {
    const sig = () => JSON.stringify(current() && [current().status, current().desired_state, current().version]);
    const before = sig();
    await refresh();
    if (S.sel && !current()) { S.sel = null; renderMain(); return; }
    if (S.creating) return;
    if (!current()) { updateDashboard(); pollDashFeed(); return; }
    if (before !== sig()) {
      // status changed: refresh the header (badge, buttons); keep forms and chats the user may be typing in
      const h = $("#agentHead");
      if (h) h.outerHTML = headHtml(current());
      if (S.tab === "overview") updateOverview();
    } else if (S.tab === "overview") updateOverview();
    if (S.tab === "activity") pollEvents();
    if (S.tab === "chat") pollChat();
    if (S.tab === "runs" && current().status === "working") loadRuns(current());
  } catch (e) { /* server briefly unreachable */ }
}

async function init() {
  S.meta = await api("/api/meta");
  const c = S.meta.credentials;
  $("#cred").textContent = c.detail;
  $("#cred").className = "cred" + (c.ok ? "" : " bad");
  $("#newBtn").onclick = () => dashAction("new");
  $("#search").oninput = renderSidebar;
  $("#agentList").onclick = (e) => {
    if (e.target.closest("li[data-home]")) return select(null);
    const li = e.target.closest("li[data-id]"); if (li) select(li.dataset.id);
  };
  $("#main").addEventListener("click", (e) => {
    const t = e.target.closest("[data-tab]");
    if (t) { S.tab = t.dataset.tab; renderMain(); return; }
    const b = e.target.closest("[data-act]");
    if (b) return act(b.dataset.act);
    const q = e.target.closest("[data-quick]");
    if (q) {
      e.stopPropagation();
      if (q.dataset.quick === "chat") return select(q.dataset.id, "chat");
      return act(q.dataset.quick, q.dataset.id);
    }
    const d = e.target.closest("[data-dash]");
    if (d) return dashAction(d.dataset.dash);
    const run = e.target.closest("tr[data-run]");
    if (run) { const id = +run.dataset.run; S.openRun = S.openRun === id ? null : id; return loadRuns(current()); }
    const o = e.target.closest("[data-open]");
    if (o) { e.preventDefault(); return select(o.dataset.open); }
  });
  await refresh();
  const hash = location.hash.slice(1);
  if (hash && S.agents.some((a) => a.id === hash)) select(hash);
  else renderMain();
  setInterval(tick, 2000);
}
init();
