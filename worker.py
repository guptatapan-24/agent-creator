"""Agent worker: one OS process per agent, launched and supervised by server.py.

It reads its configuration from the database, runs the REM AI model in a
tool-calling loop (REM AI speaks the OpenAI chat completions API), and writes
every step (text, tool calls, results, usage, status) back to the database so
the GUI can show it live.

Usage: python worker.py <agent_id>
"""
import html
import ipaddress
import json
import os
import re
import socket
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import db
import platform_utils as plat

AGENT_ID = sys.argv[1] if len(sys.argv) > 1 else None
MOCK = os.environ.get("ACC_MOCK") == "1"          # offline demo mode: no API calls
ALLOW_PRIVATE = os.environ.get("ACC_ALLOW_PRIVATE_URLS") == "1"
REMAI_BASE_URL = os.environ.get("REMAI_BASE_URL", "https://ai.remplatforms.com/v1")
MAX_MEMORY_MESSAGES = 120
TOOL_OUTPUT_LIMIT = 20_000
PARENT_PID = int(os.environ.get("ACC_PARENT_PID") or 0)
_stopping = False


# --------------------------------------------------------------------------- built-in tools
# Defined as name/description/parameters (JSON Schema), sent in OpenAI "function" format.

BUILTIN_TOOLS = {
    "current_time": [{
        "name": "current_time",
        "description": "Get the current date and time (UTC and server local time).",
        "parameters": {"type": "object", "properties": {}},
    }],
    "fetch_url": [{
        "name": "fetch_url",
        "description": "Download a public web page or RSS/JSON feed and return its readable text (truncated). "
                       "Use it to read pages, news feeds and public data.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string", "description": "Full http(s) URL"}},
            "required": ["url"],
        },
    }],
    "files": [
        {
            "name": "list_files",
            "description": "List files in the agent's private workspace folder.",
            "parameters": {"type": "object", "properties": {}},
        },
        {
            "name": "read_file",
            "description": "Read a text file from the agent's private workspace folder.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Relative path inside the workspace"}},
                "required": ["path"],
            },
        },
        {
            "name": "write_file",
            "description": "Create or overwrite a text file in the agent's private workspace folder. "
                           "Use mode 'append' to add to the end of an existing file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Relative path inside the workspace"},
                    "content": {"type": "string"},
                    "mode": {"type": "string", "enum": ["overwrite", "append"]},
                },
                "required": ["path", "content"],
            },
        },
    ],
    "http_request": [{
        "name": "http_request",
        "description": "Make an HTTP GET or POST request to a public URL and return the status and raw body "
                       "(truncated). Use for calling JSON APIs.",
        "parameters": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "method": {"type": "string", "enum": ["GET", "POST"]},
                "json_body": {"type": "object", "description": "JSON body for POST requests"},
            },
            "required": ["url"],
        },
    }],
}
BUILTIN_NAMES = {t["name"] for group in BUILTIN_TOOLS.values() for t in group}


def workspace() -> Path:
    p = db.WORKSPACES / AGENT_ID
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_path(rel: str) -> Path:
    base = workspace().resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Path escapes the workspace")
    return target


def check_public(url: str) -> None:
    """Stop model-chosen URLs from reaching this server or the private network
    (e.g. the control center's own API). Operator-configured webhooks skip this."""
    if ALLOW_PRIVATE:
        return
    host = urllib.parse.urlparse(url).hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return  # unresolvable here (e.g. resolved by a proxy); the request itself will fail or go out
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError(f"Blocked: {host} is a private or local address")


def http_call(url: str, method: str = "GET", body=None, query=None, headers=None, public_only=True):
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs are allowed")
    if public_only:
        check_public(url)
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"User-Agent": "agent-control-center/1.0", **(headers or {})}
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read(2_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read(4000).decode("utf-8", "replace")


def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript|svg|head).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|section|article)>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def run_local_tool(name: str, args: dict, custom: dict) -> str:
    if name == "current_time":
        now = datetime.now(timezone.utc)
        return f"UTC: {now.isoformat()}\nLocal: {datetime.now().astimezone().isoformat()}"
    if name == "list_files":
        files = [p.relative_to(workspace()).as_posix() for p in workspace().rglob("*") if p.is_file()]
        return "\n".join(sorted(files)) or "(workspace is empty)"
    if name == "read_file":
        return safe_path(args["path"]).read_text(encoding="utf-8", errors="replace")[:TOOL_OUTPUT_LIMIT]
    if name == "write_file":
        p = safe_path(args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a" if args.get("mode") == "append" else "w", encoding="utf-8", newline="") as f:
            f.write(args["content"])
        return f"Wrote {len(args['content'])} characters to {args['path']}"
    if name == "fetch_url":
        status, ctype, body = http_call(args["url"])
        text = html_to_text(body) if "html" in ctype else body
        return f"HTTP {status}\n{text[:TOOL_OUTPUT_LIMIT]}"
    if name == "http_request":
        status, _, body = http_call(args["url"], args.get("method", "GET"), args.get("json_body"))
        return f"HTTP {status}\n{body[:TOOL_OUTPUT_LIMIT]}"
    if name in custom:
        t = custom[name]
        headers = {}
        for line in (t.get("headers") or "").splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip()] = v.strip()
        if t.get("method", "POST") == "GET":
            status, _, body = http_call(t["url"], "GET", query=args, headers=headers, public_only=False)
        else:
            status, _, body = http_call(t["url"], t.get("method", "POST"), body=args, headers=headers,
                                        public_only=False)
        return f"HTTP {status}\n{body[:TOOL_OUTPUT_LIMIT]}"
    raise ValueError(f"Unknown tool: {name}")


def custom_tool_schema(t: dict) -> dict:
    props, required = {}, []
    for p in t.get("params", []):
        if not p.get("name"):
            continue
        props[p["name"]] = {"type": p.get("type", "string"), "description": p.get("description", "")}
        if p.get("required"):
            required.append(p["name"])
    return {
        "name": t["name"],
        "description": t.get("description") or f"Call the {t['name']} webhook",
        "parameters": {"type": "object", "properties": props, "required": required},
    }


def build_tools(agent: dict):
    defs = []
    for key in agent["tools"]:
        defs.extend(BUILTIN_TOOLS.get(key, []))
    custom = {t["name"]: t for t in agent["custom_tools"] if t.get("name") and t.get("url")}
    defs.extend(custom_tool_schema(t) for t in custom.values())
    return [{"type": "function", "function": d} for d in defs], custom


# --------------------------------------------------------------------------- model calls

_client = None


def call_model(agent: dict, messages: list, tools: list):
    global _client
    if MOCK:
        return mock_response(messages, tools)
    from openai import OpenAI  # REM AI is OpenAI-compatible
    if _client is None:
        headers = {"X-REM-Org": os.environ["REMAI_ORG"]} if os.environ.get("REMAI_ORG") else None
        _client = OpenAI(base_url=REMAI_BASE_URL, api_key=os.environ.get("REMAI_API_KEY"),
                         default_headers=headers, max_retries=4, timeout=300)
    params = dict(
        model=agent["model"],
        messages=messages,
        max_tokens=agent["max_tokens"],
        temperature=agent["temperature"],
        user=AGENT_ID,  # lets REM AI usage be broken down per agent
    )
    if tools:
        params["tools"] = tools
    return _client.chat.completions.create(**params)


def mock_response(messages, tools):
    """Deterministic fake model so the whole system can be demoed without an API key."""
    time.sleep(1.0)
    last = messages[-1]
    usage = SimpleNamespace(prompt_tokens=120, completion_tokens=40)
    names = {t["function"]["name"] for t in tools}
    if last["role"] == "user" and "current_time" in names:
        call = SimpleNamespace(id=f"call_mock{int(time.time() * 1000)}", type="function",
                               function=SimpleNamespace(name="current_time", arguments="{}"))
        msg = SimpleNamespace(content="Let me check the time first.", tool_calls=[call])
        return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")])
    text = last["content"] if last["role"] == "user" else "the tool result"
    msg = SimpleNamespace(content=f"[mock reply] I processed: {str(text)[:200]}", tool_calls=None)
    return SimpleNamespace(usage=usage, choices=[SimpleNamespace(message=msg, finish_reason="stop")])


# --------------------------------------------------------------------------- agent loop

def heartbeat(conn, **fields):
    db.update_agent(conn, AGENT_ID, last_heartbeat=time.time(), **fields)


def system_prompt(agent: dict) -> str:
    return (agent["system_prompt"] or "You are a helpful autonomous agent.") + (
        f"\n\nYour name is {agent['name']}. You run unattended inside an agent control center; "
        "operators read your activity log. Use your tools when they help. When you finish, reply with a "
        "concise summary of what you did and what you found.")


def run_turn(conn, agent: dict, user_text: str, use_memory: bool) -> str:
    """Send one user message and loop through tool calls until the model finishes."""
    tools, custom = build_tools(agent)
    history = []
    if use_memory:
        row = conn.execute("SELECT messages FROM memory WHERE agent_id=?", (AGENT_ID,)).fetchone()
        history = json.loads(row["messages"]) if row else []
        if len(history) > MAX_MEMORY_MESSAGES:
            history = []
            db.add_event(conn, AGENT_ID, "info", "Conversation memory reached its limit and was reset")
    history.append({"role": "user", "content": user_text})

    heartbeat(conn, status="working", last_activity=time.time())
    final_text = ""
    tin = tout = 0
    for _ in range(agent["max_steps"]):
        if _stopping:
            raise SystemExit(0)
        resp = call_model(agent, [{"role": "system", "content": system_prompt(agent)}] + history, tools)
        if resp.usage:
            tin += resp.usage.prompt_tokens or 0
            tout += resp.usage.completion_tokens or 0
            conn.execute("UPDATE agents SET tokens_in=tokens_in+?, tokens_out=tokens_out+?, last_heartbeat=? "
                         "WHERE id=?", (resp.usage.prompt_tokens or 0, resp.usage.completion_tokens or 0,
                                        time.time(), AGENT_ID))
        choice = resp.choices[0]
        msg = choice.message
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            db.add_event(conn, AGENT_ID, "thinking", reasoning)
        if msg.content and msg.content.strip():
            final_text = msg.content
            db.add_event(conn, AGENT_ID, "text", msg.content)

        calls = msg.tool_calls or []
        assistant = {"role": "assistant", "content": msg.content or ""}
        if calls:
            assistant["tool_calls"] = [{"id": c.id, "type": "function",
                                        "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                       for c in calls]
        history.append(assistant)

        for c in calls:
            name = c.function.name
            try:
                args = json.loads(c.function.arguments or "{}")
                if not isinstance(args, dict):
                    raise ValueError("arguments must be a JSON object")
            except ValueError as e:
                args, out, is_err = {}, f"Error: invalid tool arguments ({e})", True
            else:
                db.add_event(conn, AGENT_ID, "tool_call", f"{name}({json.dumps(args)[:300]})",
                             {"name": name, "input": args})
                try:
                    out, is_err = run_local_tool(name, args, custom), False
                except Exception as e:  # tool errors go back to the model, not up the stack
                    out, is_err = f"Error: {e}", True
            db.add_event(conn, AGENT_ID, "tool_error" if is_err else "tool_result", out[:1500])
            history.append({"role": "tool", "tool_call_id": c.id, "content": out})

        if calls:
            continue
        if choice.finish_reason == "length":
            db.add_event(conn, AGENT_ID, "info", "Reply was cut off by the max tokens limit")
        elif choice.finish_reason == "content_filter":
            db.add_event(conn, AGENT_ID, "error", "The reply was blocked by a content filter")
        break
    else:
        db.add_event(conn, AGENT_ID, "info", f"Stopped after reaching the step limit ({agent['max_steps']})")

    if use_memory:
        # Don't keep a half-finished tool exchange: drop trailing tool results and the call that made them.
        while history and history[-1]["role"] == "tool":
            history.pop()
        if history and history[-1].get("tool_calls"):
            history.pop()
        conn.execute("INSERT OR REPLACE INTO memory(agent_id, messages) VALUES (?,?)",
                     (AGENT_ID, json.dumps(history)))
    db.add_event(conn, AGENT_ID, "usage", f"{tin} input / {tout} output tokens", {"in": tin, "out": tout})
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


def process(conn, agent, text, source, inbox_id=None):
    conn.execute("UPDATE agents SET runs=runs+1 WHERE id=?", (AGENT_ID,))
    db.add_event(conn, AGENT_ID, "run_start", f"{source}: {text[:300]}")
    if inbox_id:
        conn.execute("UPDATE inbox SET status='processing' WHERE id=?", (inbox_id,))
    try:
        use_memory = agent["memory"] and source == "chat"
        result = run_turn(conn, agent, text, use_memory)
        db.add_event(conn, AGENT_ID, "run_end", result[:500] or "(finished)")
        if inbox_id:
            conn.execute("UPDATE inbox SET status='done', response=?, finished_at=? WHERE id=?",
                         (result, time.time(), inbox_id))
        db.update_agent(conn, AGENT_ID, last_error=None)
    except SystemExit:
        raise
    except Exception as e:
        msg = describe_error(e)
        db.add_event(conn, AGENT_ID, "error", msg, {"traceback": traceback.format_exc()})
        db.update_agent(conn, AGENT_ID, last_error=msg)
        if inbox_id:
            conn.execute("UPDATE inbox SET status='error', response=?, finished_at=? WHERE id=?",
                         (msg, time.time(), inbox_id))


def next_inbox(conn):
    return conn.execute("SELECT * FROM inbox WHERE agent_id=? AND status='pending' ORDER BY id LIMIT 1",
                        (AGENT_ID,)).fetchone()


def main():
    def on_term(*_):
        global _stopping
        _stopping = True
        raise SystemExit(0)

    plat.install_stop_handler(on_term)
    conn = db.connect()
    agent = db.get_agent(conn, AGENT_ID)
    if agent is None:
        sys.exit(f"No agent {AGENT_ID}")
    # Messages left half-processed by a previous process are retried.
    conn.execute("UPDATE inbox SET status='pending' WHERE agent_id=? AND status='processing'", (AGENT_ID,))
    heartbeat(conn, status="idle", pid=os.getpid(), started_at=time.time(), last_error=None)
    db.add_event(conn, AGENT_ID, "status", f"Agent process started (pid {os.getpid()}, config v{agent['version']}, "
                                           f"mode {agent['mode']}{', MOCK' if MOCK else ''})")
    try:
        if agent["mode"] == "once":
            process(conn, agent, agent["task"], "task")
            db.update_agent(conn, AGENT_ID, desired_state="stopped")
            db.add_event(conn, AGENT_ID, "status", "One-off task finished; agent stopped")
            return
        next_run = time.time() if agent["mode"] == "scheduled" else float("inf")
        while not _stopping:
            if PARENT_PID and not plat.pid_alive(PARENT_PID):
                db.add_event(conn, AGENT_ID, "status", "Control server is gone; exiting (it will relaunch me)")
                return
            msg = next_inbox(conn)
            if msg:
                text = msg["content"] if msg["kind"] == "chat" else (msg["content"] or agent["task"])
                process(conn, agent, text, "chat" if msg["kind"] == "chat" else "manual trigger", msg["id"])
                continue
            if time.time() >= next_run:
                process(conn, agent, agent["task"], "scheduled run")
                next_run = time.time() + max(10, agent["interval_seconds"])
                continue
            heartbeat(conn, status="sleeping" if agent["mode"] == "scheduled" else "idle")
            time.sleep(1.5)
    finally:
        heartbeat(conn, status="stopped", pid=None)
        db.add_event(conn, AGENT_ID, "status", "Agent process exited")


if __name__ == "__main__":
    main()
