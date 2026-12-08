import re
import threading
from db import vcon

lock = threading.Lock()
v = vcon()
v.executescript("""
create table if not exists pii(token text primary key, kind text, value text, norm text unique);
create table if not exists names(variant text primary key, token text, exact int);
""")

NRIC = re.compile(r"(?<!\d)\d{6}\s?-\s?\d{2}\s?-\s?\d{4}(?!\d)")
PASSPORT = re.compile(r"\b[A-Z]{1,2}\d{7,8}\b")
PHONE_MY = re.compile(r"\+?6?0\s?1\d[\s\-]?\d{3,4}[\s\-]?\d{4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"(?<![A-Za-z0-9/])\+?\d[\d \-]{8,16}\d(?![\d/])")
REGID = re.compile(r"(ID|Reg(?:istration)?(?: No)?\.?)\s*:?\s*\d{10,12}", re.I)
ACCT = re.compile(r"(A/C|Account|Akaun)\s*(No\.?)?\s*:?\s*[\d\- ]{6,}\d", re.I)
PLATE = re.compile(r"\b(Vehicle|Lori|Plate)\s*:?\s*[A-Z]{1,3}\s?\d{1,4}\s?[A-Z]?\b")
ADDR = re.compile(r"\b(Lot|No\.?)\s*\d+[A-Za-z]?,?\s*(Jalan|Jln|Persiaran|Lorong|Taman)[^\n|]{0,80}?(Malaysia|\d{5}[A-Za-z ]*)", re.I)
HONORIFIC = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+){0,3}) (binti|bin|bt\.?|a/p|a/l) ([A-Z][a-z]+(?: [A-Z][a-z]+){0,3})")
CUE = re.compile(r"\b(Attn|Contact|Signed|Driver|Driver signature|officer|pls ?ca[l1f]{1,2}|please call|Dear|Hi|Hello|Encik|Puan|Cik|Mr|Ms|Mrs|Tuan)\b[:.,]?[ \t]*((?:[A-Z][a-z]+|[A-Z]{2,})(?: (?:[A-Z][a-z]+|a/[lp]|bin|binti)){0,4})")
IDCARD_WORDS = re.compile(r"MYKAD|KAD PENGENALAN|IDENTITY CARD|IDENTITICARD|WARGANEGARA|PASSPORT", re.I)

KINDS = {"person": "PERSON", "cust": "CUST", "phone": "PHONE", "email": "EMAIL", "ic": "IC", "acct": "ACCT", "addr": "ADDR", "plate": "PLATE", "regno": "REGNO", "passport": "PASSPORT"}
_rx = None


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def token_for(value, kind, token=None):
    n = kind + ":" + norm(value)
    with lock:
        r = v.execute("select token from pii where norm=?", (n,)).fetchone()
        if r:
            return r[0]
        if not token:
            c = v.execute("select count(*) from pii where kind=?", (kind,)).fetchone()[0] + 1
            token = f"[{KINDS[kind]}_{c}]"
        v.execute("insert or ignore into pii values(?,?,?,?)", (token, kind, value, n))
        v.commit()
    return token


def add_name(value, kind="person", token=None, variants=True):
    global _rx
    value = (value or "").strip()
    if len(value) < 3:
        return None
    t = token_for(value, kind, token)
    vs = {value: 0}
    if variants and kind == "person" and not re.search(r"Haulage|Transport|Sdn|Bhd|Enterprise|Trading", value):
        base = re.split(r"\s(?:binti|bin|a/p|a/l|bt\.?)\s", value)[0]
        parts = value.split()
        vs[base] = 0
        if len(parts) > 1 and len(parts[0]) >= 3:
            vs[parts[0]] = 1
            vs[" ".join(parts[:2])] = 0
    with lock:
        for k, exact in vs.items():
            if len(k) >= 3:
                v.execute("insert or ignore into names values(?,?,?)", (k, t, exact))
        v.commit()
    _rx = None
    return t


def _compile():
    global _rx
    rows = v.execute("select variant, token, exact from names").fetchall()
    rows = sorted(rows, key=lambda r: -len(r[0]))
    ci = [r for r in rows if not r[2]]
    cs = [r for r in rows if r[2]]
    def pat(s):
        return r"\s*".join(re.escape(p) for p in s.split())
    m1 = {norm(r[0]): r[1] for r in ci}
    m2 = {r[0]: r[1] for r in cs}
    r1 = re.compile(r"(" + "|".join(pat(r[0]) for r in ci) + r")", re.I) if ci else None
    r2 = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(r[0]) + ("" if len(r[0]) >= 6 else r"(?![A-Za-z])") for r in cs) + r")") if cs else None
    _rx = (r1, m1, r2, m2)
    return _rx


def mask(text):
    if not text:
        return text or ""
    s = str(text)
    s = re.sub(r"(Contact|Attn:?|Signed:?|Driver:?|[Oo]fficer:?|pls ?ca[l1f]{1,2}|call|Tel|HP:?)(?=[A-Z+0-9])", r"\1 ", s)
    s = PHONE_MY.sub(lambda m: token_for(m.group(0), "phone"), s)
    s = EMAIL.sub(lambda m: token_for(m.group(0), "email"), s)
    s = NRIC.sub(lambda m: token_for(m.group(0), "ic"), s)
    s = PASSPORT.sub(lambda m: token_for(m.group(0), "passport") if not re.match(r"[A-Z]{4}\d|HS\d", m.group(0)) else m.group(0), s)
    s = ACCT.sub(lambda m: m.group(1) + " " + token_for(m.group(0), "acct"), s)
    s = REGID.sub(lambda m: m.group(1) + " " + token_for(m.group(0), "regno"), s)
    s = PLATE.sub(lambda m: m.group(1) + " " + token_for(m.group(0), "plate"), s)
    s = ADDR.sub(lambda m: token_for(m.group(0), "addr"), s)
    s = HONORIFIC.sub(lambda m: add_name(m.group(0)), s)
    s = CUE.sub(lambda m: m.group(0) if m.group(2).startswith("[") or m.group(2).isupper() and len(m.group(2)) < 4 or m.group(2) in SAFE or m.group(2).split()[0] in SAFE else m.group(0).replace(m.group(2), add_name(m.group(2)) or "[PERSON]"), s)
    r1, m1, r2, m2 = _rx or _compile()
    if r1:
        s = r1.sub(lambda m: m1.get(norm(m.group(0)), "[PERSON]"), s)
    if r2:
        s = r2.sub(lambda m: m2.get(m.group(0), "[PERSON]"), s)
    s = re.sub(r"(\[PERSON_\d+\])[A-Za-z]{2,12}\b", r"\1", s)
    s = re.sub(r"(\[PERSON_\d+\])\s(?:bin|binti|a/l|a/p)\s[A-Z][a-z]+(?:\s[A-Z][a-z]+)*", r"\1", s)
    s = PHONE.sub(lambda m: token_for(m.group(0), "phone") if sum(ch.isdigit() for ch in m.group(0)) >= 9 else m.group(0), s)
    return s


SAFE = {"Shipper", "Valued Customer", "Valued", "Customer", "Consignee", "Sir", "Sales", "Ops", "Carrier", "Agent", "Haulier", "Depot", "Terminal", "Kindly", "Please", "Thanks", "Thank", "Good", "Noted", "Ok", "OK", "Selat", "Selat Bestari", "Customs", "Kastam", "Team", "All", "Sir", "Madam", "Tuan", "Puan", "There", "Port", "Westports", "Northport", "Operations", "Accounts", "Finance"}


def unmask(text):
    if not text:
        return text or ""
    def rep(m):
        r = v.execute("select value from pii where token=?", (m.group(0),)).fetchone()
        return r[0] if r else m.group(0)
    return re.sub(r"\[[A-Z]+_[A-Za-z0-9]+\]", rep, text)


def known_values(kinds=("person", "phone", "email", "ic", "passport", "cust")):
    return [r[0] for r in v.execute(f"select value from pii where kind in ({','.join('?' * len(kinds))})", kinds)]


def leaks(text):
    found = []
    for name, rx in (("ic", NRIC), ("email", EMAIL), ("phone", PHONE)):
        for m in rx.finditer(text or ""):
            if name != "phone" or sum(ch.isdigit() for ch in m.group(0)) >= 9:
                found.append((name, m.group(0)))
    low = norm(text or "")
    for val in known_values(("person", "ic", "passport")):
        if len(norm(val)) >= 6 and norm(val) in low:
            found.append(("known", val))
    return found


def is_id_card(text):
    return bool(IDCARD_WORDS.search(text or ""))
