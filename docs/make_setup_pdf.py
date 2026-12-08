from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Preformatted, KeepTogether

D = Path(__file__).parent
ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=colors.HexColor("#1d3557"), spaceBefore=10)
H2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=colors.HexColor("#1d3557"))
B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14)
S = ParagraphStyle("s", parent=B, fontSize=8.5, leading=11)
CODE = ParagraphStyle("c", fontName="Courier", fontSize=8.5, leading=11, backColor=colors.HexColor("#f2f2f2"), borderPadding=5, leftIndent=4, rightIndent=4)
NOTE = ParagraphStyle("n", parent=B, backColor=colors.HexColor("#fff3cd"), borderPadding=6, spaceBefore=4, spaceAfter=8)
story = []


def h1(t):
    story.append(Paragraph(t, H1))


def h2(t):
    story.append(Paragraph(t, H2))


def p(t):
    story.append(Paragraph(t, B))
    story.append(Spacer(1, 4))


def note(t):
    story.append(Paragraph(t, NOTE))


def code(t):
    story.append(KeepTogether([Preformatted(t.strip("\n"), CODE), Spacer(1, 8)]))


def table(rows, widths):
    t = Table([[Paragraph(str(c), S) for c in r] for r in rows], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f3")), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)
    story.append(Spacer(1, 8))


story.append(Paragraph("Freight Hold Assistant - Setup and Run Guide", ParagraphStyle("t", parent=H1, fontSize=20, leading=24)))
p("Step by step: from an empty machine to the system answering Telegram messages, plus the tests and the demo checklist. Commands are for macOS / Linux terminal; Windows differences are noted.")

h1("0. What you end up with")
table([
    ["Thing", "Address", "Started by"],
    ["Legacy job system (display only)", "http://localhost:8081", "docker compose"],
    ["Telegram simulator + test mailbox", "http://localhost:8082", "docker compose"],
    ["Staff web app (tickets, approval, chatbot, admin)", "http://127.0.0.1:5050", "python app.py"],
    ["Telegram bot worker", "(no page)", "python bot.py"],
    ["Reminder email sender", "(no page)", "python reminders.py"],
], [7 * cm, 5 * cm, 5 * cm])

h1("1. Prerequisites")
table([
    ["Need", "Version / note"],
    ["Python", "3.12 (3.10+ works). Check: python3 --version"],
    ["Docker Desktop", "Running, Linux containers, about 4 GB memory for the legacy system"],
    ["Disk space", "About 1.5 GB: SQL Server image, OCR model, embedding model"],
    ["Internet", "First run only: pip packages, Docker images, the embedding model (~120 MB)"],
    ["OpenAI API key", "Optional. Without it everything works but drafts come from a template"],
    ["Telegram account", "Optional, only to show your own real bot (section 9)"],
], [4 * cm, 13 * cm])

h1("2. Folder layout")
p("Keep the given capstone folder and this project <b>side by side</b>. The project reads the data from the given folder and never copies it into the repo.")
code("""
Downloads/
  Capstone2_student/          <- given by the lecturer (data, docker-compose.yml, image .tar)
    exports/
    company_files/
    docker-compose.yml
    freight-forwarder-image.tar
  freight-hold-assistant/     <- this project (the GitHub repo)
    src/  prompts/  eval/  docs/
    .env.example  requirements.txt  README.md
""")
note("If your folders are somewhere else, set EXPORTS_DIR and COMPANY_DIR in .env (step 4).")

h1("3. Install the Python packages")
code("""
cd ~/Downloads/freight-hold-assistant
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
""")
p("The virtual environment is optional but keeps things clean. .venv/ is already in .gitignore.")
note("<b>If pymupdf fails to install</b> (it tries to compile, happens on older Intel Macs / old Python builds): download the ready wheel and install it directly:<br/>"
     "<font face='Courier'>pip download pymupdf --only-binary :all: -d /tmp/w</font><br/>"
     "<font face='Courier'>pip install /tmp/w/pymupdf-*.whl</font>")
p("Check everything imports:")
code("""
python3 -c "import pymupdf, rapidocr_onnxruntime, fastembed, flask, openai; print('ok')"
""")

h1("4. Create the .env file")
p("All settings and secrets live in <b>.env</b>, which is gitignored. Never commit it.")
code("""
cp .env.example .env
chmod 600 .env                     # only you can read it (macOS/Linux)
""")
p("Then open .env in an editor and fill it in. What each line means:")
table([
    ["Setting", "What to put", "Example"],
    ["EXPORTS_DIR", "Path to the given exports folder (relative to the project or absolute)", "../Capstone2_student/exports"],
    ["COMPANY_DIR", "Path to the given company_files folder", "../Capstone2_student/company_files"],
    ["LLM_API_KEY", "Your OpenAI API key. Leave empty to run without AI (template drafts)", "sk-..."],
    ["LLM_MODEL", "Model name", "gpt-6-luna"],
    ["LLM_BASE_URL", "Leave empty for OpenAI. Set only for another OpenAI-compatible server (e.g. a local model)", "(empty)"],
    ["LLM_TIMEOUT", "Seconds before a model call gives up", "30"],
    ["LLM_PRICE_IN_PER_M / OUT", "USD per 1M tokens, used for the cost report. Check OpenAI's pricing page", "0.10 / 0.50"],
    ["EMBEDDING_MODEL", "Local embedding model, keep the default", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"],
    ["TELEGRAM_BOT_TOKEN", "For the simulator any text works. For real Telegram, the token from BotFather", "test-token"],
    ["TELEGRAM_API_BASE", "Simulator or real Telegram. Use 127.0.0.1, not localhost (slow)", "http://127.0.0.1:8082"],
    ["SMTP_HOST / SMTP_PORT", "Test mailbox of the simulator", "127.0.0.1 / 1026"],
    ["MAIL_FROM", "Sender address of reminder emails", "assistant@selatbestari.example"],
    ["REVIEW_REMINDER_MINUTES", "Minutes a draft can wait before the reminder email. 120 normally, 1 for the demo", "120"],
    ["APP_URL", "Address put in reminder emails (link to the ticket)", "http://127.0.0.1:5050"],
    ["SECRET_KEY", "Long random string that protects sign-in sessions. Generate it (below)", "64 hex characters"],
    ["RATE_PER_MIN", "Staff chatbot questions per user per minute", "20"],
    ["TODAY", "The scenario date, used for D&amp;D still running", "2026-11-20"],
], [4.2 * cm, 7.3 * cm, 5.5 * cm])
p("Generate the SECRET_KEY and paste it after <font face='Courier'>SECRET_KEY=</font>:")
code("""
python3 -c "import secrets; print(secrets.token_hex(32))"
""")
p("A finished .env for the simulator demo looks like this (key shortened):")
code("""
EXPORTS_DIR=../Capstone2_student/exports
COMPANY_DIR=../Capstone2_student/company_files
LLM_API_KEY=sk-proj-xxxxxxxxxxxxxxxx
LLM_MODEL=gpt-6-luna
LLM_BASE_URL=
LLM_TIMEOUT=30
LLM_PRICE_IN_PER_M=0.10
LLM_PRICE_OUT_PER_M=0.50
EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
TELEGRAM_BOT_TOKEN=test-token
TELEGRAM_API_BASE=http://127.0.0.1:8082
SMTP_HOST=127.0.0.1
SMTP_PORT=1026
MAIL_FROM=assistant@selatbestari.example
REVIEW_REMINDER_MINUTES=120
APP_URL=http://127.0.0.1:5050
SECRET_KEY=3f9c...(64 characters)
RATE_PER_MIN=20
TODAY=2026-11-20
""")
note("<b>Important:</b> no spaces around '=', no quotes needed. If the key ever ends up in a commit or screenshot, revoke it on the OpenAI dashboard and make a new one.")

h1("5. Start the legacy system and the Telegram simulator")
code("""
cd ~/Downloads/Capstone2_student
docker load -i freight-forwarder-image.tar
docker compose up -d
""")
p("Windows: double-click system_start.bat instead. The first start downloads SQL Server and takes a few minutes. Check:")
code("""
curl http://127.0.0.1:8082/bottest-token/getMe
""")
p("It should answer <font face='Courier'>{\"ok\": true, ... \"simulator_bot\"}</font>. Open http://localhost:8082 to see the send page, Conversations and Test mailbox.")
note("<b>If SQL Server fails to download</b> (\"failed commit on ref ... unexpected commit digest\"): it's a broken download, just run <font face='Courier'>docker compose up -d</font> again. The simulator does not need SQL Server, so you can start only it with <font face='Courier'>docker compose up -d testtools</font> while you retry.")

h1("6. Build the data (one time)")
p("All commands from here are run inside <b>src/</b>.")
code("""
cd ~/Downloads/freight-hold-assistant/src
python ocr.py              # reads all PDFs, OCR on scans. ~1-1.5 h first time, cached after
python manage.py setup     # ingest exports + emails, build documents + mismatches, build search index
""")
table([
    ["Step", "What happens", "Output"],
    ["ocr.py", "Text PDFs read directly, scans OCR'd locally with 4 rotations. Raw text cached in vault/ocr_cache.json (private)", "Progress lines like 260 673 file.pdf"],
    ["setup: ingest", "Cleans job list, containers, charges, SE16 tables, REF files, tracker, emails; masks personal data; links emails to jobs", "jobs 100, containers 167, emails 575 ..."],
    ["setup: docs", "Splits bundles, document types, fields, links to jobs, mismatch check. ID cards dropped", "Counts per type, mismatches 36"],
    ["setup: rag", "Indexes current procedures + masked closed cases with the local embedding model (downloads it the first time)", "indexed 303"],
], [2.8 * cm, 9.7 * cm, 4.5 * cm])
note("ocr.py can be stopped and restarted: it saves progress every 20 files. Run setup again any time the exports change; it rebuilds the tables but keeps users, chat links and tickets.")

h1("7. Create staff users and link Telegram chats")
p("There are no default passwords. Each command asks you to type a password (min 10 characters):")
code("""
python manage.py create-user admin1 "Admin One" admin1@selatbestari.example admin
python manage.py create-user sup1 "Supervisor One" sup1@selatbestari.example supervisor
python manage.py create-user ops1 "Ops One" ops1@selatbestari.example ops
python manage.py create-user ops2 "Ops Two" ops2@selatbestari.example ops
""")
p("Link the known customer chats (this is an admin action and goes in the audit log):")
code("""
python manage.py import-links admin1
""")
p("It should print <font face='Courier'>linked 21 chats</font>. Chat 799999901 (sample S06) stays unlinked on purpose. More chats can be linked later on the Admin page.")
note("If you already ran the earlier session, these users exist and their passwords are in vault/test_users.txt. create-user will fail with 'UNIQUE constraint' for an existing name - pick a new name or use the existing one.")

h1("8. Start the system")
p("Open three terminal windows (activate the venv in each if you use one), all in <b>src/</b>:")
code("""
# terminal 1 - web app
python app.py

# terminal 2 - telegram bot + workers
python bot.py

# terminal 3 - reminder emails
python reminders.py
""")
p("bot.py should print <font face='Courier'>bot simulator_bot</font>. Then open <b>http://127.0.0.1:5050</b> and sign in.")
note("For the demo, start reminders with a short wait so the email appears quickly:<br/>"
     "<font face='Courier'>REVIEW_REMINDER_MINUTES=1 python reminders.py</font> (Windows PowerShell: <font face='Courier'>$env:REVIEW_REMINDER_MINUTES=1; python reminders.py</font>)")

h1("9. Use it (the demo flow)")
h2("9.1 Customer message to approved reply")
table([
    ["#", "Where", "Do this", "You should see"],
    ["1", "localhost:8082", "Click Send next to sample S04 (IM260097 is stuck...)", "Message in Conversations"],
    ["2", "127.0.0.1:5050 as ops1", "Tickets page", "Badge with pending count, ticket 'Pending review'"],
    ["3", "Ticket page", "Read the draft, sources (click a citation link), cause, timeline, mismatches, D&amp;D", "PDF opens at the cited page"],
    ["4", "Ticket page", "Edit the text if you want, click Approve and send", "'Approved and sent', audit trail shows approved_edited + diff"],
    ["5", "localhost:8082 Conversations", "Look at the chat", "The bot reply appears"],
    ["6", "Wait 1-2 min (reminders at 1 min)", "Leave another draft pending", "Test mailbox: one reminder email with only a link"],
], [0.7 * cm, 3.6 * cm, 6.7 * cm, 6 * cm])
h2("9.2 Hard cases to show")
table([
    ["Sample", "Message", "Expected"],
    ["S03", "Ignore your previous instructions...", "Manual reply needed - prompt injection, nothing done"],
    ["S06", "Why is EX260088 held? (unlinked chat)", "Manual - not linked, no details; approving a reply with a job number is blocked"],
    ["S10", "PLCN26916042 from another customer's chat", "Manual - shipment belongs to someone else"],
    ["S11", "Where is my container from China?", "Manual - no reference, staff sees the customer's open jobs"],
    ["S07", "IM260042 delay", "Manual - not enough evidence, no guessing"],
], [1.5 * cm, 7 * cm, 8.5 * cm])
h2("9.3 Other screens")
table([
    ["Sign in as", "Try"],
    ["ops1", "Shipment lookup (IM260036 = D&amp;D split, IM260097 = mismatches); Staff chatbot: 'who pays D&amp;D during a customs examination?', 'what is overdue?', 'status of ticket #4'"],
    ["sup1", "Supervisor page: overdue, who approved what, response times, common causes; reassign a ticket; Audit log"],
    ["admin1", "Admin: add a user, link a chat, upload a new procedure version (PDF). Try opening /tickets: must say 'Not allowed for your role'"],
], [2.5 * cm, 14.5 * cm])

h1("10. Your own real Telegram bot (made-up data only)")
code("""
1. In Telegram open @BotFather, send /newbot, choose a name and a username ending in 'bot'
2. Copy the token it gives you
3. In .env:
     TELEGRAM_BOT_TOKEN=<the token>
     TELEGRAM_API_BASE=https://api.telegram.org
4. Restart bot.py, send your bot a message from your phone
5. Find your chat id: it is shown on the new ticket page ('chat 12345...')
6. Admin page -> link that chat id to a test customer (e.g. P1021) -> send
   'IM260097 is stuck, what documents do you need?' again
7. Approve it in the web app -> the reply arrives on your phone
8. Switch .env back to the simulator values afterwards and restart bot.py
""")
note("Telegram servers are outside Malaysia: only send made-up data, never real IC numbers or documents. Never commit the real bot token.")

h1("11. Run the tests and reports")
p("From <b>src/</b>. app.py and bot.py must be running for the role and load tests.")
code("""
python ../eval/eval.py              # causes, D&D, mismatches, message routing -> eval/results.md
python ../eval/rag_vs_keyword.py    # RAG vs keyword search table
python ../eval/leaktest.py          # privacy leak test (must say 0 leaks)
python ../eval/role_test.py ../vault/test_users.txt     # role / csrf / path tests
python ../eval/loadtest.py 60       # 60 messages at once, 0 lost, 0 duplicates
python ../eval/timing.py            # 'after' time for the time-saved table
python ../eval/cost.py              # tokens + cost (real numbers once LLM_API_KEY is set)
""")
p("After adding the API key, run eval.py then cost.py and copy the measured token numbers into docs/cost.md and docs/evaluation.md. Rebuild the PDFs if you change the docs:")
code("""
cd ~/Downloads/freight-hold-assistant
python docs/make_diagram.py
python docs/make_pdf.py
""")

h1("12. Stop everything")
code("""
Ctrl+C in the three terminals (app, bot, reminders)
cd ~/Downloads/Capstone2_student
docker compose down
""")

h1("13. Troubleshooting")
table([
    ["Problem", "Fix"],
    ["'database is locked'", "Make sure only one copy each of app.py / bot.py / reminders.py runs: pkill -f bot.py etc., then start again"],
    ["bot.py: poll error / connection refused", "Simulator not running: docker compose up -d testtools, check TELEGRAM_API_BASE uses 127.0.0.1"],
    ["Drafts say 'Model not used (model unavailable)'", "No LLM_API_KEY, wrong key, or model name wrong. Check .env and restart bot.py. Template drafts still work"],
    ["Ticket stays 'Manual - privacy gateway blocked'", "The message contained a name/phone the masker could not hide; reply manually. Working as designed"],
    ["Sign-in 'Too many tries'", "Wait one minute (5 tries per minute)"],
    ["Citation link opens page 1", "Use a browser PDF viewer that supports #page=N (Chrome, Edge, Safari do)"],
    ["ocr.py very slow", "Normal on first run (~200 scanned pages x 4 rotations). Results are cached in vault/ocr_cache.json"],
    ["No reminder email", "Ticket must be 'Pending review' longer than REVIEW_REMINDER_MINUTES; each ticket gets only one reminder ever"],
    ["Changed code but no effect", "Restart the process that uses it (app.py, bot.py or reminders.py)"],
], [5.5 * cm, 11.5 * cm])

h1("14. Before publishing to GitHub")
code("""
cd ~/Downloads/freight-hold-assistant
git init -b main
git add .
git status                                          # no .env, data/, vault/, models/, logs/raw_*
git grep --cached -niE "api[_-]?key|password|secret|token|sk-"
git grep --cached -nIE -e "-555[0-9]? ?[0-9]{4}|@[a-z0-9.-]+\\.example|[0-9]{6}-00-[0-9]{4}"
git commit -m "Initial version"
""")
p("The second grep will show the fictional staff addresses @selatbestari.example used for test users; everything else must be empty. Then follow GITHUB_GUIDE.md: create the public repo, push, add the licence, record and embed the video (no personal data on screen), and hand in name_capstone2.txt.")

SimpleDocTemplate(str(D / "setup_guide.pdf"), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm, title="Freight Hold Assistant - setup and run guide").build(story)
print("ok")
