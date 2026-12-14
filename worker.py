"""Agent worker: one OS process per agent, launched and supervised by server.py.

It reads its configuration from the database, runs the REM AI model in a
tool-calling loop (REM AI speaks the OpenAI chat completions API), and writes
every step (text, tool calls, results, usage, status) back to the database so
the GUI can show it live.

Stopping: the server gives each launch a run token. The worker checks it between
every step and exits as soon as the token is withdrawn (stop) or replaced
(restart), so stopping works without signals, which is what Windows needs.

Usage: python worker.py <agent_id>
"""
import json
import os
import sys
import time
import traceback
from datetime import datetime, timedelta
from types import SimpleNamespace

import envfile

envfile.load()   # normally already inherited from the server; also covers running a worker by hand

import db
import platform_utils as plat
import tools as T

AGENT_ID = sys.argv[1] if len(sys.argv) > 1 else None
RUN_TOKEN = os.environ.get("ACC_RUN_TOKEN")
PARENT_PID = int(os.environ.get("ACC_PARENT_PID") or 0)
MOCK = os.environ.get("ACC_MOCK") == "1"          # offline demo mode: no API calls
REMAI_BASE_URL = (os.environ.get("REMAI_BASE_URL") or "https://ai.remplatforms.com/v1")
MAX_MEMORY_MESSAGES = 120


class StopRequested(Exception):
    """Raised anywhere in the loop when the control center wants this process gone."""


_conn = None
_last_parent_check = 0.0
_current_run = None


def ev(kind, summary="", data=None):
    db.add_event(_conn, AGENT_ID, kind, summary, data, run_id=_current_run)


def check_stop():
    """Exit promptly when stopped, restarted (new token) or when the control server died."""
    global _last_parent_check
    row = _conn.execute("SELECT desired_state, run_token FROM agents WHERE id=?", (AGENT_ID,)).fetchone()
    if row is None:
        raise StopRequested("agent deleted")
    if row["desired_state"] != "running" or (RUN_TOKEN and row["run_token"] != RUN_TOKEN):
        raise StopRequested("stopped from the control center")
    if PARENT_PID and time.time() - _last_parent_check > 5:
        _last_parent_check = time.time()
        if not plat.pid_alive(PARENT_PID):
            raise StopRequested("control server is gone (it will relaunch me)")


def workspace():
    p = db.WORKSPACES / AGENT_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------------------- model calls

_client = None


def call_model(agent: dict, messages: list, tool_defs: list):
    global _client
    if MOCK:
        return mock_response(messages, tool_defs)
    from openai import OpenAI  # REM AI is OpenAI-compatible
    if _client is None:
        headers = {"X-REM-Org": os.environ["REMAI_ORG"]} if os.environ.get("REMAI_ORG") else None
        _client = OpenAI(base_url=REMAI_BASE_URL, api_key=os.environ.get("REMAI_API_KEY") or "missing-key",
                         default_headers=headers, max_retries=4, timeout=300)
    params = dict(model=agent["model"], messages=messages, max_tokens=agent["max_tokens"],
                  temperature=agent["temperature"], user=AGENT_ID)  # `user` = per-agent usage in REM AI
    if tool_defs:
        params["tools"] = tool_defs
    return _client.chat.completions.create(**params)


def mock_response(messages, tool_defs):
    """Deterministic fake model so the whole system can be demoed without an API key."""
    for _ in range(4):  # ~1s, but stays responsive to stop
        time.sleep(0.25)
        check_stop()
    last = messages[-1]
    usage = SimpleNamespace(prompt_tokens=120, completion_tokens=40)
    names = {t["function"]["name"] for t in tool_defs}
    text = last.get("content") or ""
    if last["role"] == "user" and "slow" in text:  # lets tests exercise stopping a long run
        for _ in range(240):
            time.sleep(0.25)
            check_stop()
    if last["role"] == "user":
        call = None
        if "calculator" in names and any(ch.isdigit() for ch in text):
            expr = "".join(ch for ch in text if ch in "0123456789+-*/(). ") or "1+1"
            call = ("calculator", {"expression": expr.strip()})
        elif "current_time" in names:
            call = ("current_time", {})
        if call:
            tc = SimpleNamespace(id=f"call_mock{int(time.time() * 1000)}", type="function",
                                 function=SimpleNamespace(name=call[0], arguments=json.dumps(call[1])))
            msg = SimpleNamespace(content=f"Let me use {call[0]}.", tool_calls=[tc])
            return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")])
    reply = f"[mock reply] I processed: {str(text)[:200]}" if last["role"] == "user" else \
        f"[mock reply] The tool said: {str(last.get('content'))[:200]}"
    msg = SimpleNamespace(content=reply, tool_calls=None)
    return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg, finish_reason="stop")])


# --------------------------------------------------------------------------- agent loop

def system_prompt(agent: dict) -> str:
    now = datetime.now().astimezone()
    return (agent["system_prompt"] or "You are a helpful autonomous agent.") + (
        f"\n\nYour name is {agent['name']}. You run unattended inside an agent control center; operators read "
        "your activity log. Use your tools when they help, and don't invent facts a tool could check. "
        "When you finish, reply with a concise summary of what you did and what you found."
        f"\nCurrent local date: {now:%A %d %B %Y}.")


def run_turn(agent: dict, user_text: str, use_memory: bool, stats: dict) -> str:
    """Send one user message and loop through tool calls until the model finishes."""
    tool_defs, custom = T.build(agent)
    allowed = {t["function"]["name"] for t in tool_defs}
    ctx = T.ToolContext(_conn, AGENT_ID, agent["name"], workspace(), check_stop)
    history = []
    if use_memory:
        row = _conn.execute("SELECT messages FROM memory WHERE agent_id=?", (AGENT_ID,)).fetchone()
        history = json.loads(row["messages"]) if row else []
        if len(history) > MAX_MEMORY_MESSAGES:
            history = []
            ev("info", "Conversation memory reached its limit and was reset")
    history.append({"role": "user", "content": user_text})

    final_text = ""
    for _ in range(agent["max_steps"]):
        check_stop()
        resp = call_model(agent, [{"role": "system", "content": system_prompt(agent)}] + history, tool_defs)
        stats["steps"] += 1
        if resp.usage:
            pin, pout = resp.usage.prompt_tokens or 0, resp.usage.completion_tokens or 0
            stats["in"] += pin
            stats["out"] += pout
            _conn.execute("UPDATE agents SET tokens_in=tokens_in+?, tokens_out=tokens_out+?, last_heartbeat=? "
                          "WHERE id=?", (pin, pout, time.time(), AGENT_ID))
        choice = resp.choices[0]
        msg = choice.message
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            ev("thinking", reasoning)
        if msg.content and msg.content.strip():
            final_text = msg.content
            ev("text", msg.content)

        calls = msg.tool_calls or []
        assistant = {"role": "assistant", "content": msg.content or ""}
        if calls:
            assistant["tool_calls"] = [{"id": c.id, "type": "function",
                                        "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                       for c in calls]
        history.append(assistant)

        for c in calls:
            check_stop()
            name = c.function.name
            stats["tools"] += 1
            try:
                args = json.loads(c.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("arguments must be a JSON object")
            except ValueError as e:
                out, is_err = f"Error: invalid tool arguments ({e})", True
            else:
                ev("tool_call", f"{name}({json.dumps(args, ensure_ascii=False)[:300]})", {"name": name, "input": args})
                started = time.time()
                try:
                    out, is_err = T.execute(ctx, name, args, custom, allowed), False
                except StopRequested:
                    raise
                except Exception as e:  # tool errors go back to the model, not up the stack
                    out, is_err = f"Error: {e}", True
                stats["tool_ms"] = stats.get("tool_ms", 0) + int((time.time() - started) * 1000)
            ev("tool_error" if is_err else "tool_result", out[:1500])
            history.append({"role": "tool", "tool_call_id": c.id, "content": out})

        if calls:
            continue
        if choice.finish_reason == "length":
            ev("info", "Reply was cut off by the max tokens limit")
        elif choice.finish_reason == "content_filter":
            ev("error", "The reply was blocked by a content filter")
        break
    else:
        ev("info", f"Stopped after reaching the step limit ({agent['max_steps']})")

    if use_memory:
        # Don't keep a half-finished tool exchange: drop trailing tool results and the call that made them.
        while history and history[-1]["role"] == "tool":
            history.pop()
        if history and history[-1].get("tool_calls"):
            history.pop()
        _conn.execute("INSERT OR REPLACE INTO memory(agent_id, messages) VALUES (?,?)",
                      (AGENT_ID, json.dumps(history, ensure_ascii=False)))
    return final_text


def describe_error(e: Exception) -> str:
    status = getattr(e, "status_code", None)
    hints = {401: "the REM AI key is missing or invalid (check REMAI_API_KEY)",
             402: "the organisation has no REM Credits left",
             403: "X-REM-Org does not match the key's organisation",
             404: "this key may not call that model (check the model name)",
             429: "rate limit or budget reached; retried with backoff and still failing"}
    msg = f"{type(e).__name__}: {e}"
    return f"{msg} — {hints[status]}" if status in hints else msg


def process(agent, text, source, inbox_id=None):
    global _current_run
    _conn.execute("UPDATE agents SET runs=runs+1, status='working', last_activity=?, last_heartbeat=? WHERE id=?",
                  (time.time(), time.time(), AGENT_ID))
    _current_run = _conn.execute("INSERT INTO runs(agent_id, source, input, started_at) VALUES (?,?,?,?)",
                                 (AGENT_ID, source, text[:5000], time.time())).lastrowid
    ev("run_start", f"{source}: {text[:300]}")
    if inbox_id:
        _conn.execute("UPDATE inbox SET status='processing' WHERE id=?", (inbox_id,))
    stats = {"steps": 0, "tools": 0, "in": 0, "out": 0}
    status, result = "done", ""
    try:
        use_memory = agent["memory"] and source == "chat"
        result = run_turn(agent, text, use_memory, stats)
        ev("run_end", result[:500] or "(finished)")
        if inbox_id:
            _conn.execute("UPDATE inbox SET status='done', response=?, finished_at=? WHERE id=?",
                          (result, time.time(), inbox_id))
        db.update_agent(_conn, AGENT_ID, last_error=None)
    except StopRequested as e:
        status, result = "stopped", f"Stopped before finishing ({e})"
        if inbox_id:
            _conn.execute("UPDATE inbox SET status='error', response=?, finished_at=? WHERE id=?",
                          ("The agent was stopped before it finished.", time.time(), inbox_id))
        raise
    except Exception as e:
        status, result = "error", describe_error(e)
        ev("error", result, {"traceback": traceback.format_exc()})
        db.update_agent(_conn, AGENT_ID, last_error=result)
        if inbox_id:
            _conn.execute("UPDATE inbox SET status='error', response=?, finished_at=? WHERE id=?",
                          (result, time.time(), inbox_id))
    finally:
        ev("usage", f"{stats['in']} input / {stats['out']} output tokens, {stats['steps']} model calls, "
                    f"{stats['tools']} tool calls", stats)
        _conn.execute("UPDATE runs SET status=?, result=?, steps=?, tool_calls=?, tokens_in=?, tokens_out=?, "
                      "finished_at=? WHERE id=?", (status, result[:20000], stats["steps"], stats["tools"],
                                                   stats["in"], stats["out"], time.time(), _current_run))
        _current_run = None


def next_scheduled_run(agent, after: float) -> float:
    if agent["schedule_type"] == "daily":
        times = []
        for part in agent["schedule_times"].replace(";", ",").split(","):
            part = part.strip()
            if part:
                h, m = part.split(":")
                times.append((int(h), int(m)))
        if times:
            base = datetime.fromtimestamp(after)
            candidates = []
            for day in range(0, 2):
                d = base + timedelta(days=day)
                for h, m in times:
                    t = d.replace(hour=h, minute=m, second=0, microsecond=0)
                    if t.timestamp() > after:
                        candidates.append(t.timestamp())
            return min(candidates)
    return after + max(10, agent["interval_seconds"])


def next_inbox():
    return _conn.execute("SELECT * FROM inbox WHERE agent_id=? AND status='pending' ORDER BY id LIMIT 1",
                         (AGENT_ID,)).fetchone()


def main():
    global _conn

    def on_term(*_):
        raise StopRequested("stop signal")

    plat.install_stop_handler(on_term)
    _conn = db.connect()
    agent = db.get_agent(_conn, AGENT_ID)
    if agent is None:
        sys.exit(f"No agent {AGENT_ID}")
    # Messages left half-processed by a previous process are retried.
    _conn.execute("UPDATE inbox SET status='pending' WHERE agent_id=? AND status='processing'", (AGENT_ID,))
    db.update_agent(_conn, AGENT_ID, status="idle", worker_pid=os.getpid(), started_at=time.time(),
                    last_heartbeat=time.time(), last_error=None)
    ev("status", f"Agent process started (pid {os.getpid()}, config v{agent['version']}, mode {agent['mode']}"
                 f"{', MOCK' if MOCK else ''})")
    reason = "finished"
    try:
        check_stop()
        if agent["mode"] == "once":
            process(agent, agent["task"], "task")
            db.update_agent(_conn, AGENT_ID, desired_state="stopped")
            ev("status", "One-off task finished; agent stopped")
            return
        next_run = None
        if agent["mode"] == "scheduled":
            # interval: first run right away; daily: wait for the next listed time
            next_run = time.time() if agent["schedule_type"] != "daily" else next_scheduled_run(agent, time.time())
        db.update_agent(_conn, AGENT_ID, next_run_at=next_run)
        while True:
            check_stop()
            msg = next_inbox()
            if msg:
                source = {"chat": "chat", "agent": "chat"}.get(msg["kind"], "manual trigger")
                text = msg["content"] if msg["kind"] != "trigger" else (msg["content"] or agent["task"])
                process(agent, text, source, msg["id"])
                continue
            if next_run is not None and time.time() >= next_run:
                process(agent, agent["task"], "scheduled run")
                next_run = next_scheduled_run(agent, time.time())
                db.update_agent(_conn, AGENT_ID, next_run_at=next_run)
                continue
            db.update_agent(_conn, AGENT_ID, status="sleeping" if next_run else "idle", last_heartbeat=time.time())
            time.sleep(1.0)
    except StopRequested as e:
        reason = str(e)
    finally:
        try:
            # Only touch the shared status if we are still the current process for this agent.
            row = _conn.execute("SELECT run_token FROM agents WHERE id=?", (AGENT_ID,)).fetchone()
            if row and (not RUN_TOKEN or row["run_token"] in (RUN_TOKEN, None)):
                db.update_agent(_conn, AGENT_ID, status="stopped", worker_pid=None, next_run_at=None)
            if row:
                ev("status", f"Agent process exited ({reason})")
        except Exception:
            pass


if __name__ == "__main__":
    main()
