"""Built-in agent tools: the catalog shown in the GUI and their implementations.

Each catalog entry is one checkbox in the GUI and may provide several functions to the model.
Definitions use JSON Schema and are sent in OpenAI "function" format.
"""
import ast
import html
import ipaddress
import json
import math
import os
import re
import smtplib
import socket
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

OUTPUT_LIMIT = 20_000
ALLOW_PRIVATE = os.environ.get("ACC_ALLOW_PRIVATE_URLS") == "1"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) agent-control-center/1.1"
# Wikimedia asks automated tools to identify themselves instead of posing as a browser.
TOOL_UA = "AgentControlCenter/1.1 (https://github.com/guptatapan-24/agent-creator)"


def _obj(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or []}


def _s(desc, **extra):
    return {"type": "string", "description": desc, **extra}


# --------------------------------------------------------------------------- catalog

CATALOG = [
    {"key": "web_search", "label": "Web search", "category": "Web",
     "desc": "Search the internet (DuckDuckGo; Brave Search if BRAVE_API_KEY is set)",
     "functions": [{"name": "web_search", "description": "Search the web. Returns titles, URLs and snippets. "
                    "Follow up with fetch_url to read a result.",
                    "parameters": _obj({"query": _s("Search query"),
                                        "max_results": {"type": "integer", "description": "1-10, default 5"}},
                                       ["query"])}]},
    {"key": "fetch_url", "label": "Read web pages", "category": "Web",
     "desc": "Download a public page or RSS/JSON feed as text",
     "functions": [{"name": "fetch_url", "description": "Download a public web page or RSS/JSON feed and return "
                    "its readable text (truncated).", "parameters": _obj({"url": _s("Full http(s) URL")}, ["url"])}]},
    {"key": "wikipedia", "label": "Wikipedia", "category": "Web",
     "desc": "Look up encyclopedia articles and summaries",
     "functions": [{"name": "wikipedia", "description": "Search Wikipedia and return the best matching article "
                    "summaries.", "parameters": _obj({"query": _s("Topic to look up"),
                                                      "language": _s("Wikipedia language code, default en")},
                                                     ["query"])}]},
    {"key": "weather", "label": "Weather", "category": "Web",
     "desc": "Current weather and 3-day forecast for any city (Open-Meteo)",
     "functions": [{"name": "weather", "description": "Get current weather and a 3-day forecast for a place.",
                    "parameters": _obj({"place": _s("City name, e.g. 'Pune' or 'Paris, France'")}, ["place"])}]},
    {"key": "http_request", "label": "HTTP requests / APIs", "category": "Web",
     "desc": "Call public APIs (GET/POST/PUT/DELETE) from this computer",
     "functions": [{"name": "http_request", "description": "Make an HTTP request to a public URL and return the "
                    "status and raw body (truncated). Use for JSON APIs.",
                    "parameters": _obj({"url": _s("Full http(s) URL"),
                                        "method": _s("HTTP method", enum=["GET", "POST", "PUT", "DELETE"]),
                                        "json_body": {"type": "object", "description": "JSON body"},
                                        "headers": {"type": "object", "description": "Extra headers"}},
                                       ["url"])}]},
    {"key": "files", "label": "Workspace files", "category": "Data",
     "desc": "Read/write/list/delete files in the agent's own folder",
     "functions": [
         {"name": "list_files", "description": "List files in your private workspace folder.", "parameters": _obj()},
         {"name": "read_file", "description": "Read a text file from your workspace.",
          "parameters": _obj({"path": _s("Relative path inside the workspace")}, ["path"])},
         {"name": "write_file", "description": "Create or overwrite a text file in your workspace. "
          "Use mode 'append' to add to the end.",
          "parameters": _obj({"path": _s("Relative path inside the workspace"), "content": _s("Text to write"),
                              "mode": _s("overwrite (default) or append", enum=["overwrite", "append"])},
                             ["path", "content"])},
         {"name": "delete_file", "description": "Delete a file from your workspace.",
          "parameters": _obj({"path": _s("Relative path inside the workspace")}, ["path"])},
     ]},
    {"key": "long_term_memory", "label": "Long-term memory", "category": "Data",
     "desc": "Remember facts across runs and restarts (remember / recall / forget)",
     "functions": [
         {"name": "remember", "description": "Save a fact under a short key so you can recall it in later runs. "
          "Saving to an existing key replaces it.",
          "parameters": _obj({"key": _s("Short name, e.g. 'customer_acme_plan'"), "value": _s("What to remember")},
                             ["key", "value"])},
         {"name": "recall", "description": "Look up saved facts. Without a query, lists everything.",
          "parameters": _obj({"query": _s("Words to search for in keys and values (optional)")})},
         {"name": "forget", "description": "Delete a saved fact.", "parameters": _obj({"key": _s("Key")}, ["key"])},
     ]},
    {"key": "calculator", "label": "Calculator", "category": "Data",
     "desc": "Exact arithmetic and math functions",
     "functions": [{"name": "calculator", "description": "Evaluate a math expression exactly, e.g. "
                    "'(1250*0.18)+42', 'sqrt(2)', 'round(1234.5678, 2)', 'mean([3,4,5])'.",
                    "parameters": _obj({"expression": _s("The expression")}, ["expression"])}]},
    {"key": "current_time", "label": "Current time", "category": "Data",
     "desc": "Know today's date and time",
     "functions": [{"name": "current_time", "description": "Get the current date and time (UTC and local).",
                    "parameters": _obj()}]},
    {"key": "run_python", "label": "Run Python code", "category": "Advanced",
     "desc": "Run Python on this computer in the agent's folder (timeout 2 min)",
     "warning": "Runs real code on this computer. It is not a sandbox: only enable for agents you trust.",
     "functions": [{"name": "run_python", "description": "Run a Python 3 script and return its output. The working "
                    "directory is your workspace folder, so it can read/write your files. Print results you need. "
                    "Only the standard library is guaranteed to be installed.",
                    "parameters": _obj({"code": _s("Python source code"),
                                        "timeout_seconds": {"type": "integer", "description": "Default 30, max 120"}},
                                       ["code"])}]},
    {"key": "send_email", "label": "Send email", "category": "Advanced",
     "desc": "Send emails via your SMTP server (set ACC_SMTP_* variables)",
     "warning": "Emails are sent from your account. Consider listing allowed recipients in ACC_EMAIL_ALLOWED_TO.",
     "functions": [{"name": "send_email", "description": "Send a plain-text email.",
                    "parameters": _obj({"to": _s("Recipient address(es), comma-separated. Leave this EMPTY (or write "
                                                 "'me') to email the user you are working for: do that "
                                                 "whenever they say 'email me', 'mail it to me' or give no "
                                                 "address. Their address is configured; never ask for it."),
                                        "subject": _s("Subject line"), "body": _s("Plain-text body")},
                                       ["subject", "body"])}]},
    {"key": "ask_agent", "label": "Talk to other agents", "category": "Advanced",
     "desc": "Delegate work to another agent and get its answer (multi-agent teams)",
     "functions": [{"name": "ask_agent", "description": "Send a message to another agent in this control center and "
                    "wait for its reply. The other agent is started if needed.",
                    "parameters": _obj({"agent": _s("Name of the other agent"),
                                        "message": _s("What you want it to do; include all needed context")},
                                       ["agent", "message"])},
                   {"name": "list_agents", "description": "List the other agents you can talk to.",
                    "parameters": _obj()}]},
]
CATALOG_BY_KEY = {c["key"]: c for c in CATALOG}
BUILTIN_FUNCTION_NAMES = {f["name"] for c in CATALOG for f in c["functions"]}


def catalog_for_gui():
    return [{k: v for k, v in c.items() if k != "functions"} | {"functions": [f["name"] for f in c["functions"]]}
            for c in CATALOG]


def smtp_configured() -> bool:
    return bool(os.environ.get("ACC_SMTP_HOST"))


def email_default_to() -> str:
    """Where 'email me' goes: ACC_EMAIL_DEFAULT_TO, else the sender address."""
    return (os.environ.get("ACC_EMAIL_DEFAULT_TO") or os.environ.get("ACC_SMTP_FROM")
            or os.environ.get("ACC_SMTP_USER") or "").strip()


# --------------------------------------------------------------------------- helpers

def check_public(url: str) -> None:
    """Stop model-chosen URLs from reaching this computer or the private network
    (e.g. the control center's own API). Operator-configured webhooks skip this."""
    if ALLOW_PRIVATE:
        return
    host = urllib.parse.urlparse(url).hostname or ""
    if host.lower() in ("localhost",) or host.endswith(".local"):
        raise ValueError(f"Blocked: {host} is a local address")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return  # unresolvable here (e.g. resolved by a proxy); the request itself will fail or go out
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(f"Blocked: {host} is a private or local address")


def http_call(url, method="GET", body=None, query=None, headers=None, public_only=True, form=None, timeout=30):
    if not str(url).startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs are allowed")
    if public_only:
        check_public(url)
    if query:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(query)
    hdrs = {"User-Agent": UA, **(headers or {})}
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read(4000).decode("utf-8", "replace")


def get_json(url, query=None, headers=None):
    status, _, body = http_call(url, query=query, headers=headers)
    if status == 429:
        raise ValueError("The service is rate-limiting requests from this network right now; try again in a few "
                         "minutes or use another tool.")
    if status >= 400:
        raise ValueError(f"HTTP {status}: {body[:300]}")
    return json.loads(body)


def page_to_text(s: str) -> str:
    """Readable text of a web page: its title plus the main/article content when the page marks it."""
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", s)
    body = s
    for tag in ("main", "article"):
        m = re.search(rf"(?is)<{tag}\b[^>]*>(.*)</{tag}>", s)
        if m and len(html_to_text(m.group(1))) > 400:
            body = m.group(1)
            break
    body = re.sub(r"(?is)<(header|aside|form|figure)\b.*?</\1>", " ", body)
    body = re.sub(r'(?is)<(div|table|ul)\b[^>]*class="[^"]*(navbox|sidebar|toc|catlinks|mw-jump|reflist|metadata|'
                  r'printfooter|interlanguage|menu|cookie)[^"]*"[^>]*>.*?</\1>', " ", body)
    text = html_to_text(body)
    lines = [ln.strip() for ln in text.split("\n")]
    text = "\n".join(ln for ln in lines if len(ln) > 2 or ln.isdigit())
    head = html_to_text(title.group(1)) if title else ""
    return f"{head}\n\n{text}" if head else text


def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(script|style|noscript|svg|head|nav|footer)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d|section|article)>", "\n", s)
    s = html.unescape(re.sub(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>""", " ", s))  # tags, even with > inside quotes
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def _clip(s: str, n=OUTPUT_LIMIT) -> str:
    return s if len(s) <= n else s[:n] + f"\n…(truncated, {len(s) - n} more characters)"


# --------------------------------------------------------------------------- implementations

def t_current_time(ctx, a):
    now = datetime.now(timezone.utc)
    local = datetime.now().astimezone()
    return f"UTC: {now.isoformat(timespec='seconds')}\nLocal: {local.isoformat(timespec='seconds')} ({local:%A})"


def t_fetch_url(ctx, a):
    status, ctype, body = http_call(a["url"])
    text = page_to_text(body) if "html" in ctype.lower() else body
    return _clip(f"HTTP {status}\n{text}")


def t_http_request(ctx, a):
    hdrs = {str(k): str(v) for k, v in (a.get("headers") or {}).items()}
    status, _, body = http_call(a["url"], a.get("method", "GET"), a.get("json_body"), headers=hdrs)
    return _clip(f"HTTP {status}\n{body}")


def t_web_search(ctx, a):
    q, n = a["query"], max(1, min(10, int(a.get("max_results") or 5)))
    if os.environ.get("BRAVE_API_KEY"):
        data = get_json("https://api.search.brave.com/res/v1/web/search", {"q": q, "count": n},
                        headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"], "Accept": "application/json"})
        results = [(r.get("title", ""), r.get("url", ""), html_to_text(r.get("description", "")))
                   for r in (data.get("web") or {}).get("results", [])[:n]]
    else:
        status, _, body = http_call("https://html.duckduckgo.com/html/", "POST", form={"q": q})
        if status == 202 or "anomaly" in body[:20000].lower() or status >= 400:
            raise ValueError("DuckDuckGo refused the search with a bot check (this happens on some networks, "
                             "VPNs and servers). Try again later, use wikipedia/fetch_url, or ask the operator to "
                             "set a free BRAVE_API_KEY for reliable search.")
        results = []
        blocks = re.split(r'(?i)<div[^>]+class="[^"]*\bresult\b[^"]*"', body)[1:]
        for b in blocks:
            m = re.search(r'(?is)<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', b)
            if not m:
                continue
            href = html.unescape(m.group(1))
            if "uddg=" in href:
                href = urllib.parse.unquote(urllib.parse.parse_qs(urllib.parse.urlparse(href).query)["uddg"][0])
            if "duckduckgo.com/y.js" in href:  # ads
                continue
            sm = re.search(r'(?is)class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(a|div|td)>', b)
            results.append((html_to_text(m.group(2)), href, html_to_text(sm.group(1)) if sm else ""))
            if len(results) >= n:
                break
    if not results:
        return f"No results for {q!r}. Try different words, or use wikipedia / fetch_url."
    return "\n\n".join(f"{i}. {t}\n   {u}\n   {s}" for i, (t, u, s) in enumerate(results, 1))


def t_wikipedia(ctx, a):
    lang = re.sub(r"[^a-z-]", "", (a.get("language") or "en").lower()) or "en"
    base = f"https://{lang}.wikipedia.org"
    ua = {"User-Agent": TOOL_UA, "Api-User-Agent": TOOL_UA}
    data = get_json(f"{base}/w/api.php", {"action": "query", "list": "search", "srsearch": a["query"],
                                          "srlimit": 3, "format": "json"}, headers=ua)
    hits = data.get("query", {}).get("search", [])
    if not hits:
        return f"No Wikipedia article found for {a['query']!r}."
    out = []
    for i, h in enumerate(hits):
        title = h["title"]
        url = f"{base}/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
        if i == 0:
            try:
                s = get_json(f"{base}/api/rest_v1/page/summary/{urllib.parse.quote(title.replace(' ', '_'), safe='')}",
                             headers=ua)
                out.append(f"## {title}\n{url}\n{s.get('extract', '')}")
                continue
            except Exception:
                pass
        out.append(f"## {title}\n{url}\n{html_to_text(h.get('snippet', ''))}…")
    return _clip("\n\n".join(out))


WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "rime fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers", 81: "heavy showers",
       82: "violent showers", 95: "thunderstorm", 96: "thunderstorm with hail", 99: "severe thunderstorm"}


def t_weather(ctx, a):
    place = a["place"].split(",")[0].strip()
    geo = get_json("https://geocoding-api.open-meteo.com/v1/search", {"name": place, "count": 1, "language": "en"})
    if not geo.get("results"):
        return f"Could not find a place called {a['place']!r}."
    g = geo["results"][0]
    f = get_json("https://api.open-meteo.com/v1/forecast", {
        "latitude": g["latitude"], "longitude": g["longitude"], "timezone": "auto", "forecast_days": 3,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"})
    c, d = f["current"], f["daily"]
    lines = [f"{g['name']}, {g.get('admin1', '')} {g.get('country', '')} (local time {c['time']})",
             f"Now: {c['temperature_2m']}°C (feels {c['apparent_temperature']}°C), "
             f"{WMO.get(c['weather_code'], 'code ' + str(c['weather_code']))}, humidity {c['relative_humidity_2m']}%, "
             f"wind {c['wind_speed_10m']} km/h"]
    for i, day in enumerate(d["time"]):
        lines.append(f"{day}: {d['temperature_2m_min'][i]}–{d['temperature_2m_max'][i]}°C, "
                     f"{WMO.get(d['weather_code'][i], '')}, rain chance {d['precipitation_probability_max'][i]}%")
    return "\n".join(lines)


_MATH = {k: getattr(math, k) for k in ("sqrt", "log", "log10", "log2", "exp", "sin", "cos", "tan", "asin", "acos",
                                       "atan", "floor", "ceil", "factorial", "gcd", "radians", "degrees")}
_MATH.update(abs=abs, round=round, min=min, max=max, sum=sum, len=len, pow=pow,
             mean=statistics.mean, median=statistics.median, stdev=statistics.stdev)
_CONSTS = {"pi": math.pi, "e": math.e}
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b}
_CMP = {ast.Lt: lambda a, b: a < b, ast.Gt: lambda a, b: a > b, ast.LtE: lambda a, b: a <= b,
        ast.GtE: lambda a, b: a >= b, ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b}


def _num_ok(x):
    if isinstance(x, int) and x.bit_length() > 20000:
        raise ValueError("Number too large")
    return x


def _power(a, b):
    if abs(b) > 10000 or (isinstance(a, int) and isinstance(b, int) and b > 0 and abs(a) > 1
                          and b * max(1, abs(a).bit_length()) > 20000):
        raise ValueError("Result too large")
    return a ** b


def _calc(node):
    """Evaluate a parsed expression, allowing only arithmetic and whitelisted math functions."""
    if isinstance(node, ast.Expression):
        return _calc(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, (ast.List, ast.Tuple)):
        if len(node.elts) > 10000:
            raise ValueError("List too long")
        return [_calc(e) for e in node.elts]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _calc(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        a, b = _calc(node.left), _calc(node.right)
        if isinstance(node.op, ast.Pow):
            return _num_ok(_power(a, b))
        if type(node.op) in _BIN:
            if isinstance(node.op, ast.Mult) and (isinstance(a, list) or isinstance(b, list)):
                raise ValueError("Can't multiply lists")
            return _num_ok(_BIN[type(node.op)](a, b))
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _CMP:
        return _CMP[type(node.ops[0])](_calc(node.left), _calc(node.comparators[0]))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _MATH:
        args = [_calc(x) for x in node.args]
        kwargs = {k.arg: _calc(k.value) for k in node.keywords}
        if node.func.id == "pow" and len(args) == 2:
            return _num_ok(_power(*args))
        if node.func.id == "factorial" and args and args[0] > 3000:
            raise ValueError("Number too large")
        return _num_ok(_MATH[node.func.id](*args, **kwargs))
    if isinstance(node, ast.Name):
        raise ValueError(f"Unknown name: {node.id}")
    raise ValueError(f"Not allowed in expressions: {type(node).__name__}")


def t_calculator(ctx, a):
    expr = a["expression"].replace("^", "**").replace("×", "*").replace("÷", "/")
    if len(expr) > 2000:
        raise ValueError("Expression too long")
    return repr(_calc(ast.parse(expr, mode="eval")))


def t_list_files(ctx, a):
    files = [p for p in ctx.workspace.rglob("*") if p.is_file() and not p.name.startswith("_run_")]
    return "\n".join(f"{p.relative_to(ctx.workspace).as_posix()}  ({p.stat().st_size} bytes)"
                     for p in sorted(files)) or "(workspace is empty)"


def t_read_file(ctx, a):
    return _clip(ctx.safe_path(a["path"]).read_text(encoding="utf-8", errors="replace"))


def t_write_file(ctx, a):
    p = ctx.safe_path(a["path"])
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a" if a.get("mode") == "append" else "w", encoding="utf-8", newline="") as f:
        f.write(a["content"])
    return f"Wrote {len(a['content'])} characters to {a['path']}"


def t_delete_file(ctx, a):
    p = ctx.safe_path(a["path"])
    if not p.is_file():
        return f"No such file: {a['path']}"
    p.unlink()
    return f"Deleted {a['path']}"


def t_remember(ctx, a):
    ctx.conn.execute("INSERT OR REPLACE INTO kv(agent_id, key, value, updated_at) VALUES (?,?,?,?)",
                     (ctx.agent_id, a["key"].strip()[:200], a["value"], time.time()))
    return f"Remembered '{a['key']}'."


def t_recall(ctx, a):
    rows = ctx.conn.execute("SELECT key, value, updated_at FROM kv WHERE agent_id=? ORDER BY updated_at DESC",
                            (ctx.agent_id,)).fetchall()
    q = (a.get("query") or "").lower().split()
    hits = [r for r in rows if all(w in (r["key"] + " " + (r["value"] or "")).lower() for w in q)]
    if not hits:
        return "Nothing saved yet." if not rows else f"Nothing matches {a.get('query')!r}."
    return _clip("\n".join(f"- {r['key']}: {r['value']}" for r in hits[:100]))


def t_forget(ctx, a):
    n = ctx.conn.execute("DELETE FROM kv WHERE agent_id=? AND key=?", (ctx.agent_id, a["key"])).rowcount
    return f"Forgot '{a['key']}'." if n else f"No saved fact called '{a['key']}'."


def t_run_python(ctx, a):
    timeout = max(1, min(120, int(a.get("timeout_seconds") or 30)))
    script = ctx.workspace / f"_run_{int(time.time() * 1000)}.py"
    script.write_text(a["code"], encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ("KEY", "TOKEN", "SECRET", "PASSWORD"))}
    env["PYTHONUTF8"] = "1"
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([sys.executable, "-I", script.name], cwd=ctx.workspace, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=env, **kw)
        out = (r.stdout or "") + (f"\n[stderr]\n{r.stderr}" if r.stderr else "")
        return _clip(f"exit code {r.returncode}\n{out.strip() or '(no output; use print())'}")
    except subprocess.TimeoutExpired:
        return f"Timed out after {timeout}s"
    finally:
        script.unlink(missing_ok=True)


def t_send_email(ctx, a):
    host = os.environ.get("ACC_SMTP_HOST")
    if not host:
        raise ValueError("Email is not configured. Set ACC_SMTP_HOST, ACC_SMTP_PORT, ACC_SMTP_USER, "
                         "ACC_SMTP_PASSWORD and ACC_SMTP_FROM, then restart the control center.")
    me = email_default_to()
    to = []
    for x in str(a.get("to") or "").split(","):
        x = x.strip()
        if not x:
            continue
        if x.lower() in ("me", "myself", "user", "the user", "owner", "default"):
            x = me
        if x and "@" not in x:
            raise ValueError(f"{x!r} is not an email address. Leave 'to' empty to email the user.")
        if x and x not in to:
            to.append(x)
    if not to:
        if not me:
            raise ValueError("No recipient: give an address, or set ACC_EMAIL_DEFAULT_TO in .env and restart.")
        to = [me]
    allowed = [x.strip().lower() for x in os.environ.get("ACC_EMAIL_ALLOWED_TO", "").split(",") if x.strip()]
    if me:
        allowed.append(me.lower())          # the owner's own address is always allowed
    if os.environ.get("ACC_EMAIL_ALLOWED_TO", "").strip():
        bad = [t for t in to if t.lower() not in allowed and not any(
            al.startswith("@") and t.lower().endswith(al) for al in allowed)]
        if bad:
            raise ValueError(f"Not allowed to email {', '.join(bad)} (see ACC_EMAIL_ALLOWED_TO)")
    msg = EmailMessage()
    msg["From"] = os.environ.get("ACC_SMTP_FROM") or os.environ.get("ACC_SMTP_USER", "")
    msg["To"] = ", ".join(to)
    msg["Subject"] = a["subject"]
    msg.set_content(a["body"] + f"\n\n— sent by agent '{ctx.agent_name}'")
    port = int(os.environ.get("ACC_SMTP_PORT") or "587")
    cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    with cls(host, port, timeout=30) as s:
        if port != 465:
            s.starttls()
        if os.environ.get("ACC_SMTP_USER"):
            s.login(os.environ["ACC_SMTP_USER"], os.environ.get("ACC_SMTP_PASSWORD", ""))
        s.send_message(msg)
    return f"Email sent to {', '.join(to)}"


def t_list_agents(ctx, a):
    rows = ctx.conn.execute("SELECT name, description, mode, desired_state FROM agents WHERE id<>? ORDER BY name",
                            (ctx.agent_id,)).fetchall()
    return "\n".join(f"- {r['name']}: {r['description'] or '(no description)'} [{r['mode']}, {r['desired_state']}]"
                     for r in rows) or "There are no other agents."


def t_ask_agent(ctx, a):
    rows = ctx.conn.execute("SELECT id, name, mode, desired_state FROM agents").fetchall()
    target = next((r for r in rows if r["name"].lower() == a["agent"].strip().lower() or r["id"] == a["agent"]), None)
    if target is None:
        raise ValueError(f"No agent called {a['agent']!r}. Use list_agents to see who is available.")
    if target["id"] == ctx.agent_id:
        raise ValueError("You can't ask yourself.")
    if target["mode"] == "once":
        raise ValueError(f"{target['name']} is a one-off agent and doesn't take messages.")
    content = f"[Message from agent '{ctx.agent_name}']\n{a['message']}"
    cur = ctx.conn.execute("INSERT INTO inbox(agent_id, ts, kind, content) VALUES (?,?,?,?)",
                           (target["id"], time.time(), "agent", content))
    msg_id = cur.lastrowid
    if target["desired_state"] != "running":
        # The control center's supervisor starts agents marked as running within a couple of seconds.
        ctx.conn.execute("UPDATE agents SET desired_state='running' WHERE id=?", (target["id"],))
    deadline = time.time() + 600
    while time.time() < deadline:
        ctx.check_stop()
        r = ctx.conn.execute("SELECT status, response FROM inbox WHERE id=?", (msg_id,)).fetchone()
        if r is None:
            raise ValueError(f"{target['name']} was deleted before answering.")
        if r["status"] in ("done", "error"):
            prefix = "" if r["status"] == "done" else "(the other agent hit an error) "
            return f"{target['name']} replied: {prefix}{r['response'] or '(no text reply)'}"
        time.sleep(1)
    return f"{target['name']} did not answer within 10 minutes; its reply will appear in its chat later."


IMPLEMENTATIONS = {
    "current_time": t_current_time, "fetch_url": t_fetch_url, "http_request": t_http_request,
    "web_search": t_web_search, "wikipedia": t_wikipedia, "weather": t_weather, "calculator": t_calculator,
    "list_files": t_list_files, "read_file": t_read_file, "write_file": t_write_file, "delete_file": t_delete_file,
    "remember": t_remember, "recall": t_recall, "forget": t_forget, "run_python": t_run_python,
    "send_email": t_send_email, "list_agents": t_list_agents, "ask_agent": t_ask_agent,
}
assert set(IMPLEMENTATIONS) == BUILTIN_FUNCTION_NAMES


class ToolContext:
    def __init__(self, conn, agent_id: str, agent_name: str, workspace: Path, check_stop):
        self.conn, self.agent_id, self.agent_name, self.workspace = conn, agent_id, agent_name, workspace
        self.check_stop = check_stop

    def safe_path(self, rel: str) -> Path:
        base = self.workspace.resolve()
        target = (base / rel).resolve()
        if not target.is_relative_to(base) or target == base:
            raise ValueError("Path must be a file inside your workspace")
        return target


# --------------------------------------------------------------------------- custom webhook tools

def custom_tool_schema(t: dict) -> dict:
    props, required = {}, []
    for p in t.get("params", []):
        if not p.get("name"):
            continue
        props[p["name"]] = {"type": p.get("type", "string"), "description": p.get("description", "")}
        if p.get("required"):
            required.append(p["name"])
    return {"name": t["name"], "description": t.get("description") or f"Call the {t['name']} webhook",
            "parameters": {"type": "object", "properties": props, "required": required}}


def run_custom_tool(t: dict, args: dict) -> str:
    headers = {}
    for line in (t.get("headers") or "").splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()
    if t.get("method", "POST") == "GET":
        status, _, body = http_call(t["url"], "GET", query=args, headers=headers, public_only=False)
    else:
        status, _, body = http_call(t["url"], t.get("method", "POST"), body=args, headers=headers, public_only=False)
    return _clip(f"HTTP {status}\n{body}")


def build(agent: dict):
    """Return (OpenAI tool list, {custom tool name: definition})."""
    defs = []
    for key in agent["tools"]:
        defs.extend(CATALOG_BY_KEY[key]["functions"] if key in CATALOG_BY_KEY else [])
    custom = {t["name"]: t for t in agent["custom_tools"] if t.get("name") and t.get("url")}
    defs.extend(custom_tool_schema(t) for t in custom.values())
    return [{"type": "function", "function": d} for d in defs], custom


def execute(ctx: ToolContext, name: str, args: dict, custom: dict, allowed: set) -> str:
    if name not in allowed:
        raise ValueError(f"Tool {name!r} is not enabled for this agent")
    if name in custom:
        return run_custom_tool(custom[name], args)
    return IMPLEMENTATIONS[name](ctx, args)
