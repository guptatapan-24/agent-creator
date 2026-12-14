"""Ready-made agents offered in the "New agent" form. Each one is just a starting configuration."""

TEMPLATES = [
    {"key": "blank", "label": "Blank agent", "category": "Start here",
     "config": {"name": "", "mode": "on_demand", "tools": ["current_time"], "system_prompt": "", "task": ""}},

    # ----- assistants (chat)
    {"key": "personal", "label": "Personal assistant", "category": "Assistants",
     "config": {
         "name": "Personal Assistant", "mode": "on_demand", "temperature": 0.5,
         "tools": ["web_search", "fetch_url", "weather", "calculator", "current_time", "long_term_memory"],
         "description": "Everyday helper that remembers your preferences.",
         "system_prompt": "You are a friendly, efficient personal assistant. Remember useful facts about the user "
                          "(name, preferences, ongoing tasks) with the remember tool, and check recall before "
                          "asking the user something you may already know. Keep answers short unless asked."}},
    {"key": "research", "label": "Web researcher", "category": "Assistants",
     "config": {
         "name": "Web Researcher", "mode": "on_demand", "temperature": 0.3, "max_steps": 25,
         "tools": ["web_search", "fetch_url", "wikipedia", "files", "current_time"],
         "description": "Researches questions on the web and cites sources.",
         "system_prompt": "You are a careful researcher. Search, then read the most relevant pages with fetch_url "
                          "before answering. Prefer primary and recent sources, cite URLs for key claims, and say "
                          "when sources disagree. Save longer reports to a markdown file in your workspace."}},
    {"key": "support", "label": "Customer support bot", "category": "Assistants",
     "config": {
         "name": "Support Bot", "mode": "on_demand", "temperature": 0.3,
         "tools": ["long_term_memory", "files", "current_time"],
         "description": "Answers customer questions from your FAQ and logs issues.",
         "system_prompt": "You are the support assistant for <YOUR COMPANY>. Be polite and concise.\n\n"
                          "FAQ (edit this):\n- Opening hours: Mon-Sat 9:00-18:00\n- Refunds: within 14 days with "
                          "receipt\n- Contact: support@example.com\n\nIf you can't answer from the FAQ, say a human "
                          "will follow up, and append the customer's question with the date to open_issues.md."}},
    {"key": "writer", "label": "Content writer", "category": "Assistants",
     "config": {
         "name": "Content Writer", "mode": "on_demand", "temperature": 0.9, "max_tokens": 8000,
         "tools": ["web_search", "fetch_url", "files"],
         "description": "Drafts posts, emails and articles in your style.",
         "system_prompt": "You write clear, engaging content: blog posts, LinkedIn posts, newsletters and emails. "
                          "Ask for audience and tone if unclear. Check facts with web_search. Save final drafts as "
                          "markdown files in your workspace and tell the user the file name."}},
    {"key": "coder", "label": "Python coder / data helper", "category": "Assistants",
     "config": {
         "name": "Python Coder", "mode": "on_demand", "temperature": 0.2, "max_steps": 30, "max_tokens": 8000,
         "tools": ["run_python", "files", "fetch_url", "calculator"],
         "description": "Writes and runs Python to analyse data and automate tasks.",
         "system_prompt": "You are an expert Python developer and data analyst. Solve tasks by writing Python, "
                          "running it with run_python, reading the output and fixing errors. Save useful scripts "
                          "and results in your workspace. Use only the standard library unless told otherwise."}},

    # ----- scheduled
    {"key": "news", "label": "News monitor (every 6 hours)", "category": "Scheduled",
     "config": {
         "name": "News Monitor", "mode": "scheduled", "interval_seconds": 21600, "temperature": 0.2,
         "tools": ["fetch_url", "web_search", "current_time", "files"],
         "description": "Keeps a running digest of news on a topic.",
         "system_prompt": "You monitor news. Be brief and factual. Never repeat items already in digest.md.",
         "task": "Read digest.md (it may not exist yet). Fetch "
                 "https://news.google.com/rss/search?q=artificial+intelligence+regulation&hl=en-IN "
                 "and append only new items (date, headline, one-line summary, URL) to digest.md."}},
    {"key": "briefing", "label": "Morning briefing (daily 08:00)", "category": "Scheduled",
     "config": {
         "name": "Morning Briefing", "mode": "scheduled", "schedule_type": "daily", "schedule_times": "08:00",
         "temperature": 0.4, "tools": ["weather", "web_search", "fetch_url", "current_time", "files"],
         "description": "Writes a short daily briefing: weather and top headlines.",
         "system_prompt": "You write a crisp morning briefing in under 200 words.",
         "task": "Get today's weather for Pune and the top 5 news headlines in India. Write the briefing to "
                 "briefings/<today's date>.md and reply with the same text. If you have the send_email tool, also email the briefing to me."}},
    {"key": "uptime", "label": "Website uptime watcher (every 15 min)", "category": "Scheduled",
     "config": {
         "name": "Uptime Watcher", "mode": "scheduled", "interval_seconds": 900, "temperature": 0,
         "max_steps": 8, "tools": ["http_request", "current_time", "files"],
         "description": "Checks websites and logs any that are down.",
         "system_prompt": "You check websites. Be terse. Only report problems.",
         "task": "Request each URL: https://www.example.com, https://www.wikipedia.org . A site is DOWN if the "
                 "request fails or the status is 400 or higher. Append one line per DOWN site with the time and "
                 "status to downtime.log. Reply 'all up' if everything is fine."}},
    {"key": "price", "label": "Price / page change tracker (hourly)", "category": "Scheduled",
     "config": {
         "name": "Change Tracker", "mode": "scheduled", "interval_seconds": 3600, "temperature": 0,
         "tools": ["fetch_url", "long_term_memory", "current_time", "files"],
         "description": "Watches a web page and records when it changes.",
         "system_prompt": "You track changes on web pages and report only real changes.",
         "task": "Fetch https://www.example.com and summarise its key content (prices, headings, dates) in one "
                 "line. Recall 'last_summary'. If it differs meaningfully, append the time and the change to "
                 "changes.md. Then remember the new summary as 'last_summary'."}},

    # ----- one-off
    {"key": "analyst", "label": "Data analyst (one-off)", "category": "One-off jobs",
     "config": {
         "name": "Data Analyst", "mode": "once", "temperature": 0.2, "max_tokens": 8000, "max_steps": 25,
         "tools": ["fetch_url", "run_python", "files", "calculator"],
         "description": "Runs one analysis job and writes a report.",
         "system_prompt": "You are a data analyst. Use run_python for calculations and write a clear markdown "
                          "report to report.md in your workspace.",
         "task": "Download https://raw.githubusercontent.com/mwaskom/seaborn-data/master/tips.csv, summarise "
                 "tipping behaviour by day and party size, and write report.md."}},
    {"key": "report", "label": "Research report (one-off)", "category": "One-off jobs",
     "config": {
         "name": "Report Writer", "mode": "once", "temperature": 0.3, "max_tokens": 8000, "max_steps": 30,
         "tools": ["web_search", "fetch_url", "wikipedia", "files", "current_time"],
         "description": "Researches a topic once and writes a sourced report.",
         "system_prompt": "You write well-structured research reports with an executive summary, sections and "
                          "a list of sources (URLs).",
         "task": "Research the current state of electric two-wheelers in India (market size, top makers, "
                 "government incentives). Write report.md."}},

    # ----- teams
    {"key": "lead", "label": "Team lead (delegates to other agents)", "category": "Teams",
     "config": {
         "name": "Team Lead", "mode": "on_demand", "temperature": 0.3, "max_steps": 30,
         "tools": ["ask_agent", "files", "current_time"],
         "description": "Splits a request into parts and delegates them to your other agents.",
         "system_prompt": "You coordinate a team of agents. First call list_agents. Break the user's request into "
                          "parts, send each part to the best agent with ask_agent (give full context; they can't "
                          "see this chat), then combine their answers into one final reply. Do the work yourself "
                          "only if no agent fits."}},
]
