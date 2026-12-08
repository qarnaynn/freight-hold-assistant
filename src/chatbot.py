import re
from config import REVIEW_REMINDER_MINUTES
from db import con
import evidence
import llm
import privacy as P
import rag

TICKET = re.compile(r"ticket|tiket|overdue|pending|lambat|who is handling|siapa|assigned|my queue|status of #?\d+|#\d+", re.I)
c = con()


def visible(user):
    if user["role"] == "supervisor":
        return "1=1", ()
    if user["role"] == "ops":
        return "(assigned_to=? or assigned_to is null)", (user["id"],)
    return "0=1", ()


def tickets(user, q):
    if user["role"] == "admin":
        return {"answer": "Admins cannot see tickets. Ask a supervisor.", "citations": []}
    w, a = visible(user)
    m = re.search(r"#?(\d{1,6})\b", q)
    names = {r[0]: r[1] for r in c.execute("select id, name from users")}
    if m and re.search(r"ticket|tiket|#", q, re.I):
        t = c.execute(f"select * from tickets where id=? and {w}", (int(m.group(1)), *a)).fetchone()
        if not t:
            return {"answer": f"Ticket #{m.group(1)} not found or not visible to your role.", "citations": []}
        return {"answer": f"Ticket #{t['id']}: status {t['status']}, job {t['job'] or '-'}, handled by {names.get(t['assigned_to'], 'nobody yet')}, received {t['received_at']}" + (f", approved by {names.get(t['approved_by'])} at {t['approved_at']}" if t["approved_by"] else "") + (f". Reason: {t['reason']}" if t["reason"] else "") + ".", "citations": [], "links": [f"/ticket/{t['id']}"]}
    rows = c.execute(f"select * from tickets where {w} and status in ('Pending review','Manual reply needed','Approved','New','Processing') order by id", a).fetchall()
    over = [t for t in rows if t["status"] in ("Pending review", "Manual reply needed") and t["pending_since"] and c.execute("select ? <= datetime('now','localtime',?)", (t["pending_since"], f"-{REVIEW_REMINDER_MINUTES} minutes")).fetchone()[0]]
    if re.search(r"overdue|lambat|late", q, re.I):
        rows = over
        head = f"{len(over)} overdue ticket(s) (waiting over {REVIEW_REMINDER_MINUTES} min)"
    else:
        head = f"{len(rows)} open ticket(s) you can see"
    lines = [f"#{t['id']} {t['status']} job {t['job'] or '-'} - {names.get(t['assigned_to'], 'unassigned')} - since {t['pending_since'] or t['received_at']}" for t in rows[:15]]
    return {"answer": head + (":\n" + "\n".join(lines) if lines else "."), "citations": [], "links": [f"/ticket/{t['id']}" for t in rows[:15]]}


def shipment(user, q):
    if user["role"] == "admin":
        return {"answer": "Admins cannot see shipment evidence.", "citations": []}
    job, how = evidence.find_ref(q)
    a = evidence.analyze(job)
    p = a["primary"]
    s = f"{job} ({a['dir'].lower()}, legacy status {a['legacy_status']}): "
    s += f"most likely cause: {p['label']} - party: {p['party']} ({p['sop']})." if p else "not enough evidence to state a cause."
    if a["dd"].get("ok") and a["dd"]["total"]:
        s += f" D&D calculated RM{a['dd']['total']:,.2f} (system billed RM{a['dd']['billed_legacy']:,.2f})."
    if a["conflicts"]:
        s += " Check: " + " ".join(a["conflicts"][:2])
    return {"answer": s, "citations": [], "links": [f"/shipment?q={job}"]}


def procedures(q):
    procs = rag.search(q, k=3, kind="procedure")
    cases = [h for h in rag.search(q, k=3, kind="case") if True][:2]
    srcs = {f"S{i+1}": h for i, h in enumerate(procs + cases)}
    if not srcs:
        return {"answer": "No matching procedure or case.", "citations": [], "mode": "retrieval"}

    def check(o):
        cites = o.get("citations") or []
        if any(x not in srcs for x in cites):
            return "unknown citation"
        if o.get("answer", "").strip() != "No matching procedure or case." and not cites:
            return "answer without citation"
        for x in re.findall(r"\[(S\d+)\]", o.get("answer", "")):
            if x not in srcs:
                return "inline citation not in sources"
        return None

    data = {"question": P.mask(q), "sources": [{"id": k, "type": "procedure (rule)" if h["kind"] == "procedure" else "closed case (history only)", "cite": h["cite"], "flags": h["flags"], "text": h["text"][:1200]} for k, h in srcs.items()]}
    try:
        out, meta = llm.chat_json("chat", data, validate=check)
    except llm.Blocked as e:
        return {"answer": f"Blocked by the privacy gateway: {e}", "citations": []}
    if not out:
        lines = [f"[{k}] {h['cite']}: " + " ".join(h["text"].split("\n")[1:])[:220] for k, h in srcs.items()]
        return {"answer": "The model is not available, so here are the best matching sources:\n" + "\n".join(lines), "citations": [dict(h, key=k) for k, h in srcs.items()], "mode": "degraded"}
    return {"answer": out["answer"], "citations": [dict(srcs[k], key=k) for k in out.get("citations") or [] if k in srcs], "mode": "llm", "trace": meta.get("id"), "version": meta.get("version")}


def answer(user, q):
    q = q.strip()[:1000]
    if TICKET.search(q):
        return tickets(user, q)
    job, _ = evidence.find_ref(q)
    if job:
        return shipment(user, q)
    return procedures(q)
