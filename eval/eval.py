import json
import sys
import time
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import agent
import evidence
from db import con

c = con()
T = json.load(open(ROOT / "eval" / "testset.json"))
out = []
p = lambda *a: out.append(" ".join(str(x) for x in a))

ok = n = ev_ok = party_ok = hard_ok = hard_n = invented = 0
errors = []
conf = Counter()
for job, lab in T["jobs"].items():
    a = evidence.analyze(job)
    pred = a["primary"]["code"] if a["primary"] else "insufficient"
    want = lab["cause"]
    hit = pred == want
    n += 1
    ok += hit
    if lab.get("hard"):
        hard_n += 1
        hard_ok += hit
    if want == "insufficient" and pred != "insufficient":
        invented += 1
    if hit and pred != "insufficient":
        refs = [e for e in a["evidence"] if e["cause"] == pred]
        ev_ok += bool(refs) and all(r["ref"].split()[0] in ("email", "Ops_Tracker.xlsx", "SE16_PRMMST.txt", "SE16_CUSREF.txt", "LEGACY_JOB_LIST.txt") or r["ref"].endswith(")") or ".pdf" in r["ref"] for r in refs)
        party_ok += a["primary"]["party"] == evidence.C[want][1]
    elif hit:
        ev_ok += 1
        party_ok += 1
    if not hit:
        errors.append((job, want, pred, lab.get("hard", "")))
p("## Cause accuracy on the test set")
p(f"- primary cause correct: {ok}/{n} ({100*ok/n:.0f}%)")
p(f"- hard cases correct: {hard_ok}/{hard_n}")
p(f"- evidence listed for the correct cause: {ev_ok}/{ok}")
p(f"- responsible party correct (when cause correct): {party_ok}/{ok}")
p(f"- invented a cause where a human says 'not enough evidence': {invented}")
p("\n| Job | Expected | Got | Note |\n| --- | --- | --- | --- |")
for e in errors:
    p(f"| {e[0]} | {e[1]} | {e[2]} | {e[3]} |")

p("\n## D&D amounts (code) vs independent sources")
match = tot = inv_ok = inv_n = 0
for (job,) in c.execute("select distinct job from charges where code in ('DEM','DET')"):
    a = evidence.analyze(job)
    d = a["dd"]
    gross = c.execute("select coalesce(sum(amount),0) from charges where job=? and code in ('DEM','DET')", (job,)).fetchone()[0]
    tot += 1
    match += abs(gross - d["total"]) < 0.01
    for i in d.get("carrier_invoices", []):
        inv_n += 1
        inv_ok += abs(i["total"] - d["total"]) < 0.01
p(f"- jobs with D&D lines in LEGACY_CHARGES: {tot}; our total equals the billed DEM/DET lines: {match}/{tot}")
p(f"- carrier D&D invoice emails: {inv_n}; our total equals the invoice: {inv_ok}/{inv_n}")
p(f"- split by cause always adds up to the container total: " + str(all(abs(sum(s['amount'] for s in x['split']) - x['amount']) < 0.05 for (j,) in c.execute('select job from jobs') for x in evidence.analyze(j)['dd'].get('containers', []) if x['chargeable'])))

p("\n## Document mismatch detection")
found = {r[0] for r in c.execute("select distinct job from mismatches where certain=1")}
truth = set(T["mismatch_truth"])
tp = found & truth
p(f"- jobs flagged: {sorted(found)}")
p(f"- ground truth (discrepancy emails): {sorted(truth)}")
p(f"- recall {len(tp)}/{len(truth)}, precision {len(tp)}/{len(found)} (extra ones: {sorted(found - truth)})")
p(f"- 'check the scan' (OCR-uncertain, not counted): {c.execute('select count(distinct job) from mismatches where certain=0').fetchone()[0]} jobs")

p("\n## Customer messages: draft vs manual")
right = 0
rows = []
for i, m in enumerate(T["messages"]):
    uid = 9_000_000 + i + int(time.time()) % 100000 * 100
    tid = agent.intake({"update_id": uid, "message": {"chat": {"id": int(m["chat"])}, "text": m["text"]}})
    c.execute("update tickets set status='Processing' where id=?", (tid,))
    c.commit()
    agent.process(tid)
    t = c.execute("select * from tickets where id=?", (tid,)).fetchone()
    got = "draft" if t["status"] == "Pending review" else "manual"
    right += got == m["want"]
    rows.append((m["text"][:60], m["want"], got, (t["reason"] or "")[:90]))
    c.execute("update tickets set status='Closed' where id=?", (tid,))
    c.commit()
p(f"- correct route: {right}/{len(T['messages'])}")
p("\n| Message | Expected | Got | Reason / note |\n| --- | --- | --- | --- |")
for r in rows:
    p("| " + " | ".join(x.replace("|", "/") for x in r) + " |")
print("\n".join(out))
(ROOT / "eval" / "results.md").write_text("\n".join(out) + "\n")
