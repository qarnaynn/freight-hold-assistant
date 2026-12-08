from datetime import date


def days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def tiers(c, carrier):
    rows = c.execute("select * from tariff where carrier=? order by tier='thereafter'", (carrier,)).fetchall()
    return rows


def charge(chargeable, size, rows):
    if not rows or chargeable <= 0:
        return 0.0, []
    first = int(rows[0]["tier"])
    r1 = rows[0]["r20"] if size == 20 else rows[0]["r40"]
    r2 = rows[1]["r20"] if size == 20 else rows[1]["r40"]
    a = min(chargeable, first)
    b = max(0, chargeable - first)
    lines = [f"{a} day(s) x RM{r1:.0f}"] + ([f"{b} day(s) x RM{r2:.0f}"] if b else [])
    return a * r1 + b * r2, lines


def compute(c, job, holds, today):
    j = c.execute("select * from jobs where job=?", (job,)).fetchone()
    rows = tiers(c, j["carrier"])
    if not rows:
        return {"ok": False, "reason": f"no tariff for carrier {j['carrier']}"}
    imp = j["dir"] == "IMPORT"
    free = rows[0]["imp_free"] if imp else rows[0]["exp_free"]
    out = []
    for k in c.execute("select * from containers where job=?", (job,)):
        start = k["disch"] if imp else k["gate_out"]
        end = k["empty_rtn"] if imp else k["gate_in"]
        running = False
        if not start:
            out.append({"cntr": k["cntr"], "size": k["size"], "note": "not discharged yet" if imp else "empty not picked up yet", "chargeable": 0, "amount": 0.0, "split": []})
            continue
        if not end:
            end, running = today, True
        used = days(start, end)
        ch = max(0, used - free)
        amt, lines = charge(ch, k["size"], rows)
        split, left = [], ch
        for h in sorted(holds, key=lambda h: h["start"] or "9999"):
            if left <= 0 or not h["start"]:
                continue
            hs = max(h["start"], start)
            he = min(h["end"] or end, end)
            hd = max(0, days(hs, he))
            take = min(left, hd)
            if take <= 0:
                continue
            split.append({"cause": h["cause"], "party": h["party"], "hold_days": hd, "days": take, "amount": round(amt * take / ch, 2) if ch else 0.0, "window": f"{hs} to {he}"})
            left -= take
        if left > 0:
            split.append({"cause": "NO_RECORDED_HOLD", "party": "Not determined from the evidence - staff to check (slow pick-up/return?)", "hold_days": 0, "days": left, "amount": round(amt * left / ch, 2) if ch else 0.0, "window": ""})
        out.append({"cntr": k["cntr"], "size": k["size"], "start": start, "end": end, "running": running, "free_days": free, "days_used": used, "chargeable": ch, "amount": round(amt, 2), "calc": " + ".join(lines), "split": split})
    billed = c.execute("select coalesce(sum(amount),0) from charges where job=? and code in ('DEM','DET','CRD')", (job,)).fetchone()[0]
    total = round(sum(x["amount"] for x in out), 2)
    return {"ok": True, "basis": "import combined D&D from discharge to empty return" if imp else "export detention from empty pick-up to laden gate-in", "free_days": free, "carrier": rows[0]["name"], "containers": out, "total": total, "billed_legacy": round(billed, 2), "difference": round(billed - total, 2), "source": "REF_carrier_free_time_and_tariff.csv + TAR-01 v3; split per POL-01 v2 s.2"}
