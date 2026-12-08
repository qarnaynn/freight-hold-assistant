import csv
import math
import re
from collections import Counter
import numpy as np
import pymupdf
from config import COMPANY
from db import con
import llm
import privacy as P

NO_MATCH = 0.45
FOOT = re.compile(r"Selat Bestari Logistics \|.*|Fictional document.*|Page \d+ of \d+")
c = con()
c.executescript("create table if not exists chunks(id integer primary key, kind text, code text, version text, file text, section text, page int, title text, flags text, text text, vec blob)")


def register():
    return list(csv.DictReader(open(COMPANY / "procedures" / "PROCEDURE_REGISTER.csv", encoding="utf-8")))


def sections(path):
    doc = pymupdf.open(path)
    out, cur = [], None
    title = ""
    for pno, page in enumerate(doc, start=1):
        for line in page.get_text().splitlines():
            line = line.strip()
            if not line or FOOT.match(line):
                continue
            if not title:
                title = line
            m = re.match(r"^(\d+)\.\s+(\D.*)$", line)
            if m:
                cur = {"section": m.group(1), "head": m.group(2), "page": pno, "lines": []}
                out.append(cur)
            elif cur:
                if re.match(r"^\d+\.\d+\s", line) or not cur["lines"]:
                    cur["lines"].append(line)
                else:
                    cur["lines"][-1] += " " + line
            elif out == [] and line != title:
                out.append({"section": "0", "head": "Header", "page": pno, "lines": [line]})
                cur = out[-1]
    return title, out


def case_flags(t):
    f = []
    if re.search(r"TBC|not recorded|incomplete|left before updating", t, re.I):
        f.append("incomplete")
    if re.search(r"do not repeat|data incident", t, re.I):
        f.append("bad practice - do not copy")
    if re.search(r"No\s+D&D arose", t) and re.search(r"RM\s?[\d,]+ for", t):
        f.append("inconsistent record")
    return ",".join(f)


def index():
    c.execute("delete from chunks")
    rows = []
    for r in register():
        if r["status"].strip().lower() != "current":
            continue
        title, secs = sections(COMPANY / "procedures" / r["file"])
        for s in secs:
            body = P.mask(f"{r['doc_code']} {r['title']} - {s['section']}. {s['head']}\n" + "\n".join(s["lines"]))
            rows.append(("procedure", r["doc_code"], r["version"], r["file"], s["section"], s["page"], r["title"], "", body))
    for r in csv.DictReader(open(COMPANY / "closed_cases" / "CASE_INDEX.csv", encoding="utf-8")):
        path = COMPANY / "closed_cases" / r["file"]
        title, secs = sections(path)
        full = "\n".join(l for s in secs for l in s["lines"])
        flags = case_flags(full)
        whole = []
        for s in secs:
            if s["section"] == "0":
                continue
            whole.append(f"{s['section']}. {s['head']}: " + " ".join(s["lines"]))
        body = P.mask(f"Closed case {r['case_id']} ({r['direction']}, {r['carrier']}, closed {r['closed_date']})\n" + "\n".join(whole))
        rows.append(("case", r["case_id"], "", r["file"], "1-6", 1, f"Closed case {r['case_id']}", flags, body))
    vecs = llm.embed([x[-1] for x in rows])
    for x, v in zip(rows, vecs):
        c.execute("insert into chunks(kind,code,version,file,section,page,title,flags,text,vec) values(?,?,?,?,?,?,?,?,?,?)", (*x, v.tobytes()))
    c.commit()
    print("indexed", len(rows))


def load():
    rs = c.execute("select * from chunks").fetchall()
    return rs, np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rs]) if rs else None


_cache = {}


def search(query, k=4, kind=None, min_score=NO_MATCH):
    v = vector(query, k=20, kind=kind, min_score=0.0)
    if not v or v[0]["score"] < min_score:
        return []
    kw = keyword(query, k=20, kind=kind)
    rank = {}
    for lst in (v, kw):
        for i, h in enumerate(lst):
            rank.setdefault(h["id"], [h, 0.0])[1] += 1 / (60 + i)
    out = [h for h, _ in sorted(rank.values(), key=lambda x: -x[1]) if h["id"] in {x["id"] for x in v} and next(x for x in v if x["id"] == h["id"])["score"] >= min_score - 0.1]
    return out[:k]


def vector(query, k=4, kind=None, min_score=NO_MATCH):
    if "m" not in _cache:
        _cache["m"] = load()
    rs, M = _cache["m"]
    if M is None:
        return []
    q = llm.embed([P.mask(query)])[0]
    sims = M @ q
    out = []
    for i in np.argsort(-sims):
        r = rs[i]
        if kind and r["kind"] != kind:
            continue
        if sims[i] < min_score:
            break
        out.append(hit(r, float(sims[i])))
        if len(out) >= k:
            break
    return out


def hit(r, score):
    cite = f"{r['code']} v{r['version']} s.{r['section']}, p.{r['page']}" if r["kind"] == "procedure" else f"{r['code']} (closed case, history only), p.{r['page']}"
    return {"id": r["id"], "kind": r["kind"], "code": r["code"], "version": r["version"], "section": r["section"], "page": r["page"], "title": r["title"], "flags": r["flags"], "text": r["text"], "score": round(score, 3), "cite": cite, "link": f"/doc/{r['kind']}/{r['file']}#page={r['page']}"}


def tok(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2]


def keyword(query, k=4, kind=None):
    rs = c.execute("select * from chunks" + (" where kind=?" if kind else ""), (kind,) if kind else ()).fetchall()
    docs = [tok(r["text"]) for r in rs]
    N = len(docs)
    avg = sum(map(len, docs)) / max(N, 1)
    df = Counter(w for d in docs for w in set(d))
    q = tok(query)
    sc = []
    for r, d in zip(rs, docs):
        tf = Counter(d)
        s = sum(math.log(1 + (N - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * 2.2 / (tf[w] + 1.2 * (0.25 + 0.75 * len(d) / avg)) for w in q if w in tf)
        if s > 0:
            sc.append((s, r))
    sc.sort(key=lambda x: -x[0])
    return [hit(r, s) for s, r in sc[:k]]


def section(code, words):
    r = c.execute("select * from chunks where kind='procedure' and code=? and text like ? limit 1", (code, f"%{words}%")).fetchone()
    return hit(r, 0.0) if r else None


def for_cause(sop, query, k=3):
    procs = [h for h in search(query, k=8, kind="procedure", min_score=0.2) if h["code"] == sop][:2]
    if not procs and sop:
        r = c.execute("select * from chunks where code=? and kind='procedure' order by cast(section as int) limit 1 offset 1", (sop,)).fetchone()
        if r:
            procs = [hit(r, 0.0)]
    cases = search(query, k=k, kind="case", min_score=0.35)
    return procs, cases


if __name__ == "__main__":
    index()
