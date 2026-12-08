import difflib
import json
import re
from config import EXPORTS
from db import con
import ocr
import privacy as P
from ingest import cntrs_in

TYPES = [("IDCARD", r"MYKAD|KADPENGENALAN|IDENTITYCARD|WARGANEGARA"), ("BL", r"BILLOFLAD|B\w?LLOFLADING"), ("PL", r"PACKINGLIST|PACK\w?NGL\w?ST"), ("INV", r"C\w{0,2}M\w{0,2}ERC\w{0,2}ALINVOICE|COMMERCIAL"), ("K1", r"FORMK[1I]\b|FORMK[1I]"), ("K2", r"FORMK2"), ("DO", r"DELIVERYORDER"), ("NOTICE", r"NOTICE|NOTIFICATION|PEMBERITAHUAN"), ("PERMIT", r"PERMIT|LICENCE|APPROVALLETTER")]
CO = re.compile(r"([A-Z][A-Za-z&'\.\-]*(?: ?[A-Z][A-Za-z&'\.\-]*){0,5} ?(?:Sdn\.? ?Bhd|SDN\.? ?BHD|Enterprise|ENTERPRISE|Berhad))")
SCHEMA = """
drop table if exists doc_parts; drop table if exists mismatches;
create table doc_parts(id integer primary key, file text, pages text, dtype text, method text, conf real, rot int, job text, bl text, cntrs text, party text, party_norm text, gross_kg real, packages int, qty int, inv_ref text, status text, text text);
create table mismatches(job text, field text, a_doc text, a_val text, b_doc text, b_val text, note text, certain int);
"""


def compact(t):
    return re.sub(r"[^A-Z0-9/]", "", t.upper())


def dtype(t):
    c = compact(t)[:400]
    for k, rx in TYPES:
        if re.search(rx, c):
            return k
    return None


def fnum(s):
    s = s.replace(" ", "")
    if s.count(".") > 1:
        a, b = s.rsplit(".", 1)
        s = a.replace(".", "") + "." + b
    s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def party(t):
    for m in CO.finditer(t):
        name = re.sub(r"^(Attn|Contact|CONSIGNEE|SHIPPER|IMPORTER|EXPORTER|BUYER|SELLER|NOTIFY ?PARTY|DELIVER ?TO)[:\s]*", "", m.group(1), flags=re.I).strip()
        if "SELAT" in compact(name) or "BESTARI LOG" in name.upper():
            continue
        return name
    return None


def pnorm(n):
    n = compact(n or "").replace("SDNBHD", "").replace("BERHAD", "").replace("ENTERPRISE", "ENT")
    return n


def extract(t, kind):
    f = {}
    f["bl"] = next(iter(re.findall(r"(?:MRDN|ORCH|PLCN|TJMR)\s?26\d{6}", t)), None)
    f["cntrs"] = cntrs_in(t)
    f["party"] = party(t)
    f["permits"] = re.findall(r"PRM\d{6}", t)
    f["raw"] = t
    if kind == "BL":
        m = re.search(r"([\d][\d,\. ]*\d)\s*KGS", t, re.I)
        f["gross_kg"] = fnum(m.group(1)) if m else None
        m = re.search(r"(\d[\d,]*)\s*(CARTONS|PALLETS|PACKAGES|CTNS|BUNDLES|PKGS|DRUMS|ROLLS|CASES)", t, re.I)
        f["packages"] = int(m.group(1).replace(",", "")) if m else None
    if kind == "PL":
        m = re.search(r"Gross\s*([\d][\d,\. ]*\d)\s*kg", t, re.I)
        f["gross_kg"] = fnum(m.group(1)) if m else None
        m = re.search(r"TOTAL\s*:?\s*(\d[\d,]*)\s*(cartons|pallets|packages|ctns|bundles|pkgs|drums|rolls|cases)", t, re.I)
        f["packages"] = int(m.group(1).replace(",", "")) if m else None
        m = re.search(r"[SE]I-26-\d{4}", t)
        f["inv_ref"] = m.group(0) if m else None
    if kind == "INV":
        lines = [l.strip() for l in t.splitlines() if l.strip()]
        q = 0
        for a, b in zip(lines, lines[1:]):
            if re.search(r"type\s*[A-Z]\b|[a-z]{4}", a) and re.fullmatch(r"\d{1,3}(,\d{3})*|\d{1,5}", b) and not re.search(r"Contact|Lot|Road|No\.", a):
                q += int(b.replace(",", ""))
        f["qty"] = q or None
        m = re.search(r"[SE]I-26-\d{4}", t)
        f["inv_ref"] = m.group(0) if m else None
    if kind in ("K1", "K2"):
        m = re.search(r"QUANTITY(.{0,200}?)VALUE", t, re.S | re.I)
        if m:
            nums = re.findall(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{1,5})(?![\d.,])", m.group(1))
            f["qty"] = int(nums[-1].replace(",", "")) if nums else None
        m = re.search(r"STATUS\s*:?\s*([A-Z /]+)", t)
        f["status"] = m.group(1).strip() if m else None
    if kind == "PERMIT":
        m = re.search(r"Status\s*:?\s*([A-Za-z ]+)", t)
        f["status"] = m.group(1).strip() if m else None
    return f


def split(pages):
    parts = []
    for i, p in enumerate(pages):
        k = dtype(p["text"])
        if parts and (k is None or (k == parts[-1]["dtype"] and not re.search(r"^\s*(BILL|COMMERCIAL|PACKING|CUSTOMS DECL)", p["text"], re.I))):
            parts[-1]["pages"].append(i + 1)
            parts[-1]["text"] += "\n" + p["text"]
            parts[-1]["conf"] = min(parts[-1]["conf"], p["conf"])
            continue
        parts.append({"dtype": k or "OTHER", "pages": [i + 1], "text": p["text"], "method": p["method"], "conf": p["conf"], "rot": p["rot"]})
    return parts


def link(c, f, fname):
    jobs = {r["bl"]: r["job"] for r in c.execute("select job, bl from jobs")}
    c2j = {r["cntr"]: r["job"] for r in c.execute("select job, cntr from containers")}
    if f.get("bl") in jobs:
        return jobs[f["bl"]]
    for x in f.get("cntrs") or []:
        if x in c2j:
            return c2j[x]
    for p in f.get("permits") or []:
        r = c.execute("select job from prmmst where prmno=?", (p,)).fetchone()
        if r:
            return r["job"]
    m = re.search(r"(IM|EX)26\d{4}", fname) or re.search(r"(IM|EX)26\d{4}", f.get("raw", ""))
    return m.group(0) if m else None


def build():
    c = con()
    c.executescript(SCHEMA)
    cache = ocr.load()
    for path in sorted((EXPORTS / "documents").glob("*.pdf")):
        pages = cache.get(f"{path.name}:{path.stat().st_size}")
        if pages is None:
            pages = ocr.read_pdf(path, cache)
        for part in split(pages):
            raw = part["text"]
            if part["dtype"] == "IDCARD" or P.is_id_card(raw):
                c.execute("insert into doc_parts(file,pages,dtype,method,conf,rot,text) values(?,?,?,?,?,?,?)", (path.name, ",".join(map(str, part["pages"])), "IDCARD", part["method"], part["conf"], part["rot"], "[ID card copy withheld: not read, not indexed, not sent to any model]"))
                continue
            f = extract(raw, part["dtype"])
            job = link(c, f, path.name)
            c.execute("insert into doc_parts(file,pages,dtype,method,conf,rot,job,bl,cntrs,party,party_norm,gross_kg,packages,qty,inv_ref,status,text) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (path.name, ",".join(map(str, part["pages"])), part["dtype"], part["method"], part["conf"], part["rot"], job, f.get("bl"), ",".join(f.get("cntrs") or []), P.mask(f.get("party")) if f.get("party") else None, pnorm(f.get("party")), f.get("gross_kg"), f.get("packages"), f.get("qty"), f.get("inv_ref"), f.get("status"), P.mask(raw)))
    for r in c.execute("select file from doc_parts group by file having count(distinct job) = 1 and sum(job is null) > 0").fetchall():
        j = c.execute("select job from doc_parts where file=? and job is not null", (r["file"],)).fetchone()
        if j:
            c.execute("update doc_parts set job=? where file=? and job is null and dtype != 'IDCARD'", (j["job"], r["file"]))
    inv = {r["inv_ref"]: r["job"] for r in c.execute("select inv_ref, job from doc_parts where dtype='PL' and job is not null and inv_ref is not null")}
    for r in c.execute("select id, inv_ref from doc_parts where dtype='INV' and job is null").fetchall():
        if r["inv_ref"] in inv:
            c.execute("update doc_parts set job=? where id=?", (inv[r["inv_ref"]], r["id"]))
    c.commit()
    mismatches(c)
    c.commit()
    for r in c.execute("select dtype, method, count(*) n, sum(job is null) unlinked from doc_parts group by 1,2"):
        print(dict(r))
    print("mismatches", c.execute("select count(*) from mismatches").fetchone()[0])


def ref(r):
    return f"{r['file']} p.{r['pages']} ({r['dtype']})"


def name_cmp(a, b):
    x, y = sorted([a, b], key=len)
    if x == y:
        return None
    if y.startswith(x) and len(y) - len(x) >= 4:
        return "real"
    if y.endswith(x) or x in y:
        return "ocr"
    if difflib.SequenceMatcher(None, x, y).ratio() >= 0.85:
        return "ocr"
    return "real"


def digit_slip(a, b):
    x, y = re.sub(r"\D", "", f"{a:.1f}"), re.sub(r"\D", "", f"{b:.1f}")
    if len(x) == len(y):
        return sum(p != q for p, q in zip(x, y)) == 1
    s, l = sorted([x, y], key=len)
    return len(l) - len(s) == 1 and any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def mismatches(c):
    c.execute("delete from mismatches")
    for (job,) in c.execute("select distinct job from doc_parts where job is not null").fetchall():
        ds = c.execute("select * from doc_parts where job=? and dtype in ('BL','INV','PL','K1','K2')", (job,)).fetchall()
        seen = set()

        def add(field, a, av, b, bv, note="", certain=1):
            k = (field, a["dtype"], b["dtype"], certain)
            if k in seen:
                return
            seen.add(k)
            c.execute("insert into mismatches values(?,?,?,?,?,?,?,?)", (job, field, ref(a), str(av), ref(b), str(bv), note, certain))

        def ocr(a, b):
            return a["method"] == "ocr" or b["method"] == "ocr"
        named = [d for d in ds if d["party_norm"]]
        for a in named:
            for b in named:
                if a["id"] < b["id"] and a["dtype"] != b["dtype"]:
                    r = name_cmp(a["party_norm"], b["party_norm"])
                    if r == "real":
                        add("consignee/shipper name", a, a["party"], b, b["party"], "different company name (not just punctuation)")
                    elif r == "ocr" and ocr(a, b):
                        add("consignee/shipper name", a, a["party"], b, b["party"], "probably an OCR misread - check the scan", 0)
        w = [d for d in ds if d["gross_kg"] and d["dtype"] in ("BL", "PL")]
        for a in w:
            for b in w:
                if a["id"] < b["id"] and a["dtype"] != b["dtype"] and abs(a["gross_kg"] - b["gross_kg"]) > 0.01 * max(a["gross_kg"], b["gross_kg"]):
                    if ocr(a, b) and digit_slip(a["gross_kg"], b["gross_kg"]):
                        add("gross weight (kg)", a, a["gross_kg"], b, b["gross_kg"], "one digit differs - probably OCR, check the scan", 0)
                    else:
                        add("gross weight (kg)", a, a["gross_kg"], b, b["gross_kg"], "difference over 1% (SOP-IMP-07 v3 s.2.2)")
        pk = [d for d in ds if d["packages"] and d["dtype"] in ("BL", "PL")]
        for a in pk:
            for b in pk:
                if a["id"] < b["id"] and a["dtype"] != b["dtype"] and a["packages"] != b["packages"]:
                    add("packages", a, a["packages"], b, b["packages"], "" if not ocr(a, b) else "from a scan - check", int(not ocr(a, b)))
        qy = [d for d in ds if d["qty"] and d["dtype"] in ("INV", "K1", "K2")]
        for a in qy:
            for b in qy:
                if a["id"] < b["id"] and a["dtype"] != b["dtype"] and a["qty"] != b["qty"]:
                    add("quantity (units)", a, a["qty"], b, b["qty"], "" if not ocr(a, b) else "invoice lines read by OCR - check", int(not ocr(a, b)))


if __name__ == "__main__":
    build()
