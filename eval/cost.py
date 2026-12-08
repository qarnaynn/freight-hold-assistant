import json
import statistics
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import config
import llm
from db import con

c = con()
PIN, POUT = config.LLM_PRICE_IN or 0.10, config.LLM_PRICE_OUT or 0.50
MSG_DAY, CHAT_DAY = 150, 60
rows = c.execute("select prompt, tin, tout from traces where ok=1").fetchall()
src = "measured from traces table"
by = {}
for r in rows:
    by.setdefault(r["prompt"], []).append((r["tin"], r["tout"]))
if not by.get("draft") or not by.get("chat"):
    src = "estimated (no model calls yet): input = chars/4 of real prompts built by the system, output = 220 draft / 180 chat"
    by = {"draft": [], "chat": []}
    sys_d, _ = llm.prompt("draft")
    sys_c, _ = llm.prompt("chat")
    for (s,) in c.execute("select sources from tickets where status in ('Pending review','Closed','Sent') and sources is not null and draft is not null limit 40"):
        by["draft"].append(((len(sys_d) + len(s) * 0.7) / 4, 220))
    import rag
    for q in [x["q"] for x in json.load(open(ROOT / "eval" / "rag_questions.json"))]:
        hs = rag.search(q, 3, kind="procedure") + rag.search(q, 2, kind="case")
        by["chat"].append(((len(sys_c) + len(q) + sum(min(1200, len(h["text"])) + 120 for h in hs)) / 4, 180))
print("source:", src)
print(f"price: input ${PIN}/1M, output ${POUT}/1M (model {config.LLM_MODEL})")
tot = 0
for p, n in (("draft", MSG_DAY * 0.6), ("chat", CHAT_DAY)):
    xs = by.get(p) or [(0, 0)]
    ti = statistics.mean(x[0] for x in xs)
    to = statistics.mean(x[1] for x in xs)
    cost = (ti * PIN + to * POUT) / 1e6
    tot += cost * n
    print(f"{p}: avg {ti:.0f} tokens in, {to:.0f} out -> ${cost:.6f} per call; {n:.0f} calls/day -> ${cost*n:.4f}/day")
print("embeddings: local model, $0")
print(f"per day: ${tot:.4f}  per month (22 working days): ${tot*22:.2f}")
