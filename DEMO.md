# Demo guide: Agent Control Center

Complete steps from a fresh Windows PC to a full demonstration.

- **Part A, one-time setup:** install, download, configure and start. About 15 minutes, done before the demo.
- **Part B, the demonstration:** what to click, what to type, what the audience sees and what to say. About 25 minutes.
- **Part C, after the demo.**

For a 5-minute version of Part B, do steps 1, 2, 3, 5, 6 and 12.

---

# Part A: One-time setup

## A1. Install Python and Git

Open **PowerShell** (Start menu → type `PowerShell` → Enter) and check what's installed:

```powershell
py --version
```
```powershell
git --version
```

You need **Python 3.10 or newer**. If either command says "not recognized", or the Microsoft Store
opens, install what's missing:

```powershell
winget install -e --id Python.Python.3.12
```
```powershell
winget install -e --id Git.Git
```

Then **close PowerShell and open a new window** so it finds them.

## A2. Download the project

Pick a folder, for example drive `F:`, and download the `windows-support` branch, which has all
the features:

```powershell
cd F:\
```
```powershell
git clone -b windows-support https://github.com/guptatapan-24/agent-creator.git
```
```powershell
cd F:\agent-creator
```

If you already have the project, update it instead: `cd F:\agent-creator`, then `git pull`.

## A3. Get your REM AI key

Sign in to the REM AI console, open **AI Keys**, and create a key. It starts with `remai_sk_`.
Make sure the account has credits.

## A4. Create the settings file

```powershell
copy .env.example .env
```
```powershell
notepad .env
```

Fill in these lines and save:

```
REMAI_API_KEY=remai_sk_your_key_here
ACC_DATA_DIR=F:\agent-demo-data
```

`ACC_DATA_DIR` keeps the demo's agents in a separate folder, so you start with an empty system and
your real agents are not touched.

**Optional, for the email step (B10):** fill in the email lines too. For Gmail, first create an
app password at https://myaccount.google.com/apppasswords (this needs 2-Step Verification), then:

```
ACC_SMTP_HOST=smtp.gmail.com
ACC_SMTP_PORT=587
ACC_SMTP_USER=yourname@gmail.com
ACC_SMTP_PASSWORD=yourapppassword
ACC_SMTP_FROM=yourname@gmail.com
ACC_EMAIL_ALLOWED_TO=yourname@gmail.com
```

**Optional, for more reliable web search:** add a free key from https://brave.com/search/api as
`BRAVE_API_KEY=`.

## A5. Start the control center

```powershell
.\start.ps1
```

The first start takes a minute or two while it creates `.venv` and installs the dependencies.
When it's ready, the window shows `Agent Control Center: http://127.0.0.1:8000`.

- If you see **"WARNING: REMAI_API_KEY is not set"**, the key isn't in `.env`. Fix it, press Ctrl+C,
  and start again.
- If PowerShell says running scripts is disabled, run `.\start.bat` instead, or run
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

Keep this window open: closing it stops the control center and all agents.

## A6. Open the GUI and check it

Open **http://localhost:8000** in Chrome or Edge. The top bar should show that the REM AI key is
connected. Zoom the browser to 110-125% so the room can read it.

## A7. Rehearse, then reset

1. Run through Part B once on your own.
2. Press **Ctrl+C** in the PowerShell window, then delete the demo data so you start clean:
   ```powershell
   Remove-Item -Recurse -Force F:\agent-demo-data
   ```
3. Start again with `.\start.ps1` and refresh the browser. The Dashboard is empty and ready.

> **Backup plan if the internet or REM AI fails during the demo:** press Ctrl+C, set
> `ACC_MOCK=1` in `.env`, and start again. Agents then use a built-in fake model that answers
> with the calculator and the clock, so you can still show creating, chatting, stopping,
> restarting and deleting.

---

# Part B: The demonstration

## 1. The problem and the idea (1 minute)

**Say:** "Normally, building an AI agent means writing code: prompts, tool integrations, a
process to keep it running, logs, restarts. This tool lets anyone create, run, change,
monitor and delete AI agents from one screen, with no coding. Every agent is a real
background process on this machine, using the REM AI model."

**Show:** the empty **Dashboard**: the summary cards (agents, running, working) and
"No agents yet".

---

## 2. Create the first agent from a template (2 minutes)

1. Click **+ New agent**.
2. In **Start from a template**, pick **Personal assistant**.

**Point out** that the form filled itself in:

- **Name** and **Short description**
- **Instructions / personality**: plain English, which is how you tell the agent how to behave
- **How it runs**: Chat / on demand, Scheduled, or One-off
- **Tools the agent may use**: tick boxes for web search, weather, calculator, memory and so on

3. Leave **start it right away** ticked and click **Create agent**.

**Audience sees:** the agent page opens and the status badge changes from `starting` to
`idle`. It is now a live process waiting for work.

**Say:** "That's an agent created and launched without code. Templates are just starting
points. Every field can be changed."

---

## 3. Talk to it and watch it work (3 minutes)

1. Open the **Chat** tab and send:

   ```
   Hi! My name is Riya and I work in HR. Please remember that I prefer short answers.
   ```

2. Then send:

   ```
   What's the weather in Pune right now, and what is 18% GST on 45,250 rupees?
   ```

3. While it answers, switch to the **Live activity** tab.

**Audience sees:** each step as it happens: the model thinking, a **tool call** to
`weather`, another to `calculator`, the tool results, then the final answer. Back in
**Chat**, the reply combines both.

**Say:** "This is full transparency. You can see every action the agent takes and every
result it gets, not just the final answer."

4. Open the **Runs** tab. Each message is one run, with its status, duration, steps,
   tool calls and tokens used. Click a run to expand its individual steps.

---

## 4. Memory that survives restarts (2 minutes)

1. Open the **Files & memory** tab. Under **Long-term memory** you can see the facts the agent
   saved, for example the name Riya and the preference for short answers.
2. Click **↻ Restart** in the header. The badge goes `restarting` → `idle`. The old
   process is ended and a new one is started.
3. In **Chat**, ask:

   ```
   What's my name and how do I like my answers?
   ```

**Audience sees:** it answers correctly even though it is a brand-new process.

---

## 5. Change its behaviour without code (2 minutes)

1. Open the **Configure** tab.
2. At the end of **Instructions / personality**, add:

   ```
   Always reply in Hindi, and end every answer with a one-line tip for HR professionals.
   ```

3. Keep **restart now if running** ticked and click **Save changes**.

**Audience sees:** the version in the header goes from `v1` to `v2`, and the agent
restarts by itself.

4. In **Chat**, ask `What day is it today?`

**Audience sees:** the answer is now in Hindi, with an HR tip at the end.

**Say:** "Changing an agent is just editing a form. The system saves a new version and
restarts the agent so the change takes effect immediately."

> Optionally, remove the Hindi line again afterwards so the rest of the demo is in English.

---

## 6. Stop it, even in the middle of work (1 minute)

1. In **Chat**, ask something long:

   ```
   Write a detailed 1000-word onboarding guide for new employees.
   ```

2. While the status says `working`, click **■ Stop**.

**Audience sees:** the badge goes `stopping` → `stopped` within a few seconds, and the
chat says the agent was stopped before it finished. The agent does not come back on its own.

3. Click **▶ Start**. It is back to `idle`, ready for work.

**Say:** "Stop really stops it. The process is ended, including anything it started, and
the supervisor won't relaunch it until you say so."

---

## 7. A scheduled agent that works on its own (3 minutes)

1. Click **+ New agent** → template **Price / page change tracker (hourly)**.
2. Under **Schedule**, change it to **every 1 minutes** for the demo.
3. Point out the **Task** box: this is what it does on every run, written in plain English.
4. Click **Create agent**.

**Audience sees:** the agent runs, then shows `sleeping` and **next run in 1 min**.
Click **⚡ Run task now** to trigger a run immediately instead of waiting.

5. Open the **Files & memory** tab:
   - a **changes.md** file the agent wrote; click it to read it
   - a memory entry **last_summary**, used to compare the page on the next run

6. Open **Runs** to show one run per schedule tick.

**Mention:** schedules can also be **daily at** set times, for example `09:00, 18:30`. The
**Morning briefing (daily 08:00)** template uses that.

7. Click **■ Stop** on this agent when you're done so it stops running every minute.

---

## 8. A one-off job, with a safety warning (2 minutes)

1. **+ New agent** → template **Data analyst (one-off)**.
2. **Point out** that **Run Python code** is marked as risky. When you create the agent,
   the GUI asks you to confirm that the agent may run code on this PC.
3. Click **Create agent** and confirm.

**Audience sees** in **Live activity**: the agent downloads a CSV of restaurant tips, runs
Python code to analyse it, and writes a report. When finished, the status becomes `stopped`
by itself, because a one-off agent stops when its job is done.

4. **Files & memory** → open **report.md** to show the finished report.

---

## 9. Agents working as a team (2 minutes)

1. **+ New agent** → template **Team lead (delegates to other agents)** → **Create agent**.
2. In its **Chat**, send:

   ```
   Ask the Personal Assistant for today's weather in Mumbai and in Delhi, then tell me which city is warmer and by how many degrees.
   ```

**Audience sees** in **Live activity**: the Team Lead calls `list_agents`, then
`ask_agent` to send the question to the Personal Assistant, then combines the answer.
Open the Personal Assistant: its own activity shows the request arriving from the Team Lead.

**Say:** "Agents can delegate to each other. If the target agent is stopped, it is started
automatically."

---

## 10. Agents that email you (2 minutes)

Needs the email lines in `.env` (step A4). Skip this step if you didn't set them up.

1. Open the **Personal Assistant** → **Configure**.
2. Under **Tools the agent may use**, tick **Send email**. Confirm the safety prompt, which
   warns that emails are sent from your account, and click **Save changes**.
3. In **Chat**, send this. "Me" means your own address from `.env` (`ACC_EMAIL_DEFAULT_TO`, or
   else `ACC_SMTP_FROM`), so the agent doesn't need to ask for it:

   ```
   Get today's weather in Pune and email me a short summary with the subject "Weather update from my agent".
   ```

**Audience sees** in **Live activity**: a `weather` tool call, then `send_email`, then
**"Email sent to …"**. Open your inbox on your phone or in another tab: the email is there,
ending with *"sent by agent 'Personal Assistant'"*.

4. Show the safety limit: ask it to email `someone@example.com`.

**Audience sees:** the tool refuses with **"Not allowed to email someone@example.com"**,
because only the addresses in `ACC_EMAIL_ALLOWED_TO` are allowed.

**Say:** "Combine this with a schedule, for example the Morning briefing template, and you get
a report in your inbox every morning with nobody touching anything."

---

## 11. Managing many agents (2 minutes)

1. Click **Dashboard** at the top of the sidebar. Show:
   - a card per agent, with its status and quick **▶ Start / ■ Stop / 💬 Chat / ⚡ Run** buttons
   - **Recent activity (all agents)**: one feed across the whole system
2. Click **■ Stop all**. Every card shows `stopped`. Click **▶ Start all**.
3. Open any agent and show the header buttons:
   - **⧉ Duplicate**: makes a copy with the same settings, useful to create variations
   - **⇩ Export**: downloads the agent as a `.agent.json` file. Secret header values in
     custom tools are blanked
   - On the Dashboard, **⇪ Import agent**: load that file back in, for example on another PC
4. Open the duplicate and click **Delete**, then confirm. Its process is stopped and its
   history is removed.

**Optional:** in **Configure**, show **Custom tools (webhooks)**. Any company API can be
added as a tool by entering its URL, again without code.

---

## 12. Reliability: survives a server restart (1 minute)

1. Make sure at least one agent is running (for example the Personal Assistant).
2. In the PowerShell window running the server, press **Ctrl+C**.
   **Say:** "If the control center itself shuts down, all its agents shut down cleanly with
   it. No stray processes are left behind."
3. Run `.\start.ps1` again and refresh the browser.

**Audience sees:** the agents that were running come back to `idle` by themselves, with
their chat history and memory intact. Stopped agents stay stopped.

**Mention:** agents also have **Restart automatically if it crashes** in Configure. A
crashed agent is restarted with a short back-off. The **Process log** tab shows its raw
output for troubleshooting.

---

## 13. Wrap-up and talking points (1 minute)

- **No code:** create, configure, run, change, monitor, stop and delete, all from one GUI.
- **Real agents:** each agent is its own background process, supervised and restarted on crashes.
- **Transparent:** every thought, tool call and result is logged and searchable by run.
- **12 built-in tools:** web, Wikipedia, weather, APIs, files, memory, calculator, Python,
  email and other agents. You can add custom ones with webhooks.
- **Safe defaults:** risky tools need confirmation, each agent has its own file sandbox,
  web tools can't reach internal network addresses, and Python code can't see your API keys.
- **Runs on a normal Windows PC** with one command, `.\start.ps1`.

**Next steps you can mention:** user login and roles, approval before risky actions, a
knowledge base from uploaded documents, notifications to Slack, Telegram or email,
and usage charts.

---

# Part C: After the demo

1. Press **Ctrl+C** in the PowerShell window. All agents stop with the control center.
2. To go back to your normal agents, open `.env` and empty the `ACC_DATA_DIR=` line (and
   `ACC_MOCK=` if you used the backup plan). Next time `.\start.ps1` uses the usual `data` folder.
3. To remove the demo's agents completely, delete the demo folder:
   ```powershell
   Remove-Item -Recurse -Force F:\agent-demo-data
   ```

---

## If something goes wrong during the demo

| What you see | What to do |
|---|---|
| Chat says the API key is invalid (401) | The key in `REMAI_API_KEY` is wrong. Fix it in `.env` and restart the server. |
| "Insufficient credits" (402) | Top up REM AI credits, or switch to mock mode (see the backup plan in step A7). |
| Web search says it was blocked | DuckDuckGo sometimes blocks automated searches. Use the Wikipedia or weather examples instead, or set a free `BRAVE_API_KEY`. |
| An agent shows `error` | Open its **Live activity** or **Process log** tab. The error text and a hint are shown there. Click **↻ Restart**. |
| The page looks stuck | Refresh the browser. Nothing is lost; all state is on the server. |
| "Email is not configured" | The `ACC_SMTP_*` lines in `.env` are empty, or the server wasn't restarted after editing them. |
| "Username and Password not accepted" | For Gmail, use the 16-letter app password, without spaces, not your normal password. |
| An email doesn't arrive | Check the Spam folder. **Live activity** shows whether `send_email` said "Email sent". |
| Port 8000 is busy | Set `ACC_PORT=8080` in `.env`, restart, and open http://localhost:8080. |
