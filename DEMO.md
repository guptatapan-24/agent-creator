# Demo script: Agent Control Center

A step-by-step demonstration from an empty system to a small team of working agents.
It takes about **20 minutes**. Each step says what to click, what to type, what the
audience should see, and what to say.

The short version, if you only have 5 minutes: steps 1, 2, 3, 5, 6 and 11.

---

## 0. Before the audience arrives (5 minutes, do this once)

1. Open PowerShell in the project folder and edit the settings file:

   ```powershell
   notepad .env
   ```

   (If `.env` doesn't exist yet, run `copy .env.example .env` first.)

2. In `.env`, set your key, and use a **separate, empty data folder** for the demo so the
   audience sees a clean start and your real agents are not touched:

   ```
   REMAI_API_KEY=remai_sk_your_key_here
   ACC_DATA_DIR=F:\agent-demo-data
   ```

   Save, then start:

   ```powershell
   .\start.ps1
   ```

   After the demo, empty the `ACC_DATA_DIR=` line again to go back to your normal agents.

3. Open **http://localhost:8000** in a browser. Zoom the browser to 110-125% so the room
   can read it.

4. Rehearse once with the steps below, then stop the server (Ctrl+C), delete
   `F:\agent-demo-data`, and start again for a clean demo.

5. Keep a second PowerShell window ready for step 11.

> **Backup plan if the internet or REM AI fails during the demo:** stop the server, set
> `ACC_MOCK=1` in `.env`, and start it again. Agents then use a built-in fake model that
> answers with the calculator and the clock, so you can still show creating, chatting,
> stopping, restarting and deleting.

---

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

## 10. Managing many agents (2 minutes)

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

## 11. Reliability: survives a server restart (1 minute)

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

## 12. Wrap-up and talking points (1 minute)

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

## If something goes wrong during the demo

| What you see | What to do |
|---|---|
| Chat says the API key is invalid (401) | The key in `REMAI_API_KEY` is wrong. Fix it in `.env` and restart the server. |
| "Insufficient credits" (402) | Top up REM AI credits, or switch to mock mode (see section 0). |
| Web search says it was blocked | DuckDuckGo sometimes blocks automated searches. Use the Wikipedia or weather examples instead, or set a free `BRAVE_API_KEY`. |
| An agent shows `error` | Open its **Live activity** or **Process log** tab. The error text and a hint are shown there. Click **↻ Restart**. |
| The page looks stuck | Refresh the browser. Nothing is lost; all state is on the server. |
| Port 8000 is busy | Set `ACC_PORT=8080` in `.env`, restart, and open http://localhost:8080. |
