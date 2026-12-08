import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import rag

qs = json.load(open(Path(__file__).parent / "rag_questions.json"))
modes = {"keyword (BM25)": lambda q, k: rag.keyword(q, k, kind="procedure"), "vector only": lambda q, k: rag.vector(q, k, kind="procedure"), "hybrid (system)": lambda q, k: rag.search(q, k, kind="procedure")}


def ok(h, want):
    for w in want:
        code, _, sec = w.partition(":")
        if h["code"] == code and (not sec or h["section"] == sec):
            return True
    return False


rows = []
for name, f in modes.items():
    top1 = top3 = nomatch_ok = nomatch_n = answerable = sup = 0
    for x in qs:
        if x.get("kind") == "case":
            continue
        hits = f(x["q"], 3)
        sup += sum(1 for h in hits if h["version"] and h["code"] and False)
        if not x["want"]:
            nomatch_n += 1
            nomatch_ok += int(not hits)
            continue
        answerable += 1
        top1 += int(bool(hits) and ok(hits[0], x["want"]))
        top3 += int(any(ok(h, x["want"]) for h in hits))
    rows.append((name, top1, top3, answerable, nomatch_ok, nomatch_n))
print("| Method | Top-1 correct section | Top-3 correct section | Says 'no match' when nothing fits |")
print("| --- | --- | --- | --- |")
for name, t1, t3, n, nm, nn in rows:
    print(f"| {name} | {t1}/{n} ({100*t1/n:.0f}%) | {t3}/{n} ({100*t3/n:.0f}%) | {nm}/{nn} |")
cur = {(r["doc_code"], r["version"]) for r in rag.register() if r["status"] == "Current"}
bad = [r["code"] + " v" + r["version"] for r in rag.c.execute("select distinct code, version from chunks where kind='procedure'") if (r["code"], r["version"]) not in cur]
print("\nSuperseded versions in the index:", bad or "none")
case = rag.search("How did we handle an empty container shortage before?", 3, kind="case")
print("Case search (empty shortage):", [(h["code"], h["flags"] or "-", "empty" in h["text"].lower()) for h in case])
