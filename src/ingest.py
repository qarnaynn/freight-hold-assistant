import csv
import email
import email.utils
import json
import re
from datetime import datetime, date
import openpyxl
from config import EXPORTS, COMPANY
from db import con
import privacy as P

JOB = re.compile(r"\b(IM|EX)\s?26\d{4}\b", re.I)
BL = re.compile(r"\b(MRDN|ORCH|PLCN|TJMR)\s?26\d{6}\b", re.I)
CNTR = re.compile(r"\b([A-Za-z]{4})[ \-]?(\d{6})[ \-]?(\d)\b")
CARRIER_DOMAINS = {"pelican-agency": "carrier", "tanjung-agency": "carrier", "orchid-agency": "carrier", "meridian-agency": "carrier", "terminalops": "terminal", "depot-klang": "depot", "srirakyat": "haulier", "misc": "other"}

SCHEMA = """
drop table if exists jobs; drop table if exists containers; drop table if exists charges;
drop table if exists cusref; drop table if exists prmmst; drop table if exists tariff;
drop table if exists hsref; drop table if exists terminals; drop table if exists tracker;
drop table if exists emails; drop table if exists email_job; drop table if exists parties;
create table jobs(job text primary key, dir text, cust_token text, party_id text, bl text, vessel text, eta text, stat text, carrier text);
create table containers(job text, cntr text, size int, type text, seal text, disch text, gate_out text, gate_in text, empty_rtn text);
create table charges(job text, ln int, code text, descr text, cur text, amount real, rate real, invoice text, posted text);
create table cusref(job text, formtype text, formno text, submitdt text, status text, apprdt text, hscode text, cif real, duty real);
create table prmmst(job text, prmtype text, prmno text, appldt text, apprdt text, status text);
create table tariff(carrier text, name text, imp_free int, exp_free int, tier text, r20 real, r40 real, valid_from text);
create table hsref(hs text, descr text, direction text, permit text);
create table terminals(code text, name text);
create table tracker(sheet text, rownum int, job text, bl text, cntrs text, eta text, status text, remark text, pic text);
create table emails(file text primary key, dt text, sender text, sender_kind text, recipient text, subject text, body text, jobs text, bls text, cntrs text);
create table email_job(file text, job text, how text, ok int, note text);
create table parties(party_id text primary key, token text, ptype text, country text);
"""


def cntr_norm(s):
    m = CNTR.search(s or "")
    return (m.group(1) + m.group(2) + m.group(3)).upper() if m else None


def cntrs_in(s):
    return sorted({(a + b + c).upper() for a, b, c in CNTR.findall(s or "") if a.upper() not in ("PAGE",)})


def num(s):
    s = (s or "").strip()
    if not s:
        return None
    neg = s.endswith("-") or s.startswith("-")
    s = s.strip("-").replace(".", "").replace(",", ".")
    try:
        return -float(s) if neg else float(s)
    except ValueError:
        return None


def d(s):
    if s is None or s == "":
        return None
    if isinstance(s, (datetime, date)):
        return s.strftime("%Y-%m-%d")
    s = str(s).strip()
    for f in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, f).strftime("%Y-%m-%d")
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})[-/ ]([A-Za-z]{3})$", s)
    if m:
        return datetime.strptime(f"{m.group(1)} {m.group(2)} 2026", "%d %b %Y").strftime("%Y-%m-%d")
    m = re.match(r"^(\d{1,2})/(\d{1,2})$", s)
    if m:
        return f"2026-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def read(p):
    b = p.read_bytes()
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("cp1252")


def load_parties(c):
    rows = list(csv.DictReader(read(EXPORTS / "SE16_PTYMST.txt").splitlines()[3:], delimiter="\t"))
    for r in rows:
        pid = r["PARTYID"].strip()
        if not pid:
            continue
        tok = P.add_name(r["NAME"], "cust", f"[CUST_{pid}]", False) if r["PTYPE"] == "LOCAL" else r["NAME"]
        if r["PTYPE"] == "LOCAL":
            P.add_name(r["NAME"].upper(), "cust", f"[CUST_{pid}]", False)
        for k in ("CONTACT",):
            if r.get(k):
                P.add_name(r[k])
        for k, kind in (("PHONE", "phone"), ("EMAIL", "email"), ("NRIC", "ic"), ("ADDR", "addr"), ("REGNO", "regno")):
            if r.get(k):
                P.token_for(r[k], kind)
        c.execute("insert into parties values(?,?,?,?)", (pid, tok, r["PTYPE"], r["COUNTRY"]))
    return {r["NAME"].strip(): r["PARTYID"].strip() for r in rows if r["PARTYID"].strip()}


def party_of(name, pmap):
    n = P.norm(name)
    for full, pid in pmap.items():
        if P.norm(full).startswith(n) or n.startswith(P.norm(full)):
            return pid
    return None


def load_jobs(c, pmap):
    for line in read(EXPORTS / "LEGACY_JOB_LIST.txt").splitlines():
        m = re.match(r"^((?:IM|EX)26\d{4})\s+([IE])\s(.{22})\s*(\S+)\s+(.+?)\s+(\d\d\.\d\d\.\d{4})\s+(\w+)", line)
        if not m:
            continue
        job, t, cust, bl, vessel, eta, stat = [x.strip() for x in m.groups()]
        pid = party_of(cust.strip(), pmap)
        c.execute("insert or replace into jobs values(?,?,?,?,?,?,?,?,?)", (job, "IMPORT" if t == "I" else "EXPORT", f"[CUST_{pid}]" if pid else P.mask(cust), pid, bl, vessel, d(eta), stat, bl[:4]))


def load_containers(c):
    for line in read(EXPORTS / "LEGACY_CONTAINER_LIST.csv").splitlines()[2:]:
        f = line.split(";")
        if len(f) < 9 or not JOB.match(f[0]):
            continue
        c.execute("insert into containers values(?,?,?,?,?,?,?,?,?)", (f[0].strip(), cntr_norm(f[1]), int(f[2] or 0), f[3], f[4], d(f[5]), d(f[6]), d(f[7]), d(f[8])))


def load_charges(c):
    for line in read(EXPORTS / "LEGACY_CHARGES.csv").splitlines()[1:]:
        f = line.split(";")
        if len(f) < 9 or not JOB.match(f[0]):
            continue
        c.execute("insert into charges values(?,?,?,?,?,?,?,?,?)", (f[0], int(f[1]), f[2], f[3], f[4], num(f[5]), num(f[6]), f[7], d(f[8])))


def se16(name):
    lines = read(EXPORTS / name).splitlines()
    i = next(k for k, l in enumerate(lines) if "\t" in l)
    return [r for r in csv.DictReader(lines[i:], delimiter="\t") if (r.get("JOBNO") or "").strip()]


def load_se16(c):
    for r in se16("SE16_CUSREF.txt"):
        c.execute("insert into cusref values(?,?,?,?,?,?,?,?,?)", (r["JOBNO"], r["FORMTYPE"], r["FORMNO"], d(r["SUBMITDT"]), r["CUSSTATUS"], d(r["APPRDT"]), r["HSCODE"], float(r["CIFMYR"] or 0), float(r["DUTYMYR"] or 0)))
    for r in se16("SE16_PRMMST.txt"):
        c.execute("insert into prmmst values(?,?,?,?,?,?)", (r["JOBNO"], r["PRMTYPE"], r["PRMNO"], d(r["APPLDT"]), d(r["APPRDT"]), r["STATUS"]))


def load_refs(c):
    for r in csv.DictReader(read(EXPORTS / "REF_carrier_free_time_and_tariff.csv").splitlines()):
        if r.get("carrier_code") and (r.get("import_combined_free_days") or "").isdigit():
            c.execute("insert into tariff values(?,?,?,?,?,?,?,?)", (r["carrier_code"], r["carrier"], int(r["import_combined_free_days"]), int(r["export_empty_detention_free_days"]), r["tier_days"], float(r["rate_20ft_RM_per_day"]), float(r["rate_40ft_RM_per_day"]), r["valid_from"]))
    for r in csv.DictReader(read(EXPORTS / "REF_hs_codes_and_permits.csv").splitlines()):
        c.execute("insert into hsref values(?,?,?,?)", (r["hs_code"], r["description"], r["direction"], r["permit_or_approval_needed"]))
    for r in csv.DictReader(read(EXPORTS / "REF_terminals.csv").splitlines()):
        c.execute("insert into terminals values(?,?)", (r["code"], r["terminal"]))


HEAD = {"job": ["job", "job no", "job no."], "bl": ["bl", "b/l no", "booking/bl", "b/l"], "cntr": ["container", "cntr no", "cont #"], "eta": ["eta", "arrival", "etd", "eta pkl"], "status": ["status", "status / remarks"], "remark": ["remarks", "remark", "notes", "status / remarks"], "pic": ["pic", "handler", "staff"], "contact": ["cust contact"], "cust": ["customer", "consignee", "shipper", "company"]}


def load_tracker(c):
    wb = openpyxl.load_workbook(EXPORTS / "Ops_Tracker.xlsx", data_only=True)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        hi = next(i for i, r in enumerate(rows) if r and str(r[0] or "").strip().lower().startswith("job"))
        hdr = [str(x or "").strip().lower() for x in rows[hi]]
        col = {k: next((i for i, h in enumerate(hdr) if h in v), None) for k, v in HEAD.items()}
        for n, r in enumerate(rows[hi + 1:], start=hi + 2):
            g = lambda k: r[col[k]] if col[k] is not None and col[k] < len(r) else None
            job = str(g("job") or "").strip().upper().replace(" ", "")
            if not JOB.match(job):
                continue
            pic = str(g("pic") or "").strip()
            if pic:
                P.add_name(pic)
            contact = str(g("contact") or "")
            nm = re.sub(r"\+?[\d\- ]{8,}", "", contact).strip()
            if nm:
                P.add_name(nm)
            remark = " | ".join(str(x) for x in {g("status"), g("remark")} if x)
            c.execute("insert into tracker values(?,?,?,?,?,?,?,?,?)", (ws.title, n, job, str(g("bl") or "").strip() or None, ",".join(cntrs_in(str(g("cntr") or ""))), d(g("eta")), str(g("status") or ""), P.mask(remark), P.mask(pic) if pic else None))


def kind_of(addr, cust_domains):
    dom = addr.split("@")[-1].split(".")[0] if "@" in addr else ""
    if dom == "selatbestari":
        return "staff"
    if dom in CARRIER_DOMAINS:
        return CARRIER_DOMAINS[dom]
    if "SMK" in addr or "customs" in addr.lower():
        return "customs"
    if dom in cust_domains:
        return "customer"
    return "supplier"


def load_emails(c):
    ptys = list(csv.DictReader(read(EXPORTS / "SE16_PTYMST.txt").splitlines()[3:], delimiter="\t"))
    local = {p["EMAIL"].split("@")[-1].split(".")[0] for p in ptys if p["PTYPE"] == "LOCAL" and "@" in p["EMAIL"]}
    files = sorted((EXPORTS / "emails").glob("*.eml"))
    msgs = []
    for f in files:
        m = email.message_from_bytes(f.read_bytes())
        for h in ("From", "To", "Cc"):
            for name, addr in email.utils.getaddresses([m.get(h, "")]):
                if name and "@" in addr:
                    P.add_name(name.strip('"'))
        msgs.append((f, m))
    for f, m in msgs:
        payload = m.get_payload(decode=True) if not m.is_multipart() else m.get_payload(0).get_payload(decode=True)
        cs = m.get_content_charset() or "utf-8"
        try:
            body = payload.decode(cs)
        except (UnicodeDecodeError, LookupError):
            body = payload.decode("cp1252", "replace")
        frm = m.get("From", "")
        addr = email.utils.parseaddr(frm)[1] or frm
        try:
            dt = email.utils.parsedate_to_datetime(m.get("Date")).strftime("%Y-%m-%d %H:%M")
        except Exception:
            dt = None
        subj = m.get("Subject", "")
        full = subj + "\n" + body
        jobs = sorted({x.upper().replace(" ", "") for x in re.findall(r"\b(?:IM|EX)\s?26\d{4}\b", full, re.I)})
        bls = sorted({x.upper().replace(" ", "") for x in re.findall(r"\b(?:MRDN|ORCH|PLCN|TJMR)\s?26\d{6}\b", full, re.I)})
        k = kind_of(addr, local)
        c.execute("insert into emails values(?,?,?,?,?,?,?,?,?,?)", (f.name, dt, P.mask(frm), k, P.mask(m.get("To", "")), P.mask(subj), P.mask(body), ",".join(jobs), ",".join(bls), ",".join(cntrs_in(full))))


def link_emails(c):
    jobs = {r["job"]: dict(r) for r in c.execute("select * from jobs")}
    cn = {}
    for r in c.execute("select job, cntr from containers"):
        cn.setdefault(r["job"], set()).add(r["cntr"])
    c2j = {x: j for j, s in cn.items() for x in s}
    bl2j = {r["bl"]: r["job"] for r in jobs.values()}
    for e in c.execute("select * from emails").fetchall():
        es = set(filter(None, e["cntrs"].split(",")))
        hits = {}
        for j in filter(None, e["jobs"].split(",")):
            hits[j] = "job"
        for b in filter(None, e["bls"].split(",")):
            if b in bl2j:
                hits.setdefault(bl2j[b], "bl")
        for x in es:
            if x in c2j:
                hits.setdefault(c2j[x], "container")
        if not hits:
            txt = (e["subject"] + " " + e["body"]).upper()
            for j, r in jobs.items():
                if r["vessel"] and r["vessel"] in txt:
                    vm = re.search(r["vessel"] + r" V?\.?(\d+[NSEW])", txt)
                    if r["cust_token"] in (e["subject"] + e["body"]) or ("DELAY" in txt or "CONGESTION" in txt) and abs((datetime.fromisoformat(r["eta"]) - datetime.fromisoformat(e["dt"][:10])).days) <= 21:
                        hits[j] = "vessel"
        for j, how in hits.items():
            ok, note = 1, ""
            if j not in jobs:
                ok, note = 0, "job number not in job list"
            elif es and not (es & cn.get(j, set())) and how == "job":
                other = sorted({c2j[x] for x in es if x in c2j})
                ok, note = 0, f"containers in email {', '.join(sorted(es))} do not belong to {j}" + (f" (they belong to {', '.join(other)})" if other else "")
            c.execute("insert into email_job values(?,?,?,?,?)", (e["file"], j, how, ok, note))


def link_advisories(c):
    term = {}
    for r in c.execute("select l.job, e.body from email_job l join emails e using(file) where l.ok=1"):
        for t in ("Westports", "Northport"):
            if t in r["body"]:
                term.setdefault(r["job"], t)
    for e in c.execute("select * from emails where subject like '%congestion advisory%'").fetchall():
        t = "Westports" if "Westport" in e["subject"] else "Northport"
        day = e["dt"][:10]
        for k in c.execute("select job, min(disch) d, max(coalesce(gate_out, ?)) g from containers where disch is not null group by job", (day,)).fetchall():
            if term.get(k["job"]) == t and k["d"] <= day <= k["g"]:
                c.execute("insert into email_job values(?,?,?,?,?)", (e["file"], k["job"], "terminal+date", 1, f"advisory for {t} on {day}, box in terminal"))


def run():
    c = con()
    c.executescript(SCHEMA)
    pmap = load_parties(c)
    for r in csv.DictReader(read(COMPANY / "telegram_contacts.csv").splitlines()):
        P.add_name(r["contact_name"])
        P.token_for(r["phone"], "phone")
    load_jobs(c, pmap)
    load_containers(c)
    load_charges(c)
    load_se16(c)
    load_refs(c)
    load_tracker(c)
    load_emails(c)
    link_emails(c)
    link_advisories(c)
    c.commit()
    for t in ("jobs", "containers", "charges", "cusref", "prmmst", "tracker", "emails", "email_job"):
        print(t, c.execute(f"select count(*) from {t}").fetchone()[0])


if __name__ == "__main__":
    run()
