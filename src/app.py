import csv
import difflib
import json
import re
import secrets
import shutil
import sys
import time
from collections import defaultdict, Counter
from functools import wraps
from flask import Flask, render_template, request, redirect, session, abort, jsonify, send_from_directory, g, flash
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from config import SECRET_KEY, COMPANY, EXPORTS, REVIEW_REMINDER_MINUTES, RATE_PER_MIN
from db import con
import agent
import chatbot
import evidence
import privacy as P
import telegram

app = Flask(__name__)
app.secret_key = SECRET_KEY or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=10 * 1024 * 1024)
c = con()
hits = defaultdict(list)
ROLES = ("ops", "supervisor", "admin")


def limited(key, n):
    t = time.time()
    hits[key] = [x for x in hits[key] if t - x < 60]
    if len(hits[key]) >= n:
        return True
    hits[key].append(t)
    return False


def need(*roles):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            if not g.user:
                return redirect("/login")
            if g.user["role"] not in roles:
                agent.audit(g.user["username"], "forbidden", request.path)
                abort(403)
            return f(*a, **k)
        return w
    return deco


@app.before_request
def load_user():
    g.user = None
    if session.get("uid"):
        g.user = c.execute("select * from users where id=? and active=1", (session["uid"],)).fetchone()
    if request.method == "POST" and request.path != "/login":
        if not g.user or request.form.get("csrf", request.headers.get("X-CSRF")) != session.get("csrf"):
            abort(403)


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'self'"
    return r


def pending_q(u):
    if u["role"] == "supervisor":
        return "status='Pending review'", ()
    return "status='Pending review' and (assigned_to=? or assigned_to is null)", (u["id"],)


@app.context_processor
def ctx():
    n = 0
    if g.user and g.user["role"] != "admin":
        w, a = pending_q(g.user)
        n = c.execute(f"select count(*) from tickets where {w}", a).fetchone()[0]
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"remind_min": REVIEW_REMINDER_MINUTES, "me": g.user, "pending": n, "csrf": session["csrf"], "unmask": P.unmask, "names": {r[0]: r[1] for r in c.execute("select id, name from users")}}


@app.get("/api/pending")
def api_pending():
    if not g.user or g.user["role"] == "admin":
        return jsonify(n=0)
    w, a = pending_q(g.user)
    return jsonify(n=c.execute(f"select count(*) from tickets where {w}", a).fetchone()[0])


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("username", "").strip().lower()
        if limited("login:" + u, 5) or limited("ip:" + (request.remote_addr or ""), 20):
            return render_template("login.html", err="Too many tries, wait a minute."), 429
        r = c.execute("select * from users where username=? and active=1", (u,)).fetchone()
        if r and check_password_hash(r["pw"], request.form.get("password", "")):
            session.clear()
            session["uid"] = r["id"]
            session["csrf"] = secrets.token_hex(16)
            agent.audit(u, "login", "")
            return redirect("/")
        agent.audit(u or "?", "login_failed", "")
        return render_template("login.html", err="Wrong username or password."), 401
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.get("/")
def home():
    if not g.user:
        return redirect("/login")
    if g.user["role"] == "admin":
        return redirect("/admin")
    if g.user["role"] == "supervisor":
        return redirect("/supervisor")
    return redirect("/tickets")


def visible_where():
    if g.user["role"] == "supervisor":
        return "1=1", ()
    return "(assigned_to=? or assigned_to is null)", (g.user["id"],)


@app.get("/tickets")
@need("ops", "supervisor")
def tickets():
    w, a = visible_where()
    st = request.args.get("status")
    if st:
        w += " and status=?"
        a = (*a, st)
    rows = c.execute(f"select * from tickets where {w} order by case status when 'Pending review' then 0 when 'Manual reply needed' then 1 else 2 end, id desc limit 300", a).fetchall()
    return render_template("tickets.html", rows=rows, st=st, over=overdue_ids())


def overdue_ids():
    return {r[0] for r in c.execute("select id from tickets where status in ('Pending review','Manual reply needed') and pending_since <= datetime('now','localtime',?)", (f"-{REVIEW_REMINDER_MINUTES} minutes",))}


def get_ticket(tid):
    w, a = visible_where()
    t = c.execute(f"select * from tickets where id=? and {w}", (tid, *a)).fetchone()
    if not t:
        abort(404)
    return t


@app.get("/ticket/<int:tid>")
@need("ops", "supervisor")
def ticket(tid):
    t = get_ticket(tid)
    raw = agent.v.execute("select raw from messages where ticket_id=?", (tid,)).fetchone()
    link = c.execute("select * from chat_links where chat_id=?", (t["chat_id"],)).fetchone()
    trail = c.execute("select * from audit where target=? and action not in ('forbidden') order by id", (str(tid),)).fetchall()
    ops = c.execute("select * from users where role in ('ops','supervisor') and active=1").fetchall()
    agent.audit(g.user["username"], "view_ticket", tid)
    return render_template("ticket.html", t=t, raw=raw[0] if raw else t["msg"], link=link, src=json.loads(t["sources"] or "{}"), a=json.loads(t["analysis"] or "null"), trail=trail, ops=ops, over=tid in overdue_ids())


def customer_text(t, text):
    j = c.execute("select party_id from jobs where job=?", (t["job"],)).fetchone() if t["job"] else None
    own = f"[CUST_{j[0]}]" if j else None
    toks = set(re.findall(r"\[[A-Z]+_[A-Za-z0-9]+\]", text))
    if toks - {own}:
        return None, "Reply still contains masked tokens of other people: " + ", ".join(sorted(toks - {own}))
    return P.unmask(text) if own else text, None


def deliver(tid):
    t = c.execute("select * from tickets where id=?", (tid,)).fetchone()
    cur = c.execute("update tickets set status='Sending', updated=? where id=? and status='Approved' and sent_at is null", (agent.now(), tid))
    c.commit()
    if not cur.rowcount:
        return "already sent or not approved"
    try:
        telegram.send(t["chat_id"], t["final"])
        c.execute("update tickets set status='Sent', sent_at=?, send_error=null, updated=? where id=?", (agent.now(), agent.now(), tid))
        c.commit()
        agent.audit(g.user["username"] if g.get("user") else "system", "reply_sent", tid, f"to chat {t['chat_id']}")
        return None
    except Exception as e:
        c.execute("update tickets set status='Approved', send_error=?, updated=? where id=?", (str(e)[:200], agent.now(), tid))
        c.commit()
        return f"send failed, will stay Approved: {e}"


@app.post("/ticket/<int:tid>/approve")
@need("ops", "supervisor")
def approve(tid):
    t = get_ticket(tid)
    if t["status"] not in ("Pending review", "Manual reply needed"):
        abort(409)
    if g.user["role"] == "ops" and t["assigned_to"] not in (None, g.user["id"]):
        abort(403)
    text = request.form.get("text", "").strip()
    if not text:
        flash("Reply text is empty.")
        return redirect(f"/ticket/{tid}")
    linked = c.execute("select 1 from chat_links where chat_id=?", (t["chat_id"],)).fetchone()
    if not linked and re.search(r"\b(IM|EX)26\d{4}\b|\b[A-Z]{4}\s?26\d{6}\b|\b[A-Z]{4}\d{7}\b|RM\s?\d", text):
        flash("Blocked: this chat is not linked to a customer, so the reply may not contain shipment details.")
        return redirect(f"/ticket/{tid}")
    masked_text = P.mask(text)
    final, err = customer_text(t, masked_text)
    if err:
        flash(err)
        return redirect(f"/ticket/{tid}")
    base = P.unmask(t["draft"] or "")
    edited = int(base.strip() != text.strip())
    diff = "\n".join(difflib.unified_diff(P.mask(base).splitlines(), masked_text.splitlines(), "draft", "approved", lineterm="")) if edited else ""
    cur = c.execute("update tickets set status='Approved', final=?, approved_by=?, approved_at=?, edited=?, diff=?, updated=? where id=? and status in ('Pending review','Manual reply needed')", (final, g.user["id"], agent.now(), edited, diff, agent.now(), tid))
    c.commit()
    if not cur.rowcount:
        abort(409)
    agent.audit(g.user["username"], "approved_edited" if edited else "approved", tid, diff[:400])
    err = deliver(tid)
    flash(err or "Approved and sent to the customer.")
    return redirect(f"/ticket/{tid}")


@app.post("/ticket/<int:tid>/retry")
@need("ops", "supervisor")
def retry(tid):
    get_ticket(tid)
    flash(deliver(tid) or "Sent.")
    return redirect(f"/ticket/{tid}")


@app.post("/ticket/<int:tid>/reject")
@need("ops", "supervisor")
def reject(tid):
    t = get_ticket(tid)
    if g.user["role"] == "ops" and t["assigned_to"] not in (None, g.user["id"]):
        abort(403)
    why = request.form.get("why", "").strip() or "no reason given"
    c.execute("update tickets set status='Rejected', rejected_reason=?, updated=? where id=? and status in ('Pending review','Manual reply needed')", (P.mask(why), agent.now(), tid))
    c.commit()
    agent.audit(g.user["username"], "rejected", tid, why)
    return redirect(f"/ticket/{tid}")


@app.post("/ticket/<int:tid>/close")
@need("ops", "supervisor")
def close(tid):
    get_ticket(tid)
    c.execute("update tickets set status='Closed', updated=? where id=? and status in ('Sent','Rejected','Manual reply needed')", (agent.now(), tid))
    c.commit()
    agent.audit(g.user["username"], "closed", tid)
    return redirect("/tickets")


@app.post("/ticket/<int:tid>/assign")
@need("supervisor")
def assign(tid):
    uid = int(request.form["user"])
    c.execute("update tickets set assigned_to=?, updated=? where id=?", (uid, agent.now(), tid))
    c.commit()
    agent.audit(g.user["username"], "reassigned", tid, f"to user {uid}")
    return redirect(f"/ticket/{tid}")


@app.get("/shipment")
@need("ops", "supervisor")
def shipment():
    q = request.args.get("q", "").strip()
    a = None
    if q:
        job, _ = evidence.find_ref(q)
        a = evidence.analyze(job) if job else None
        agent.audit(g.user["username"], "shipment_lookup", job or "-")
    return render_template("shipment.html", q=q, a=a)


@app.route("/chat", methods=["GET", "POST"])
@need("ops", "supervisor", "admin")
def chat():
    if request.method == "POST":
        if limited(f"chat:{g.user['id']}", RATE_PER_MIN):
            return jsonify(answer="Too many questions in a minute. Wait a moment.", citations=[]), 429
        q = request.form.get("q", "")
        out = chatbot.answer(g.user, q)
        agent.audit(g.user["username"], "chatbot", "", P.mask(q)[:200])
        out["answer"] = P.unmask(out["answer"]) if g.user["role"] != "admin" else out["answer"]
        return jsonify(out)
    return render_template("chat.html")


@app.get("/supervisor")
@need("supervisor")
def supervisor():
    st = dict(c.execute("select status, count(*) from tickets group by 1").fetchall())
    over = c.execute("select * from tickets where id in (%s) order by pending_since" % ",".join(map(str, overdue_ids() or {0}))).fetchall()
    appr = c.execute("select * from tickets where approved_by is not null order by approved_at desc limit 30").fetchall()
    rt = [r[0] for r in c.execute("select (julianday(sent_at)-julianday(received_at))*1440 from tickets where sent_at is not null")]
    rt.sort()
    causes = Counter()
    for (a,) in c.execute("select analysis from tickets where analysis is not null"):
        p = (json.loads(a) or {}).get("primary")
        causes[p["label"] if p else "not enough evidence"] += 1
    jobs = Counter()
    for (j,) in c.execute("select job from jobs"):
        p = evidence.analyze(j)["primary"]
        jobs[p["label"] if p else "not enough evidence"] += 1
    return render_template("supervisor.html", st=st, over=over, appr=appr, rt={"n": len(rt), "avg": sum(rt) / len(rt) if rt else 0, "median": rt[len(rt) // 2] if rt else 0}, causes=causes.most_common(), jobs=jobs.most_common(10))


@app.get("/admin")
@need("admin")
def admin():
    users = c.execute("select * from users order by role, username").fetchall()
    links = c.execute("select * from chat_links order by party_id").fetchall()
    parties = c.execute("select * from parties where ptype='LOCAL' order by party_id").fetchall()
    reg = list(csv.DictReader(open(COMPANY / "procedures" / "PROCEDURE_REGISTER.csv", encoding="utf-8")))
    return render_template("admin.html", users=users, links=links, parties=parties, reg=reg)


@app.post("/admin/user")
@need("admin")
def admin_user():
    f = request.form
    if f.get("action") == "create":
        if f["role"] not in ROLES or len(f.get("password", "")) < 10:
            flash("Role must be ops/supervisor/admin and password at least 10 characters.")
            return redirect("/admin")
        c.execute("insert into users(username,name,email,role,pw,created) values(?,?,?,?,?,?)", (f["username"].strip().lower(), f["name"], f["email"], f["role"], generate_password_hash(f["password"]), agent.now()))
        P.add_name(f["name"])
    elif f.get("action") == "role" and f["role"] in ROLES:
        c.execute("update users set role=? where id=?", (f["role"], int(f["id"])))
    elif f.get("action") == "deactivate":
        if int(f["id"]) == g.user["id"]:
            abort(400)
        c.execute("update users set active=0 where id=?", (int(f["id"]),))
    c.commit()
    agent.audit(g.user["username"], "user_" + f.get("action", ""), f.get("username") or f.get("id"), f.get("role", ""))
    return redirect("/admin")


@app.post("/admin/link")
@need("admin")
def admin_link():
    f = request.form
    if f.get("action") == "unlink":
        c.execute("delete from chat_links where chat_id=?", (f["chat_id"],))
    else:
        if not re.fullmatch(r"-?\d{3,15}", f["chat_id"].strip()) or not c.execute("select 1 from parties where party_id=?", (f["party_id"],)).fetchone():
            flash("Chat id must be a number and the customer must exist.")
            return redirect("/admin")
        c.execute("insert or replace into chat_links values(?,?,?,?,?)", (f["chat_id"].strip(), f["party_id"], g.user["username"], agent.now(), P.mask(f.get("how", ""))[:200]))
    c.commit()
    agent.audit(g.user["username"], "chat_" + (f.get("action") or "link"), f["chat_id"], f.get("party_id", ""))
    return redirect("/admin")


@app.post("/admin/procedure")
@need("admin")
def admin_procedure():
    f = request.files.get("file")
    code, ver, title = request.form["code"].strip().upper(), request.form["version"].strip(), request.form["title"].strip()
    if not f or not re.fullmatch(r"[A-Z]{3}(-[A-Z]{3})?-\d{2}", code) or not ver.isdigit():
        flash("Need a PDF, a code like SOP-IMP-04 and a number version.")
        return redirect("/admin")
    head = f.stream.read(5)
    f.stream.seek(0)
    name = secure_filename(f"{code}_v{ver}_{re.sub(r'[^a-z0-9]+', '_', title.lower())[:30]}.pdf")
    if head != b"%PDF-" or not name.endswith(".pdf"):
        flash("Only real PDF files are accepted.")
        return redirect("/admin")
    tmp = COMPANY / "procedures" / (name + ".tmp")
    f.save(tmp)
    import pymupdf
    try:
        pymupdf.open(tmp).page_count
    except Exception:
        tmp.unlink()
        flash("PDF could not be opened.")
        return redirect("/admin")
    shutil.move(tmp, COMPANY / "procedures" / name)
    path = COMPANY / "procedures" / "PROCEDURE_REGISTER.csv"
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    for r in rows:
        if r["doc_code"] == code and r["status"] == "Current":
            r["status"] = "Superseded"
    rows.append({"doc_code": code, "version": ver, "title": title, "effective_date": time.strftime("%d/%m/%Y"), "status": "Current", "file": name})
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["doc_code", "version", "title", "effective_date", "status", "file"])
        w.writeheader()
        w.writerows(rows)
    import rag
    rag.index()
    rag._cache.clear()
    agent.audit(g.user["username"], "procedure_uploaded", code, f"v{ver} {name}")
    flash(f"{code} v{ver} is now current; older versions superseded and the index rebuilt.")
    return redirect("/admin")


@app.get("/audit")
@need("supervisor", "admin")
def audit_log():
    rows = c.execute("select * from audit order by id desc limit 500").fetchall()
    return render_template("audit.html", rows=rows)


@app.get("/doc/<kind>/<path:name>")
@need("ops", "supervisor", "admin")
def doc(kind, name):
    base = {"procedure": COMPANY / "procedures", "case": COMPANY / "closed_cases", "document": EXPORTS / "documents"}.get(kind)
    if not base or not name.lower().endswith(".pdf") or (kind != "procedure" and g.user["role"] == "admin"):
        abort(404)
    agent.audit(g.user["username"], "open_document", f"{kind}/{name}")
    return send_from_directory(base, secure_filename(name), mimetype="application/pdf")


@app.errorhandler(403)
def e403(e):
    return render_template("msg.html", msg="Not allowed for your role."), 403


@app.errorhandler(404)
def e404(e):
    return render_template("msg.html", msg="Not found."), 404


@app.errorhandler(409)
def e409(e):
    return render_template("msg.html", msg="This ticket was already handled by someone else."), 409


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5050, threaded=True)
