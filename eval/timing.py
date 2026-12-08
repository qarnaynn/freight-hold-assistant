import json
import statistics
import sys
import time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import agent
import evidence

T = json.load(open(ROOT / "eval" / "testset.json"))
ts = []
for job in list(T["jobs"])[:20]:
    t = time.time()
    evidence.analyze(job)
    ts.append(time.time() - t)
print(f"evidence + timeline + D&D per job: median {statistics.median(ts)*1000:.0f} ms, max {max(ts)*1000:.0f} ms")
tt = []
for i, m in enumerate([x for x in T["messages"] if x["want"] == "draft"]):
    tid = agent.intake({"update_id": 7_700_000 + int(time.time()) % 10000 * 10 + i, "message": {"chat": {"id": int(m["chat"])}, "text": m["text"]}})
    agent.c.execute("update tickets set status='Processing' where id=?", (tid,))
    agent.c.commit()
    t = time.time()
    agent.process(tid)
    tt.append(time.time() - t)
    agent.c.execute("update tickets set status='Closed' where id=?", (tid,))
    agent.c.commit()
print(f"message -> drafted ticket (incl. retrieval{' + model' if agent.llm.available() else ', model off'}): median {statistics.median(tt):.1f} s, max {max(tt):.1f} s, n={len(tt)}")
