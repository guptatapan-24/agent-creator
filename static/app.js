// Agent Control Center front end (plain JS, no build step).
const S = { meta: null, agents: [], sel: null, tab: "overview", lastEv: 0, events: [], showThinking: true, creating: false };
const $ = (q, el = document) => el.querySelector(q);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (ts) => (ts ? new Date(ts * 1000).toLocaleTimeString([], { hour12: false }) : "—");
const fmtDate = (ts) => (ts ? new Date(ts * 1000).toLocaleString() : "—");
const ago = (ts) => {
  if (!ts) return "never";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
};
const fmtInterval = (s) => (s % 86400 === 0 ? `${s / 86400} day(s)` : s % 3600 === 0 ? `${s / 3600} hour(s)` : s % 60 === 0 ? `${s / 60} min` : `${s}s`);
const MODE_LABEL = { on_demand: "Chat / on demand", scheduled: "Scheduled (repeats)", once: "One-off task" };

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts, body: opts.body ? JSON.stringify(opts.body) : undefined });
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : (j.detail || []).map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ");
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
  toast.h = setTimeout(() => t.classList.add("hidden"), 3500);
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
  $("#agentList").innerHTML = S.agents
    .filter((a) => a.name.toLowerCase().includes(f))
    .map((a) => `<li data-id="${a.id}" class="${a.id === S.sel ? "active" : ""}">
        <span class="dot ${esc(a.status)}"></span>
        <div><div>${esc(a.name)}</div><div class="meta">${esc(a.status)} · ${MODE_LABEL[a.mode] || a.mode}</div></div></li>`)
    .join("") || `<li class="meta">No agents yet</li>`;
}

// ------------------------------------------------------------------ agent view
function select(id, tab = "overview") {
  S.sel = id; S.tab = tab; S.lastEv = 0; S.events = []; S.creating = false;
  renderSidebar(); renderMain();
}

function renderMain() {
  const main = $("#main");
  if (S.creating) return renderForm(null);
  const a = current();
  if (!a) { main.innerHTML = ""; main.append($("#emptyTpl").content.cloneNode(true)); return; }
  const on = a.desired_state === "running";
  main.innerHTML = `
    <div class="head">
      <div>
        <h1>${esc(a.name)} <span class="badge ${esc(a.status)}">${esc(a.status)}</span></h1>
        <div class="desc">${esc(a.description || "No description")} · <span class="hint">${a.id} · v${a.version}</span></div>
      </div>
      <div class="actions">
        ${on ? `<button data-act="stop">■ Stop</button>` : `<button class="primary" data-act="start">▶ Start</button>`}
        <button data-act="restart">↻ Restart</button>
        ${a.task ? `<button data-act="run">⚡ Run task now</button>` : ""}
        <button class="danger" data-act="delete">Delete</button>
      </div>
    </div>
    <div class="tabs">
      ${["overview", "activity", "chat", "configure", "files", "log"].map((t) =>
        `<button data-tab="${t}" class="${S.tab === t ? "active" : ""}">${{ overview: "Overview", activity: "Live activity", chat: "Chat", configure: "Configure", files: "Files", log: "Process log" }[t]}</button>`).join("")}
    </div>
    <div id="tabBody"></div>`;
  renderTab();
}

function renderTab() {
  const a = current();
  const body = $("#tabBody");
  if (!a || !body) return;
  if (S.tab === "overview") {
    body.innerHTML = `<div id="ovCards"></div>
      <div class="panel"><h3>What it does</h3>
        <div class="hint">System prompt</div><div style="white-space:pre-wrap">${esc(a.system_prompt || "(default)")}</div>
        ${a.task ? `<div class="hint" style="margin-top:10px">Task</div><div style="white-space:pre-wrap">${esc(a.task)}</div>` : ""}
        <div class="hint" style="margin-top:10px">Tools</div>
        <div>${[...a.tools.map((k) => S.meta.tools.find((t) => t.key === k)?.label || k), ...a.custom_tools.map((t) => t.name + " (webhook)")].map((x) => `<span class="badge">${esc(x)}</span>`).join(" ") || "none"}</div>
      </div>
      <div class="panel"><h3>Recent activity</h3><div class="feed" id="miniFeed">Loading…</div></div>`;
    updateOverview();
  } else if (S.tab === "activity") {
    body.innerHTML = `<div class="feed-tools">
        <label class="check"><input type="checkbox" id="thk" ${S.showThinking ? "checked" : ""}> show thinking</label>
        <span class="hint">Updates live. Newest at the bottom.</span></div>
      <div class="feed panel" id="feed"></div>`;
    $("#thk").onchange = (e) => { S.showThinking = e.target.checked; drawFeed(); };
    S.lastEv = 0; S.events = [];
    pollEvents();
  } else if (S.tab === "chat") {
    if (a.mode === "once") { body.innerHTML = `<p class="hint">One-off agents don't chat. Switch the mode under Configure to talk to it.</p>`; return; }
    body.innerHTML = `<div class="chat" id="chat"></div>
      <div class="composer"><textarea id="chatIn" placeholder="Message ${esc(a.name)}… (Ctrl+Enter to send)"></textarea>
        <div style="display:flex;flex-direction:column;gap:6px"><button class="primary" id="sendBtn">Send</button>
        <button id="clearMem" title="Forget previous conversation">Clear memory</button></div></div>
      <p class="hint">${a.memory ? "Memory is on: the agent remembers earlier chat messages until cleared." : "Memory is off: each message is handled independently."}</p>`;
    const send = async () => {
      const v = $("#chatIn").value.trim();
      if (!v) return;
      $("#chatIn").value = "";
      try { await api(`/api/agents/${a.id}/messages`, { method: "POST", body: { content: v } }); pollChat(); } catch (e) { toast(e.message, true); }
    };
    $("#sendBtn").onclick = send;
    $("#chatIn").onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send(); };
    $("#clearMem").onclick = async () => { await api(`/api/agents/${a.id}/clear-memory`, { method: "POST" }); toast("Memory cleared"); };
    pollChat();
  } else if (S.tab === "configure") {
    renderForm(a, body);
  } else if (S.tab === "files") {
    loadFiles(a);
  } else if (S.tab === "log") {
    body.innerHTML = `<p class="hint">Raw output of the agent's OS process (useful when it crashes).</p><pre class="log" id="log">Loading…</pre>`;
    api(`/api/agents/${a.id}/log`).then((t) => { const l = $("#log"); if (l) { l.textContent = t; l.scrollTop = l.scrollHeight; } });
  }
}

function updateOverview() {
  const a = current(), el = $("#ovCards");
  if (!a || !el) return;
  const cards = [
    ["Status", a.status], ["Process", a.pid ? `pid ${a.pid}` : "not running"],
    ["Mode", MODE_LABEL[a.mode] + (a.mode === "scheduled" ? ` · every ${fmtInterval(a.interval_seconds)}` : "")],
    ["Model", a.model], ["Temperature", a.temperature], ["Max tokens / reply", a.max_tokens], ["Runs", a.runs],
    ["Tokens in / out", `${a.tokens_in.toLocaleString()} / ${a.tokens_out.toLocaleString()}`],
    ["Queued messages", a.pending], ["Auto-restarts", a.restarts],
    ["Last activity", ago(a.last_activity)], ["Heartbeat", ago(a.last_heartbeat)], ["Started", fmtDate(a.started_at)],
  ];
  el.innerHTML = `<div class="cards">${cards.map(([k, v]) => `<div class="card"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("")}</div>
    ${a.last_error ? `<div class="error-box"><b>Last error:</b> ${esc(a.last_error)}</div>` : ""}`;
  api(`/api/agents/${a.id}/events?limit=8`).then((evs) => {
    const m = $("#miniFeed");
    if (m) m.innerHTML = evs.length ? evs.map(evHtml).join("") : `<span class="hint">Nothing yet.</span>`;
  });
}

function evHtml(e) {
  return `<div class="ev ${esc(e.kind)}"><span class="t">${fmtTime(e.ts)}</span><span class="kind">${esc(e.kind.replace(/_/g, " "))}</span><span class="body">${esc(e.summary)}</span></div>`;
}

function drawFeed() {
  const f = $("#feed");
  if (!f) return;
  const nearBottom = f.scrollHeight - f.scrollTop - f.clientHeight < 80;
  const evs = S.events.filter((e) => S.showThinking || e.kind !== "thinking");
  f.innerHTML = evs.map(evHtml).join("") || `<span class="hint">No activity yet. Start the agent, run its task, or chat with it.</span>`;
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
  const msgs = (await api(`/api/agents/${a.id}/messages`)).filter((m) => m.kind === "chat");
  const html = msgs.map((m) => `<div class="msg user">${esc(m.content)}</div>` +
    (m.status === "done" ? `<div class="msg agent">${esc(m.response || "(no text reply)")}</div>`
      : m.status === "error" ? `<div class="msg agent err">${esc(m.response)}</div>`
      : `<div class="msg agent pending">${m.status === "processing" ? "working… (see Live activity)" : a.desired_state === "running" ? "queued…" : "queued — agent is starting…"}</div>`)).join("");
  if (el.dataset.h !== html) { el.innerHTML = html || `<span class="hint">Say hello to start.</span>`; el.dataset.h = html; $("#main").scrollTop = 1e9; }
}

async function loadFiles(a) {
  const body = $("#tabBody");
  const files = await api(`/api/agents/${a.id}/files`);
  body.innerHTML = `<p class="hint">Files in this agent's private workspace (needs the "Workspace files" tool).</p>
    ${files.length ? `<table class="files">${files.map((f) => `<tr><td><a href="#" data-file="${esc(f.path)}">${esc(f.path)}</a></td><td class="hint">${f.size} bytes</td><td class="hint">${fmtDate(f.modified)}</td></tr>`).join("")}</table>` : `<p>No files yet.</p>`}
    <pre class="log hidden" id="fileView"></pre>`;
  body.querySelectorAll("[data-file]").forEach((l) => (l.onclick = async (e) => {
    e.preventDefault();
    const v = $("#fileView");
    v.textContent = await api(`/api/agents/${a.id}/files/${encodeURIComponent(l.dataset.file).replace(/%2F/g, "/")}`);
    v.classList.remove("hidden");
  }));
}

// ------------------------------------------------------------------ create / edit form
function renderForm(a, container, preset) {
  const isNew = !a;
  const target = container || $("#main");
  const d = a || preset || { name: "", description: "", model: S.meta.models[0].id, temperature: 0.7, max_tokens: 4096, system_prompt: "", mode: "on_demand", task: "", interval_seconds: 3600, max_steps: 15, tools: ["current_time"], custom_tools: [], auto_restart: true, memory: true };
  const unit = d.interval_seconds % 86400 === 0 ? 86400 : d.interval_seconds % 3600 === 0 ? 3600 : d.interval_seconds % 60 === 0 ? 60 : 1;
  target.innerHTML = `
    ${isNew ? `<h1 style="margin-top:0">Create a new agent</h1>
      <label>Start from a template</label>
      <select id="tpl">${S.meta.templates.map((t) => `<option value="${t.key}">${esc(t.label)}</option>`).join("")}</select>` : `<p class="hint">Saving creates a new configuration version. A running agent is restarted so the change takes effect.</p>`}
    <form id="agentForm">
      <div class="grid2">
        <div><label>Name</label><input name="name" required maxlength="80" value="${esc(d.name)}"></div>
        <div><label>Short description <span class="hint">(optional)</span></label><input name="description" value="${esc(d.description)}"></div>
      </div>
      <label>Instructions / personality <span class="hint">— who the agent is and how it should behave (system prompt)</span></label>
      <textarea name="system_prompt" rows="4" placeholder="e.g. You are a friendly support agent for our product. Always answer in under 100 words.">${esc(d.system_prompt)}</textarea>

      <div class="grid2">
        <div><label>How it runs</label>
          <select name="mode">
            <option value="on_demand" ${d.mode === "on_demand" ? "selected" : ""}>Chat / on demand — waits for messages</option>
            <option value="scheduled" ${d.mode === "scheduled" ? "selected" : ""}>Scheduled — repeats a task on an interval</option>
            <option value="once" ${d.mode === "once" ? "selected" : ""}>One-off — runs a task once, then stops</option>
          </select></div>
        <div id="intervalBox"><label>Repeat every</label>
          <div style="display:flex;gap:6px"><input name="interval_n" type="number" min="1" value="${d.interval_seconds / unit}">
          <select name="interval_unit">${[[60, "minutes"], [3600, "hours"], [86400, "days"], [1, "seconds"]].map(([v, l]) => `<option value="${v}" ${unit === v ? "selected" : ""}>${l}</option>`).join("")}</select></div></div>
      </div>
      <label>Task <span class="hint" id="taskHint"></span></label>
      <textarea name="task" rows="3" placeholder="e.g. Check https://status.example.com and write a one-line summary to status-log.md">${esc(d.task)}</textarea>

      <label>Tools the agent may use</label>
      <div class="tool-grid">${S.meta.tools.map((t) => `<label class="tool-opt"><input type="checkbox" name="tool" value="${t.key}" ${d.tools.includes(t.key) ? "checked" : ""}><span>${esc(t.label)}<small>${esc(t.desc)}</small></span></label>`).join("")}</div>

      <label>Custom tools (webhooks) <span class="hint">— connect the agent to your own systems: it calls your URL with the parameters you define</span></label>
      <div id="ctools"></div>
      <button type="button" id="addTool" style="margin-top:8px">+ Add custom tool</button>

      <details style="margin-top:16px"><summary><b>Advanced</b></summary>
        <div class="grid2">
          <div><label>Model <span class="hint">— remai unless your organisation has a premium model</span></label><input name="model" list="modelList" value="${esc(d.model)}"><datalist id="modelList">${S.meta.models.map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("")}</datalist></div>
          <div><label>Temperature <span class="hint">— 0 = focused and repeatable, 1+ = more creative</span></label><input name="temperature" type="number" min="0" max="2" step="0.1" value="${d.temperature}"></div>
          <div><label>Max tokens per reply <span class="hint">— longer replies cost more REM Credits</span></label><input name="max_tokens" type="number" min="16" max="64000" value="${d.max_tokens}"></div>
          <div><label>Max steps per run <span class="hint">— limit on model calls per task</span></label><input name="max_steps" type="number" min="1" max="100" value="${d.max_steps}"></div>
          <div><label>&nbsp;</label>
            <label class="check"><input type="checkbox" name="auto_restart" ${d.auto_restart ? "checked" : ""}> Restart automatically if it crashes</label>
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
  d.custom_tools.forEach((t) => addCustomTool(t));
  $("#addTool", target).onclick = () => addCustomTool();
  const syncMode = () => {
    const m = form.mode.value;
    $("#intervalBox", target).style.visibility = m === "scheduled" ? "visible" : "hidden";
    $("#taskHint", target).textContent = m === "on_demand" ? "(optional — used by the “Run task now” button)" : "(required — what the agent does each run)";
  };
  form.mode.onchange = syncMode; syncMode();
  if (isNew) {
    $("#tpl", target).onchange = (e) => {
      const key = e.target.value;
      const base = { name: "", description: "", model: S.meta.models[0].id, temperature: 0.7, max_tokens: 4096, system_prompt: "", mode: "on_demand", task: "", interval_seconds: 3600, max_steps: 15, tools: [], custom_tools: [], auto_restart: true, memory: true };
      renderForm(null, target, { ...base, ...S.meta.templates.find((x) => x.key === key).config });
      $("#tpl", target).value = key;
    };
  }
  $("#cancelForm", target).onclick = () => { S.creating = false; S.tab = "overview"; renderMain(); };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = {
      name: form.name.value.trim(), description: form.description.value.trim(), system_prompt: form.system_prompt.value,
      mode: form.mode.value, task: form.task.value, model: form.model.value.trim(), temperature: +form.temperature.value, max_tokens: +form.max_tokens.value,
      interval_seconds: Math.max(10, Math.round(+form.interval_n.value * +form.interval_unit.value)),
      max_steps: +form.max_steps.value, auto_restart: form.auto_restart.checked, memory: form.memory.checked,
      tools: [...form.querySelectorAll("input[name=tool]:checked")].map((x) => x.value),
      custom_tools: readCustomTools(target),
    };
    try {
      if (isNew) {
        body.start = form.start ? form.start.checked : true;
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

function addCustomTool(t = { name: "", description: "", url: "", method: "POST", headers: "", params: [] }) {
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
  $("#ctools").append(box);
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
async function act(kind) {
  const a = current();
  if (!a) return;
  try {
    if (kind === "delete") {
      if (!confirm(`Delete "${a.name}"? This stops it and removes its history and files.`)) return;
      await api(`/api/agents/${a.id}`, { method: "DELETE" });
      toast(`Deleted ${a.name}`);
      S.sel = null;
    } else if (kind === "run") {
      await api(`/api/agents/${a.id}/run`, { method: "POST" });
      toast("Task queued"); S.tab = "activity";
    } else {
      await api(`/api/agents/${a.id}/${kind}`, { method: "POST" });
      toast({ start: "Starting…", stop: "Stopped", restart: "Restarting…" }[kind]);
    }
    await refresh(); renderMain();
  } catch (e) { toast(e.message, true); }
}

async function refresh() {
  S.agents = await api("/api/agents");
  renderSidebar();
}

async function tick() {
  try {
    const before = JSON.stringify(current() && [current().status, current().desired_state, current().version]);
    await refresh();
    if (S.sel && !current()) { S.sel = null; renderMain(); return; }
    const after = JSON.stringify(current() && [current().status, current().desired_state, current().version]);
    if (current() && !S.creating) {
      if (before !== after && S.tab !== "configure" && S.tab !== "chat") {
        renderMain(); // status changed: redraw header badge and buttons
      } else if (S.tab === "overview") updateOverview();
      if (S.tab === "activity") pollEvents();
      if (S.tab === "chat") pollChat();
    }
  } catch (e) { /* server briefly unreachable */ }
}

async function init() {
  S.meta = await api("/api/meta");
  const c = S.meta.credentials;
  $("#cred").textContent = c.detail;
  $("#cred").className = "cred" + (c.ok ? "" : " bad");
  $("#newBtn").onclick = () => { S.creating = true; S.sel = null; renderSidebar(); renderMain(); };
  $("#search").oninput = renderSidebar;
  $("#agentList").onclick = (e) => { const li = e.target.closest("li[data-id]"); if (li) select(li.dataset.id); };
  $("#main").addEventListener("click", (e) => {
    const t = e.target.closest("[data-tab]");
    if (t) { S.tab = t.dataset.tab; renderMain(); return; }
    const b = e.target.closest("[data-act]");
    if (b) act(b.dataset.act);
  });
  await refresh();
  const hash = location.hash.slice(1);
  if (hash && S.agents.some((a) => a.id === hash)) select(hash);
  else renderMain();
  setInterval(tick, 2000);
}
init();
