import json
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import privacy as P
from db import con

c = con()
places = []
log = ROOT / "logs" / "masked_run_log.jsonl"
if log.exists():
    for i, line in enumerate(log.read_text().splitlines()):
        places.append((f"model log line {i+1} (prompt+output sent to/from model)", line))
for r in c.execute("select id, text from chunks"):
    places.append((f"search index chunk {r['id']}", r["text"]))
for r in c.execute("select id, msg, draft, reason, sources, analysis from tickets"):
    places.append((f"ticket {r['id']} stored fields", " ".join(str(x or "") for x in tuple(r)[1:])))
for r in c.execute("select id, detail from audit"):
    places.append((f"audit {r['id']}", r["detail"] or ""))
for r in c.execute("select id, dtype, text from doc_parts"):
    places.append((f"doc_part {r['id']} {r['dtype']}", r["text"] or ""))
for r in c.execute("select file, subject, body, sender, recipient from emails"):
    places.append((f"email {r['file']}", " ".join(tuple(r)[1:])))
for r in c.execute("select remark, pic from tracker"):
    places.append(("tracker", " ".join(str(x or "") for x in r)))
for f in (ROOT / "logs").glob("*.jsonl"):
    pass
n = 0
kinds = {}
for where, text in places:
    found = P.leaks(text)
    if found:
        n += 1
        for k, _ in found:
            kinds[k] = kinds.get(k, 0) + 1
        if n <= 10:
            print("LEAK", where, [k for k, _ in found][:5])
idc = c.execute("select count(*) from doc_parts where dtype='IDCARD' and text not like '[ID card copy withheld%'").fetchone()[0]
print(f"checked {len(places)} stored texts / model calls; leaks found in {n}; by kind {kinds}; ID card pages with text kept: {idc}")
