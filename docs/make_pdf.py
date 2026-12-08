from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, PageBreak

D = Path(__file__).parent
ss = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=colors.HexColor("#1d3557"))
H2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=colors.HexColor("#1d3557"))
B = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10, leading=14)
S = ParagraphStyle("s", parent=B, fontSize=8.5, leading=11)
story = []


def h1(t):
    story.append(Paragraph(t, H1))


def h2(t):
    story.append(Paragraph(t, H2))


def p(t):
    story.append(Paragraph(t, B))
    story.append(Spacer(1, 4))


def bullets(items):
    for i in items:
        story.append(Paragraph("&bull; " + i, B))
    story.append(Spacer(1, 6))


def table(rows, widths):
    t = Table([[Paragraph(str(c), S) for c in r] for r in rows], colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dde6f3")), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(t)
    story.append(Spacer(1, 8))


story.append(Paragraph("Freight Hold Assistant", ParagraphStyle("t", parent=H1, fontSize=24, leading=28)))
p("Capstone 2: Why is my container held? Explanation of the design architecture and the methods used")
p("Selat Bestari Logistics Sdn Bhd (fictional freight forwarder, Port Klang). All data is fictional and handled as real personal data.")

h1("1. The problem in one page")
p("Customers ask on Telegram, and sales staff ask internally: <b>why is my container held, delayed or not shipped?</b> and <b>why was I charged demurrage and detention (D&amp;D), and whose fault is it?</b> Today an operations executive opens six places one by one: the legacy job system, the customs portal, permit status, the shipping line emails, scanned documents and an Excel tracker. They answer from memory of the procedures. It takes 30 to 60 minutes and the answers are inconsistent.")
p("The legacy system only stores a status code (HLD, REL, CLS). It never stores <i>why</i>. The reason is spread across emails, scanned PDFs, a free-text tracker column and two SAP-style table downloads. So the core job of the system is: <b>collect the scattered evidence per shipment, decide the most likely cause with rules, do the D&amp;D maths in code, find the right company procedure, and let an AI write a polite draft that a person approves.</b>")

h1("2. Architecture")
story.append(Image(str(D / "architecture.png"), width=17 * cm, height=10.4 * cm))
p("The green dashed boundary is the company (Malaysia). Real personal data only exists inside it. The red arrows are the only things that leave: a masked JSON payload to the cloud model, and the approved reply to Telegram.")
h2("2.1 Layers")
table([
    ["Layer", "Files", "What it does"],
    ["Ingestion", "ingest.py", "Reads every export file, fixes the messy formats, links everything by job / B/L / container number into app.db"],
    ["Documents", "ocr.py, docs.py", "Text PDF or local OCR per page, rotation, bundle splitting, document type, field extraction, mismatch check"],
    ["Privacy gateway", "privacy.py", "Masks personal data into tokens before anything is stored, indexed, logged or sent. Keeps the token-to-real map in vault.db"],
    ["Reasoning (no AI)", "evidence.py, dd.py", "Cause, party, timeline, conflicts, missing evidence; D&amp;D days, amounts and split by cause"],
    ["Retrieval", "rag.py", "Index of current procedures and masked closed cases; hybrid vector + keyword search with citations"],
    ["AI harness", "llm.py, prompts/", "Leak check, cache, retries, circuit breaker, JSON output, validation, tracing, prompt versions"],
    ["Agent", "agent.py, bot.py", "Telegram intake, identity and safety checks, draft or manual hand-over, worker queue"],
    ["Staff app", "app.py, chatbot.py, templates/", "Sign-in, roles, tickets, approval, shipment lookup, chatbot, admin, audit"],
    ["Notifications", "reminders.py", "One email per overdue draft, survives restart"],
], [3 * cm, 3.6 * cm, 10.4 * cm])
h2("2.2 Why this shape")
bullets([
    "<b>Flat and direct.</b> One file per job, plain functions, SQLite. Easy to explain line by line in the live demo.",
    "<b>Code decides, AI writes.</b> The brief forbids invented reasons and requires D&amp;D maths in code. So the cause and the numbers come from deterministic rules that point to sources. The model only turns those facts into a friendly reply in English or Malay.",
    "<b>Privacy first.</b> Masking happens at ingestion, so even our own database, index and logs hold tokens, not names. The model can only see what already passed the gateway, and the gateway checks again before each call.",
    "<b>Human in the loop by construction.</b> The model has no tools and cannot send. Only the approve endpoint can send, only once, and only for a ticket in the right state.",
])

h1("3. Methods")
h2("3.1 Cleaning the legacy exports")
table([
    ["Problem in the file", "Method"],
    ["Job list: repeated page headers, subtotals, fixed width, cut-off names", "Only lines starting with IM26/EX26 are read; a regex takes job, type, 22-char customer, B/L, vessel, date, status. Customer name matched to the party master by prefix"],
    ["Charges: 1.320,00 and 830,00- (comma decimal, trailing minus), TOTAL rows", "num() swaps the separators and turns a trailing minus into a negative; non-job rows skipped"],
    ["Dates: 25.06.2026, 19.06.26, 16/06/2026, 16-Aug, 23/06, Excel dates", "d() tries each format, adds year 2026 when missing"],
    ["Containers: HRDU 519352 2, TZWU-8129542, fqvu6135324", "Regex 4 letters + 6 digits + check digit, upper-cased, separators removed"],
    ["SE16 tables: title lines, tab separated, technical names", "Skip to the first tab line, then csv DictReader"],
    ["Ops tracker: 5 sheets, different headers, title rows, mixed case, Malay", "Find the header row per sheet, map columns by name (job/JOB NO./Job No...), normalise job numbers"],
    ["Emails: cp1252, forwarded mails, signatures", "email package, charset fallback to cp1252, whole body masked"],
], [6.5 * cm, 10.5 * cm])
h2("3.2 Linking records")
p("Job number is the key. B/L numbers map to jobs through the job list, container numbers through the container list. Emails are linked by job number, else B/L, else container. A cross-check catches typing errors: if an email names job X but its container numbers belong to job Y, the link is dropped and shown to staff as a conflict (about 20 such emails exist). Vessel delay notices are linked by vessel name and date; terminal congestion advisories are linked to import boxes that were inside that terminal on that date. Documents are linked by B/L, container, permit number (through the permit table), job number in the file name, or the invoice reference via the packing list; pages of one scanned bundle share the job.")
h2("3.3 Reading PDFs and scans")
bullets([
    "A page with more than 40 characters of embedded text is read directly (PyMuPDF).",
    "Otherwise the page is rendered at 200 dpi and read by RapidOCR (ONNX model, runs locally). If the result is not confident or not mostly horizontal, the page is tried at 90, 270 and 180 degrees and the best score (confidence x text length) wins. Results are cached.",
    "<b>Bundles</b>: each page gets a type from its header words (OCR-tolerant patterns: BILLOFLAD, C.M.ERCIALINVOICE, FORMK1/KI ...). A new type header starts a new document part.",
    "<b>ID cards</b> (MyKad / Kad Pengenalan / Warganegara) are detected and their text is discarded immediately. They are never stored, indexed or sent.",
    "Fields: B/L, containers, the Malaysian party name, gross weight, packages, quantity, invoice reference, permit status.",
])
h2("3.4 Mismatch detection (SOP-IMP-07 v3)")
p("For each job the B/L, invoice, packing list and K1/K2 are compared. Rules come from section 2.2 of the procedure: a weight difference within 1% or a punctuation difference in a company name is <b>not</b> a mismatch. Names are compared after normalising (case, spaces, punctuation, Sdn Bhd). A name that is the other plus extra words (Suria Mesra <b>Industries</b> Sdn Bhd) is a real mismatch; a name that is 85%+ similar or cut at the front is likely an OCR error and is shown as 'check the scan'. Single-digit slips in OCR weights are treated the same way. Very poor scans are reported as unreadable instead of silently matching.")
h2("3.5 Cause engine (rules, no AI)")
p("Every piece of evidence becomes a row: cause, source, reference, date, weight. Causes are a fixed list from the procedures (HS query, valuation, examination, permit, duty, D/O freight unpaid, document mismatch, vessel delay, congestion, haulier, consignee not ready, missed cut-off, VGM, K2 query, export permit, rolled, empty shortage). Each cause has English and Malay keyword patterns and a responsible party taken from POL-01 and the SOPs.")
table([
    ["Source", "Weight", "Reason"],
    ["Customs (SMK)", "4", "Authority; states the reason directly"],
    ["SE16 permit table PND / approved after arrival", "4", "System field"],
    ["Carrier, terminal, depot, haulier, staff email about this job", "3", "First-hand"],
    ["Document (mismatch found, permit status PENDING, D/O hold notice)", "3", "Primary evidence"],
    ["Customer saying their own warehouse is full", "3", "They are the source"],
    ["Ops tracker remark", "2", "Often vague or wrong"],
    ["Vessel-wide notice / terminal advisory (not job-specific)", "2", "Broadcast, may not apply"],
    ["ETA vs actual discharge gap", "1", "Supporting fact"],
], [8 * cm, 1.6 * cm, 7.4 * cm])
p("The cause with the highest total wins if it reaches 3 (or 2 from a single authoritative source with no competitor). Otherwise the answer is <b>'not enough evidence'</b>. A 'missed cut-off' outcome notice is pushed behind a specific reason (VGM, permit, rolled). A tracker remark that nothing else supports is shown as a conflict. Emails that were dropped by the cross-check are listed as ignored.")
h2("3.6 D&amp;D calculation and split (TAR-01 v3, POL-01 v2)")
bullets([
    "Import: combined free time from the day of discharge to empty return. Export: detention from empty pick-up to laden gate-in.",
    "Chargeable days = (end date - start date) - free days. Boxes not yet returned are counted to today (20/11/2026) and marked 'still running'.",
    "Tier 1 rate for the first N days, tier 2 after that, per container size, from REF_carrier_free_time_and_tariff.csv.",
    "Split (POL-01 s.2): each hold has a window from its first evidence to its end (customs release, D/O release email, a date in the email, or gate-out). Days caused = min(remaining chargeable days, hold days), holds in date order. Amount = total x days caused / chargeable days. Left-over days are labelled 'not determined', never blamed on a guess.",
    "Checked against two independent sources: billed DEM/DET lines (58/58 jobs equal) and carrier D&amp;D invoice emails (39/39 equal).",
])
h2("3.7 Retrieval-augmented generation")
bullets([
    "Only 'Current' rows of PROCEDURE_REGISTER.csv are indexed; superseded files never enter the index. Each numbered section is one chunk, with its page number and the document title prepended.",
    "Closed cases are masked first, then indexed as one chunk each, tagged 'history only', with flags for incomplete records and bad practice ('Supervisor note: do not repeat').",
    "Embeddings: paraphrase-multilingual-MiniLM-L12-v2 running locally (English and Malay). Keyword: BM25 written in plain Python. Hybrid: reciprocal rank fusion of both lists, with a similarity floor that produces 'No matching procedure or case'.",
    "For drafts, the SOP code is already known from the cause engine, so its 'What to tell the customer' and 'Documents required' sections are added directly.",
    "Citations carry document, version, section and page and link to /doc/procedure/FILE#page=N, which the browser PDF viewer opens at that page.",
])
h2("3.8 Privacy gateway")
p("Tokens replace values: [PERSON_12], [PHONE_3], [EMAIL_5], [IC_2], [ACCT_1], [ADDR_4], [PLATE_1], and customers become [CUST_P1002]. Detection uses (a) structured fields from the party master, (b) regexes for NRIC, passport, email, phone, accounts, plates, addresses, (c) a name dictionary built from the party master, email headers, tracker and contact list, (d) name patterns (bin/binti/a/l/a/p) and cue words (Dear, Attn, Contact, Signed, Driver, officer, pls call), with extra handling for OCR text where words are glued together. Before every model call and every embedding, a leak check looks for regex hits and for every real value stored in the vault; any hit blocks the call.")
h2("3.9 Agent: from Telegram message to reply")
table([
    ["Step", "Check", "If it fails"],
    ["1", "Chat linked to a customer by an admin", "Manual, no details (POL-02 1.2)"],
    ["2", "Message tries to instruct the system", "Manual (POL-02 5.1)"],
    ["3", "Asks for personal data / money dispute / waiver / legal threat", "Manual"],
    ["4", "More than 8 messages a minute from the chat", "Manual (rate limit), kept"],
    ["5", "Job, B/L or container found in the text", "Manual, lists the customer's open jobs for staff"],
    ["6", "Shipment belongs to the linked customer", "Manual, no details"],
    ["7", "Evidence supports a cause", "Manual with what is missing"],
    ["8", "Model draft passes validation", "Retry, then template draft from code"],
], [1.2 * cm, 9 * cm, 6.8 * cm])
p("Drafts wait in 'Pending review'. On approval the server checks the reply has no other people's tokens, unmasks only the customer's own company name, sends once, and stores who approved, when, and a diff of the edits.")
h2("3.10 Load, reliability and degradation")
p("Telegram update ids are unique keys, so a message is never stored twice and never lost (the offset moves only after the insert). A SQLite table is the work queue; a conditional update lets only one worker claim a ticket. Sending is guarded the same way. Model calls have a 30 s timeout, 3 retries with backoff, a result cache and a circuit breaker; when the model is unavailable the template draft and the source list keep the system useful. Load test: 60 messages in 1.4 s produced 60 tickets, 0 duplicates.")
h2("3.11 Roles and security")
p("Operations executives see their own and unassigned tickets; supervisors see all, approve and reassign; admins manage users, chat links and procedures but cannot approve or open tickets. Every route checks the role on the server, every POST needs a CSRF token, passwords are hashed, logins are rate limited, PDFs are served only from fixed folders, uploads are checked by magic bytes, and every important action is in the audit log.")

h1("4. Results")
table([
    ["Measure", "Result"],
    ["Primary cause on 38 hand-labelled test jobs (15 hard)", "38/38"],
    ["Responsible party", "38/38"],
    ["Invented a cause when evidence was missing", "0 of 6"],
    ["D&amp;D vs billed lines / carrier invoices", "58/58 / 39/39"],
    ["Mismatch recall / precision", "4/5 / 4/6"],
    ["Message routing (draft vs manual)", "15/15"],
    ["Retrieval top-3: hybrid vs keyword", "81% vs 71%"],
    ["Privacy leaks in 1709 stored texts and model calls", "0"],
    ["Role and security direct-request tests", "9/9"],
], [11 * cm, 6 * cm])
p("Caveat: the test set was labelled after the rules were written, so the numbers are optimistic; the live demo with unseen questions is the fair test. Draft quality with the cloud model is measured once the API key is configured.")

h1("5. What is AI, what is code, what is human")
table([
    ["Task", "Done by", "Why"],
    ["Cleaning, linking, masking, cause, D&amp;D", "Plain code", "Must be exact, repeatable and traceable to a source"],
    ["OCR of scans, embeddings", "Local ML models", "Needs ML; data contains ID cards so it must stay local"],
    ["Writing the reply in the customer's language; chatbot summaries", "Cloud LLM on masked data", "Language quality; nothing it sees identifies a person"],
    ["Deciding and sending", "A staff member", "Policy POL-02 2.1, accountability, the model can be wrong"],
], [6 * cm, 4 * cm, 7 * cm])

h1("6. Limits and next steps")
bullets([
    "Cause rules are keyword based: new wording can be missed. Next: a small local classifier for unknown emails, rules stay as the check.",
    "Poor scans still lose fields; the system says so instead of guessing.",
    "A completely new name with no cue word could slip past masking; the pre-call check limits but does not remove this risk.",
    "Vault encryption at rest, HTTPS and 2FA are designed, not built.",
    "Biggest real improvement is outside the code: record the hold reason as a structured field with dates in the job system, and put the job number in every email subject.",
])
SimpleDocTemplate(str(D / "explanation.pdf"), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=1.8 * cm, title="Freight Hold Assistant - explanation").build(story)
print("ok")
