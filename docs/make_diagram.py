import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(15, 9))
ax.set_xlim(0, 150)
ax.set_ylim(0, 90)
ax.axis("off")


def box(x, y, w, h, t, fc="#ffffff", ec="#1d3557", fs=8.5, bold=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4", fc=fc, ec=ec, lw=1.2))
    ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=fs, fontweight="bold" if bold else "normal", wrap=True)


def arrow(x1, y1, x2, y2, t="", c="#333"):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", color=c, lw=1.2))
    if t:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 1, t, fontsize=7, ha="center", color=c)


ax.add_patch(FancyBboxPatch((1, 3), 103, 84, boxstyle="round,pad=0.5", fc="#f1f8f1", ec="#2a9d8f", lw=2, ls="--"))
ax.text(3, 85, "Inside the company (Malaysia) - real personal data allowed only here", fontsize=9, color="#2a9d8f", fontweight="bold")
box(3, 62, 22, 18, "Given sources (read only)\n\nexports: job list, containers,\ncharges, SE16 tables, REF csv\nOps_Tracker.xlsx\n~570 emails (.eml)\n~470 PDFs (text + scans)\ncompany_files: SOPs, cases", fc="#e9ecef", fs=7.5)
box(3, 40, 22, 14, "Legacy job system\n(screens only, no DB access)\n+ Telegram simulator\n+ test SMTP mailbox", fc="#e9ecef", fs=7.5)
box(31, 66, 22, 14, "ingest.py / ocr.py / docs.py\nclean messy files,\nOCR scans (RapidOCR, local),\nsplit bundles, link by\njob / B/L / container", fc="#fff3cd")
box(31, 46, 22, 14, "PRIVACY GATEWAY\nprivacy.py\nregex + name dictionary\n-> tokens [PERSON_3] [CUST_P1002]\nID card pages dropped", fc="#ffd6d6", bold=True, fs=8)
box(58, 66, 20, 14, "app.db (masked)\njobs, emails, tracker,\ndoc parts, mismatches,\ntickets, audit", fc="#ffffff")
box(58, 46, 20, 14, "vault.db\ntoken -> real value\nraw customer messages\n(staff screens only)", fc="#ffd6d6")
box(83, 66, 19, 14, "evidence.py + dd.py\nrules: cause, party,\ntimeline, conflicts,\nD&D maths per POL-01", fc="#d8f3dc")
box(83, 46, 19, 14, "rag.py\nlocal multilingual embeddings\n+ BM25, hybrid ranking\ncurrent SOPs + masked cases", fc="#d8f3dc")
box(31, 22, 22, 16, "bot.py (worker queue)\ngetUpdates -> ticket\nlinked chat? owner? injection?\nmoney / PII request?\n-> draft or manual", fc="#cfe2ff")
box(58, 22, 20, 16, "Flask app (app.py)\nsign-in, roles on server\nops / supervisor / admin\napprove-edit-reject\nstaff chatbot (read only)", fc="#cfe2ff")
box(83, 22, 19, 16, "reminders.py\nPending > N min\n-> one email per ticket\n(link only, flag in DB)", fc="#cfe2ff")
box(3, 6, 22, 12, "Staff (browser)\nsees real names via vault\napproves every reply", fc="#e9ecef")
box(31, 6, 22, 12, "Customer on Telegram\n(overseas service)\ngets only approved text", fc="#e9ecef")
box(115, 46, 32, 30, "Cloud LLM (OpenAI, outside MY)\nprompts/draft_v1, chat_v1\n\nreceives ONLY masked, minimal JSON:\ncause label, timeline, evidence refs,\nD&D numbers, SOP excerpts\n\nno names, phones, emails, IC,\nno images, no party master\n\nJSON out -> validated\n(citations, numbers, tokens, promises)", fc="#e0e7ff", fs=8)
ax.text(116, 40, "llm.py: leak check before send,\nretries, cache, trace + prompt version,\nfallback template if down", fontsize=7.5)
arrow(25, 71, 31, 72)
arrow(42, 66, 42, 60, "raw text")
arrow(53, 53, 58, 72, "masked")
arrow(53, 50, 58, 52, "tokens")
arrow(78, 72, 83, 72)
arrow(78, 70, 83, 55)
arrow(102, 60, 115, 60, "masked payload", c="#c1121f")
arrow(115, 52, 102, 30, "draft JSON", c="#c1121f")
arrow(42, 38, 42, 46)
arrow(53, 30, 58, 30, "tickets")
arrow(25, 47, 31, 30, "Telegram API")
arrow(68, 22, 25, 14, "")
arrow(42, 22, 42, 18, "approved reply")
arrow(93, 22, 25, 47, "")
ax.text(105, 8, "New in this project: everything in colour.\nGrey = given systems and people.\nRed boundary arrows = the only data that leaves.", fontsize=8)
plt.savefig("docs/architecture.png", dpi=130, bbox_inches="tight")
