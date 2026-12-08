import re
from datetime import date, timedelta
from config import TODAY
from db import con
import dd

C = {
    "HS_QUERY": ("Customs query on HS classification", "Consignee", "SOP-IMP-01", "I", r"hs classification|tariff classification|hs query|k1 query \(hs\)|kod tarif|classification of"),
    "VALUATION": ("Customs valuation query (declared value)", "Consignee", "SOP-IMP-02", "I", r"valuation|value low|reference price|proof of payment|kastam valuation|minta dokumen bayar"),
    "EXAM": ("Customs physical examination", "Consignee (waiver may be requested)", "SOP-IMP-03", "I", r"physical examination|selected for physical|ce selected|kena exam|physical exam"),
    "PERMIT_IMPORT": ("Import permit / agency approval pending", "Consignee", "SOP-IMP-04", "I", r"import permit|permit not ready|waiting permit|permit pnd|oga approval|agency requested|has not been approved|approval pending"),
    "DUTY": ("Import duty / SST payment pending", "Consignee", "SOP-IMP-05", "I", r"duty and sst payable|duty payment|duty\+sst|pending payment duty|release only after payment"),
    "DO_FREIGHT": ("D/O not released: freight unpaid / original B/L not surrendered", "Billed to consignee; recoverable from shipper", "SOP-IMP-06", "I", r"freight unpaid|remains unpaid|frt origin tak bayar|d/o hold|do hold|d/o belum release|cannot be released|not surrendered|outstanding charges at origin|d/o pending|onhold\.?\s*reason|on hold\.?\s*reason|prepaid\s*o\w{0,3}an\s*fr\w{0,4}ght"),
    "DOC_MISMATCH": ("Document mismatch (B/L vs invoice / packing list)", "Billed to consignee; recoverable from shipper (party who made the error)", "SOP-IMP-07", "I", r"do not match the invoice|discrepancy|bl vs inv mismatch|amend the b/l|amended b/l|shipper amend"),
    "VESSEL_DELAY": ("Vessel delay", "Carrier (no D&D before discharge)", "SOP-IMP-08", "IE", r"is delayed due to|vessel delay|vessel late|revised eta"),
    "CONGESTION": ("Port / yard congestion", "Claim from carrier or terminal", "SOP-IMP-08", "I", r"congestion|yard full|yard utilisation|bunching"),
    "HAULIER": ("Haulier shortage (no trailer)", "Company if Selat Bestari booked the haulier (supervisor approval), else consignee", "SOP-IMP-09", "I", r"no trailer|trailer available|no driver|haulier (cancel|shortage)"),
    "CONSIGNEE_NOT_READY": ("Consignee not ready to receive", "Consignee", "SOP-IMP-09", "I", r"warehouse (is )?full|gudang penuh|not ready to receive|hold the container"),
    "MISSED_CUTOFF": ("Missed vessel cut-off (late documents)", "Shipper", "SOP-EXP-01", "E", r"documents received after the cut-off|late docs|missed cut-off|do not have the final invoice"),
    "VGM": ("VGM not submitted", "Shipper", "SOP-EXP-01", "E", r"\bvgm\b"),
    "K2_QUERY": ("K2 export declaration query", "Shipper", "SOP-EXP-02", "E", r"k2 export declaration queried|k2 query|k2 kena query|k2 pending|desc mismatch|export declaration queried"),
    "EXPORT_PERMIT": ("Export permit / licence pending", "Shipper", "SOP-EXP-02", "E", r"export licence|export permit|lesen eksport|health certificate|still pending approval"),
    "ROLLED": ("Rolled by carrier (space)", "Claim from carrier", "SOP-EXP-03", "E", r"rolled|roll notice|roll-over|space constraint"),
    "EMPTY_SHORTAGE": ("Empty container shortage", "Claim from carrier", "SOP-EXP-03", "E", r"no empty|kontena kosong|empty (container )?shortage|empty release"),
}
OUTCOME_CUTOFF = r"did not make cut-off"
RELEASE = r"customs release obtained|d/o issued|released - d/o ready"
W = {"customs": 4, "carrier": 3, "terminal": 3, "depot": 3, "haulier": 3, "staff": 3, "customer": 2, "supplier": 2, "other": 1, "se16": 4, "doc": 3, "tracker": 2}
DATE = re.compile(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?")


def dates_in(t, base):
    out = []
    for d_, m_, y_ in DATE.findall(t):
        try:
            out.append(date(int(y_ or base[:4]), int(m_), int(d_)).isoformat())
        except ValueError:
            pass
    return out


def tag(text, direction):
    t = (text or "").lower()
    hits = []
    for k, (_, _, _, dirs, rx) in C.items():
        if direction[0] in dirs and re.search(rx, t):
            hits.append(k)
    if "VGM" in hits and "K2_QUERY" in hits and "vgm" not in t[:60]:
        hits.remove("VGM")
    return hits


def analyze(job, c=None):
    c = c or con()
    job = job.upper()
    j = c.execute("select * from jobs where job=?", (job,)).fetchone()
    if not j:
        return None
    direction = j["dir"]
    ev, tl, conflicts, ignored = [], [], [], []
    cn = c.execute("select * from containers where job=?", (job,)).fetchall()
    tl.append({"date": j["eta"], "event": f"{'ETA' if direction == 'IMPORT' else 'ETD'} {j['vessel']}", "src": "LEGACY_JOB_LIST.txt"})
    for k in cn:
        for f, label in (("disch", "discharged"), ("gate_out", "gate-out (empty pick-up)" if direction == "EXPORT" else "gate-out (laden)"), ("gate_in", "gate-in (laden to port)"), ("empty_rtn", "empty returned")):
            if k[f]:
                tl.append({"date": k[f], "event": f"{k['cntr']} {label}", "src": f"LEGACY_CONTAINER_LIST.csv {f.upper()}"})
    release = None
    do_rel = None
    ds_ = [k["disch"] for k in cn if k["disch"]]
    if direction == "IMPORT" and ds_ and j["eta"] and dd.days(j["eta"], min(ds_)) >= 3:
        ev.append({"cause": "VESSEL_DELAY", "src": "se16", "ref": "LEGACY_JOB_LIST.txt ETA vs LEGACY_CONTAINER_LIST.csv DISCH", "date": j["eta"], "text": f"planned ETA {j['eta']}, discharged {min(ds_)} ({dd.days(j['eta'], min(ds_))} days late)", "w": 1})
    for r in c.execute("select * from cusref where job=?", (job,)):
        if r["submitdt"]:
            tl.append({"date": r["submitdt"], "event": f"{r['formtype']} submitted ({r['formno']})", "src": "SE16_CUSREF.txt SUBMITDT"})
        if r["apprdt"]:
            tl.append({"date": r["apprdt"], "event": f"{r['formtype']} approved/released", "src": "SE16_CUSREF.txt APPRDT"})
            release = r["apprdt"]
        elif r["status"] == "SUB":
            ev.append({"cause": None, "src": "se16", "ref": f"SE16_CUSREF.txt {r['formtype']} CUSSTATUS=SUB", "date": r["submitdt"], "text": f"{r['formtype']} submitted {r['submitdt'] or '(no date)'}, not yet released", "w": 0})
    for r in c.execute("select * from prmmst where job=?", (job,)):
        cause = "PERMIT_IMPORT" if direction == "IMPORT" else "EXPORT_PERMIT"
        if r["appldt"]:
            tl.append({"date": r["appldt"], "event": f"{r['prmtype']} applied ({r['prmno']})", "src": "SE16_PRMMST.txt APPLDT"})
        if r["status"] == "PND":
            ev.append({"cause": cause, "src": "se16", "ref": f"SE16_PRMMST.txt {r['prmno']} STATUS=PND", "date": r["appldt"], "text": f"{r['prmtype']} pending since {r['appldt'] or '?'}", "w": W["se16"], "end": None})
        elif r["apprdt"]:
            tl.append({"date": r["apprdt"], "event": f"{r['prmtype']} approved", "src": "SE16_PRMMST.txt APPRDT"})
            lag = dd.days(r["appldt"], r["apprdt"]) if r["appldt"] else 0
            if j["eta"] and r["apprdt"] > j["eta"]:
                ev.append({"cause": cause, "src": "se16", "ref": f"SE16_PRMMST.txt {r['prmno']} APPRDT", "date": j["eta"], "text": f"{r['prmtype']} approved {r['apprdt']}, after arrival ({lag} days after application)", "w": W["se16"], "end": r["apprdt"]})
    for r in c.execute("select * from tracker where job=?", (job,)):
        hits = tag(r["remark"], direction)
        tl.append({"date": None, "event": f"Ops tracker remark: '{r['remark']}'", "src": f"Ops_Tracker.xlsx sheet '{r['sheet']}' row {r['rownum']}"})
        for h in hits:
            ev.append({"cause": h, "src": "tracker", "ref": f"Ops_Tracker.xlsx '{r['sheet']}' row {r['rownum']}", "date": None, "text": r["remark"], "w": W["tracker"]})
    for e in c.execute("select e.*, l.ok, l.note, l.how from email_job l join emails e using(file) where l.job=? order by e.dt", (job,)):
        if not e["ok"]:
            ignored.append({"ref": f"email {e['file']}", "why": e["note"]})
            continue
        txt = e["subject"] + "\n" + e["body"]
        tl.append({"date": e["dt"][:10] if e["dt"] else None, "event": f"Email ({e['sender_kind']}): {e['subject']}", "src": f"email {e['file']}"})
        if re.search(RELEASE, txt, re.I):
            do_rel = do_rel or e["dt"][:10]
        for h in tag(txt, direction):
            if e["sender_kind"] == "customer" and h not in ("CONSIGNEE_NOT_READY",):
                continue
            wt = 3 if h == "CONSIGNEE_NOT_READY" and e["sender_kind"] == "customer" else W.get(e["sender_kind"], 1)
            if e["how"] in ("terminal+date", "vessel"):
                wt = 2
            end = None
            ds = [x for x in dates_in(e["body"], e["dt"]) if x > e["dt"][:10]]
            if h in ("HAULIER", "CONSIGNEE_NOT_READY", "EMPTY_SHORTAGE") and ds:
                end = ds[0]
            ev.append({"cause": h, "src": e["sender_kind"], "ref": f"email {e['file']}", "date": e["dt"][:10], "text": e["subject"], "w": wt, "end": end})
        if re.search(OUTCOME_CUTOFF, txt, re.I) and direction == "EXPORT":
            ev.append({"cause": "MISSED_CUTOFF", "src": e["sender_kind"], "ref": f"email {e['file']}", "date": e["dt"][:10], "text": "carrier: container(s) did not make cut-off (outcome, reason not stated)", "w": 1})
    for d_ in c.execute("select * from doc_parts where job=?", (job,)):
        tl.append({"date": None, "event": f"Document {d_['dtype']} ({d_['method']}{', OCR conf ' + str(d_['conf']) if d_['method'] == 'ocr' else ''})", "src": f"{d_['file']} p.{d_['pages']}"})
        t = (d_["text"] or "")
        if d_["dtype"] == "PERMIT" and (d_["status"] or "").upper().startswith("PEND"):
            ev.append({"cause": "PERMIT_IMPORT" if direction == "IMPORT" else "EXPORT_PERMIT", "src": "doc", "ref": f"{d_['file']} p.{d_['pages']} Status", "date": None, "text": f"permit document status {d_['status']}", "w": W["doc"]})
        if d_["dtype"] in ("NOTICE", "OTHER"):
            for h in tag(t, direction):
                ev.append({"cause": h, "src": "doc", "ref": f"{d_['file']} p.{d_['pages']}", "date": None, "text": f"{d_['dtype']} document mentions {h}", "w": W["doc"]})
    mm = [dict(r) for r in c.execute("select * from mismatches where job=? order by certain desc", (job,))]
    real = [m for m in mm if m["certain"]]
    if real:
        ev.append({"cause": "DOC_MISMATCH", "src": "doc", "ref": "; ".join(f"{m['field']}: {m['a_doc']}={m['a_val']} vs {m['b_doc']}={m['b_val']}" for m in real[:3]), "date": None, "text": "document check found differences", "w": W["doc"]})
    score = {}
    for e in ev:
        if e["cause"]:
            score[e["cause"]] = score.get(e["cause"], 0) + e["w"]
    ranked = sorted(score.items(), key=lambda x: (-x[1], -max((len(e.get("date") or "") and int((e.get("date") or "0").replace("-", "")) for e in ev if e["cause"] == x[0]), default=0)))
    best = [k for k, _ in ranked if k != "MISSED_CUTOFF"] + (["MISSED_CUTOFF"] if "MISSED_CUTOFF" in score else [])
    best = sorted(best, key=lambda k: -score[k])
    if "MISSED_CUTOFF" in best and any(k in score for k in ("VGM", "K2_QUERY", "EXPORT_PERMIT", "ROLLED", "EMPTY_SHORTAGE")):
        strong = [e for e in ev if e["cause"] == "MISSED_CUTOFF" and e["w"] > 1]
        if not strong:
            best.remove("MISSED_CUTOFF")
            best.append("MISSED_CUTOFF")
    primary = best[0] if best and score[best[0]] >= 3 else None
    if not primary and len(best) == 1 and any(e["src"] in ("carrier", "customs", "se16") and e["cause"] == best[0] for e in ev) and score[best[0]] >= 2:
        primary = best[0]
    status = "supported" if primary else ("insufficient" if not best else "weak")
    trk = {e["cause"] for e in ev if e["src"] == "tracker"}
    other = {e["cause"] for e in ev if e["src"] != "tracker" and e["cause"]}
    for k in trk - other:
        if primary and k != primary:
            conflicts.append(f"Ops tracker says '{C[k][0]}' but no email, document or field supports it; other sources point to '{C[primary][0]}'.")
    if ignored:
        conflicts += [f"Ignored {i['ref']}: {i['why']}" for i in ignored]
    holds = []
    for k in best:
        es = [e for e in ev if e["cause"] == k]
        st = min((e["date"] for e in es if e["date"]), default=None)
        en = max((e.get("end") for e in es if e.get("end")), default=None)
        if not en:
            gos = [x["gate_out"] for x in cn if x["gate_out"]] if direction == "IMPORT" else [x["gate_in"] for x in cn if x["gate_in"]]
            cands = [do_rel] if k == "DO_FREIGHT" else [release, do_rel]
            cands = [x for x in cands if x and st and x >= st]
            en = cands[0] if cands else (min(gos) if gos else None)
        if k == "VESSEL_DELAY":
            continue
        holds.append({"cause": k, "party": C[k][1], "start": st, "end": en})
    ddres = dd.compute(c, job, holds, TODAY)
    for e in c.execute("select e.* from email_job l join emails e using(file) where l.job=? and l.ok=1 and e.subject like 'D&D invoice%'", (job,)):
        m = re.search(r"Discharge date (\S+), empty return (\S+)\. Combined free time (\d+) days, (\d+) chargeable day\(s\)\. Total RM ([\d,]+\.\d\d)", e["body"])
        if m:
            inv = float(m.group(5).replace(",", ""))
            ddres.setdefault("carrier_invoices", []).append({"ref": f"email {e['file']}", "free": int(m.group(3)), "chargeable": int(m.group(4)), "total": inv})
            if ddres.get("ok") and abs(inv - ddres["total"]) > 1:
                conflicts.append(f"Carrier D&D invoice (email {e['file']}) says RM{inv:,.2f} / {m.group(4)} chargeable day(s) / {m.group(3)} free days; our calculation from the container list and tariff is RM{ddres['total']:,.2f}. Check before paying.")
    tl = sorted([t for t in tl if t["date"]], key=lambda t: t["date"]) + [t for t in tl if not t["date"]]
    missing = []
    if not primary:
        missing.append("No email, field or document states a cause for this job. Do not guess; check the customs portal / carrier.")
    for d_ in c.execute("select file, pages, dtype, conf from doc_parts where job=? and method='ocr' and conf < 0.8 and dtype != 'IDCARD'", (job,)):
        missing.append(f"Scan {d_['file']} p.{d_['pages']} ({d_['dtype']}) is poor quality (OCR confidence {d_['conf']}); some fields could not be read - ask for a clearer copy.")
    if direction == "IMPORT" and not any(k["disch"] for k in cn):
        missing.append("Container not discharged yet (vessel not arrived per container list).")
    return {
        "job": job, "dir": direction, "customer": j["cust_token"], "party_id": j["party_id"], "bl": j["bl"], "vessel": j["vessel"], "eta": j["eta"], "legacy_status": j["stat"],
        "containers": [k["cntr"] for k in cn],
        "status": status,
        "primary": {"code": primary, "label": C[primary][0], "party": C[primary][1], "sop": C[primary][2], "score": score[primary]} if primary else None,
        "others": [{"code": k, "label": C[k][0], "party": C[k][1], "sop": C[k][2], "score": score[k]} for k in best if k != primary],
        "evidence": [{k: e[k] for k in ("cause", "ref", "date", "text", "src")} for e in ev],
        "timeline": tl, "conflicts": conflicts, "missing": missing, "mismatches": mm, "dd": ddres,
    }


def find_ref(text, c=None):
    c = c or con()
    t = text.upper()
    m = re.search(r"\b(IM|EX)\s?26\d{4}\b", t)
    if m:
        j = m.group(0).replace(" ", "")
        if c.execute("select 1 from jobs where job=?", (j,)).fetchone():
            return j, "job"
    m = re.search(r"\b(MRDN|ORCH|PLCN|TJMR)\s?26\d{6}\b", t)
    if m:
        r = c.execute("select job from jobs where bl=?", (m.group(0).replace(" ", ""),)).fetchone()
        if r:
            return r["job"], "bl"
    for a, b, d_ in re.findall(r"\b([A-Z]{4})[ \-]?(\d{6})[ \-]?(\d)\b", t):
        r = c.execute("select job from containers where cntr=?", (a + b + d_,)).fetchone()
        if r:
            return r["job"], "container"
    return None, None
