import random
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
pairs = [("700100481", "IM260036"), ("700100740", "IM260097"), ("700100666", "IM260081"), ("700100148", "IM260047"), ("700100222", "IM260021"), ("700100370", "IM260032"), ("700100037", "EX260043"), ("700100666", "IM260090"), ("799999901", "IM260090")]
msgs = ["Why is {j} held?", "Kenapa {j} masih tahan?", "Caj demurrage {j} kenapa tinggi?", "Any update on {j}?"]
db = sqlite3.connect(ROOT / "data" / "app.db")
before = db.execute("select coalesce(max(id),0) from tickets").fetchone()[0]
t0 = time.time()
tag = "loadtest" + "".join(random.choice("abcdefghjkmnpqrstuvwxyz") for _ in range(6))


def send(i):
    chat, job = random.choice(pairs)
    r = requests.post("http://127.0.0.1:8082/send", data={"chat_id": chat, "text": random.choice(msgs).format(j=job) + f" {tag}"}, timeout=20)
    return r.status_code


with ThreadPoolExecutor(20) as ex:
    codes = list(ex.map(send, range(N)))
print("sent", N, "in", round(time.time() - t0, 1), "s; simulator status codes", set(codes))
while time.time() - t0 < 600:
    rows = db.execute("select status, count(*) from tickets where id > ? and msg like ? group by 1", (before, f"%{tag}%")).fetchall()
    done = sum(n for s, n in rows if s not in ("New", "Processing"))
    total = sum(n for _, n in rows)
    if total >= N and done >= N:
        break
    time.sleep(2)
dup = db.execute("select count(*) - count(distinct update_id) from tickets").fetchone()[0]
print("tickets created", total, "of", N, "| processed", done, "| duplicates", dup, "| time", round(time.time() - t0, 1), "s")
print("by status", dict(rows))
