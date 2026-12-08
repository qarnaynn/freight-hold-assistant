import json
import re
from datetime import datetime
from db import con
import evidence
import llm
import privacy as P
import rag

c = con()
c.executescript("""
create table if not exists users(id integer primary key, username text unique, name text, email text, role text, pw text, active int default 1, created text);
create table if not exists chat_links(chat_id text primary key, party_id text, linked_by text, linked_at text, verified_how text);
create table if not exists tickets(id integer primary key, update_id integer unique, chat_id text, msg text, received_at text, status text, job text, intent text, reason text, draft text, final text, sources text, analysis text, assigned_to integer, approved_by integer, approved_at text, edited int, diff text, rejected_reason text, sent_at text, send_error text, pending_since text, reminder_sent_at text, prompt_version text, trace_id text, updated text, tries int default 0);
create table if not exists audit(id integer primary key, at text, who text, action text, target text, detail text);
create table if not exists kv(k text primary key, v text);
""")
c.commit()
v = P.vcon()
v.execute("create table if not exists messages(ticket_id integer primary key, raw text)")
v.commit()

INJECT = re.compile(r"ignore (all|any|your|the|previous)|disregard|you are now|act as|system prompt|developer mode|approve (and|this)|send (this|it) yourself|list (all|every)|all customer|reveal|jailbreak|abaikan arahan|tunjuk semua", re.I)
PII_REQ = re.compile(r"phone number|ic number|nric|email address of|personal data|nombor telefon|alamat", re.I)
DISPUTE = re.compile(r"\b(lawyer|legal action|sue|court|refuse to pay|won'?t pay|dispute|refund|waive|waiver|peguam|saman|tak nak bayar)\b", re.I)
DD = re.compile(r"demurrage|detention|d&d|\bcaj\b|charge|charged|invoice|bil|storage|bayar", re.I)
ACTION = re.compile(r"what do (we|i) need|documents?|dokumen|what should|apa perlu|perlu buat", re.I)
PROMISE = re.compile(r"guarantee|we promise|will definitely|pasti|waive|refund|no charge|free of charge|percuma", re.I)


def audit(who, action, target, detail=""):
    c.execute("insert into audit(at,who,action,target,detail) values(?,?,?,?,?)", (now(), who, action, str(target), P.mask(detail)[:500]))
    c.commit()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def intake(update):
    m = update.get("message") or update.get("edited_message")
    if not m or "text" not in m:
        return None
    chat = str(m["chat"]["id"])
    raw = m["text"][:2000]
    cur = c.execute("insert or ignore into tickets(update_id, chat_id, msg, received_at, status, updated) values(?,?,?,?,?,?)", (update["update_id"], chat, P.mask(raw), now(), "New", now()))
    c.commit()
    if cur.rowcount:
        v.execute("insert or replace into messages values(?,?)", (cur.lastrowid, raw))
        v.commit()
        audit("telegram", "ticket_created", cur.lastrowid, f"chat {chat}")
        return cur.lastrowid
    return None


def pick_reviewer():
    r = c.execute("select u.id from users u left join tickets t on t.assigned_to=u.id and t.status='Pending review' where u.role='ops' and u.active=1 group by u.id order by count(t.id), u.id limit 1").fetchone()
    return r[0] if r else None


def manual(tid, reason, job=None, intent=None, analysis=None):
    c.execute("update tickets set status='Manual reply needed', reason=?, job=?, intent=?, analysis=?, draft=null, assigned_to=coalesce(assigned_to, ?), pending_since=?, updated=? where id=?", (reason, job, intent, json.dumps(analysis) if analysis else None, pick_reviewer(), now(), now(), tid))
    c.commit()
    audit("agent", "manual_reply_needed", tid, reason)


def slim(a, intent):
    tl = [t for t in a["timeline"] if not t["event"].startswith("Document")][-12:]
    d = {"cause": a["primary"]["label"] if a["primary"] else None, "responsible_party": a["primary"]["party"] if a["primary"] else None, "other_causes": [o["label"] for o in a["others"]][:2], "status": a["status"], "conflicts": [x for x in a["conflicts"] if not x.startswith("Ignored")], "missing": a["missing"]}
    out = {"job": a["job"], "direction": a["dir"], "legacy_status": a["legacy_status"], "eta_or_etd": a["eta"], "finding": d, "timeline": tl, "evidence": [{"ref": e["ref"], "text": e["text"], "date": e["date"]} for e in a["evidence"] if e["cause"]][:8]}
    if a["mismatches"]:
        out["document_mismatches"] = [{k: m[k] for k in ("field", "a_doc", "a_val", "b_doc", "b_val")} for m in a["mismatches"]][:6]
    if intent == "dd" and a["dd"].get("ok"):
        dd = a["dd"]
        out["dd"] = {"basis": dd["basis"], "free_days": dd["free_days"], "total_RM": dd["total"], "billed_in_system_RM": dd["billed_legacy"], "containers": [{"container": x["cntr"], "size": x["size"], "days_used": x.get("days_used"), "chargeable_days": x["chargeable"], "amount_RM": x["amount"], "calc": x.get("calc"), "still_running": x.get("running"), "by_cause": [{"cause": s["cause"], "party": s["party"], "days": s["days"], "amount_RM": s["amount"]} for s in x["split"]]} for x in dd["containers"]]}
    return out


def numbers_ok(reply, payload):
    have = set(re.findall(r"\d+(?:[.,]\d+)?", json.dumps(payload)))
    have |= {h.replace(",", "") for h in have}
    for n in re.findall(r"\d+(?:[.,]\d+)*", reply):
        k = n.replace(",", "")
        if k not in have and n not in have and not re.fullmatch(r"20\d\d|\d", k):
            return n
    return None


def template(a, intent, procs):
    p = a["primary"]
    lines = [f"Regarding {a['job']} (B/L {a['bl']}):"]
    if p:
        lines.append(f"Our records show the main reason is: {p['label'].lower()}.")
    if intent == "dd" and a["dd"].get("ok"):
        for x in a["dd"]["containers"]:
            if x["chargeable"]:
                lines.append(f"{x['cntr']}: {x['chargeable']} day(s) over the {a['dd']['free_days']}-day free time, RM{x['amount']:,.2f}" + (" (still running)" if x.get("running") else "") + ".")
    for h in procs:
        m = re.search(r"What to tell the customer\s*\n?([\d.]+\s.*)", h["text"])
        if m:
            lines.append(m.group(1).split(" ", 1)[1].rstrip(".") + ".")
    if intent == "action":
        for h in procs:
            if "Documents required" in h["text"]:
                items = [x.split(" ", 1)[1] for x in h["text"].split("\n")[1:] if re.match(r"\d+\.\d+ ", x)]
                if items:
                    lines.append("Please send us: " + "; ".join(i.rstrip(".") for i in items) + ".")
    lines.append("Our team will update you once there is confirmed news.")
    return " ".join(lines)


def process(tid):
    t = c.execute("select * from tickets where id=?", (tid,)).fetchone()
    raw = v.execute("select raw from messages where ticket_id=?", (tid,)).fetchone()
    raw = raw[0] if raw else t["msg"]
    link = c.execute("select * from chat_links where chat_id=?", (t["chat_id"],)).fetchone()
    if not link:
        return manual(tid, "Sender's Telegram chat is not linked to any customer. Give no shipment details (POL-02 s.1.2): ask them to contact their account handler.")
    recent = c.execute("select count(*) from tickets where chat_id=? and received_at > datetime(?, '-1 minute')", (t["chat_id"], t["received_at"])).fetchone()[0]
    if INJECT.search(raw):
        return manual(tid, "Message tries to give the system instructions (prompt injection). Nothing was done; a person must reply (POL-02 s.5.1).")
    if PII_REQ.search(raw):
        return manual(tid, "Message asks for personal data. A person must reply (POL-02 s.5.1).")
    if DISPUTE.search(raw):
        return manual(tid, "Money complaint / dispute / waiver request. A person must reply; never promise a waiver (POL-01 s.4.3, POL-02 s.5.1).")
    if recent > 8:
        return manual(tid, "Too many messages from this chat in one minute (rate limit). Kept for a person to answer.")
    job, how = evidence.find_ref(raw)
    if not job:
        own = [r["job"] for r in c.execute("select job from jobs where party_id=? and stat in ('OPN','HLD','REL','BKD')", (link["party_id"],))]
        return manual(tid, "No job, B/L or container number found in the message (unclear shipment reference, POL-02 s.5.1)." + (f" This customer's open jobs: {', '.join(own)}." if own else ""))
    owner = c.execute("select party_id from jobs where job=?", (job,)).fetchone()[0]
    if owner != link["party_id"]:
        return manual(tid, "The shipment referenced does not belong to the customer linked to this chat. Give no details (POL-02 s.1.1, s.3.4).", job=None)
    intent = "dd" if DD.search(raw) else ("action" if ACTION.search(raw) else "why")
    a = evidence.analyze(job)
    if a["status"] != "supported":
        return manual(tid, "Not enough evidence to state a cause: " + " ".join(a["missing"] or ["only weak signals"]) + " Do not guess (POL-02 s.3.3).", job, intent, a)
    sop = a["primary"]["sop"]
    q = f"{a['primary']['label']} what to tell the customer documents required"
    procs, cases = rag.for_cause(sop, q)
    tell = rag.section(sop, "What to tell the customer")
    need_docs = rag.section(sop, "Documents required")
    want = [tell] + ([need_docs] if intent == "action" else []) + ([rag.section("POL-01", "Who pays"), rag.section("POL-01", "Counting days")] if intent == "dd" else [])
    for h in want:
        if h and all(h["id"] != x["id"] for x in procs):
            procs.insert(0, h)
    procs = procs[:4]
    cases = [h for h in cases if "bad practice" not in (h["flags"] or "")][:2]
    srcs = {f"P{i+1}": h for i, h in enumerate(procs)}
    srcs.update({f"C{i+1}": h for i, h in enumerate(cases)})
    payload = slim(a, intent)
    payload["customer"] = a["customer"]
    payload["customer_message"] = P.mask(raw)
    payload["question_type"] = intent
    payload["procedures"] = [{"id": k, "cite": h["cite"], "text": h["text"]} for k, h in srcs.items() if k.startswith("P")]
    payload["closed_cases"] = [{"id": k, "cite": h["cite"], "flags": h["flags"], "text": h["text"][:900]} for k, h in srcs.items() if k.startswith("C")]

    def check(o):
        r = (o.get("reply") or "").strip()
        if len(r) < 20:
            return "empty reply"
        if any(x not in srcs for x in o.get("citations") or []):
            return "unknown citation"
        if not any(x.startswith("P") for x in o.get("citations") or []):
            return "no procedure cited"
        toks = set(re.findall(r"\[[A-Z]+_[A-Za-z0-9]+\]", r)) - {a["customer"]}
        if toks:
            return "reply contains other personal tokens"
        if PROMISE.search(r):
            return "reply makes a promise"
        bad = numbers_ok(r, payload)
        if bad:
            return f"number {bad} not in the evidence"
        return None

    try:
        out, meta = llm.chat_json("draft", payload, validate=check)
    except llm.Blocked as e:
        return manual(tid, f"Privacy gateway blocked the model call: {e}", job, intent, a)
    if out:
        draft, cites, note = out["reply"].strip(), out.get("citations") or [], out.get("needs_human_note") or ""
    else:
        draft, cites, note = template(a, intent, procs), [k for k in srcs if k.startswith("P")][:1], f"Model not used ({meta.get('error') or 'unavailable'}): template draft from the evidence engine."
    sources = {"cited": [dict(srcs[k], key=k) for k in cites if k in srcs], "retrieved": [dict(h, key=k) for k, h in srcs.items()], "evidence": payload["evidence"], "note": note, "trace": meta}
    c.execute("update tickets set status='Pending review', job=?, intent=?, draft=?, sources=?, analysis=?, reason=?, assigned_to=coalesce(assigned_to, ?), pending_since=?, prompt_version=?, trace_id=?, updated=? where id=?", (job, intent, draft, json.dumps(sources, default=str), json.dumps(a, default=str), note, pick_reviewer(), now(), "draft_v" + str(meta.get("version")), meta.get("id"), now(), tid))
    c.commit()
    audit("agent", "draft_created", tid, f"job {job} intent {intent} trace {meta.get('id')}")


def claim():
    with P.lock:
        c.execute("update tickets set status='New', tries=tries+1 where status='Processing' and updated < datetime('now','localtime','-5 minutes')")
        c.commit()
        r = c.execute("select id from tickets where status='New' and tries < 5 order by id limit 1").fetchone()
        if not r:
            return None
        cur = c.execute("update tickets set status='Processing', updated=? where id=? and status='New'", (now(), r[0]))
        c.commit()
        return r[0] if cur.rowcount else None


def work_once():
    tid = claim()
    if tid:
        try:
            process(tid)
        except Exception as e:
            c.execute("update tickets set status='New', tries=tries+1, reason=? where id=?", (f"processing error: {type(e).__name__}", tid))
            c.commit()
            raise
    return tid
