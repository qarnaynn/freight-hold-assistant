import html
import re
import sys
import requests

B = "http://127.0.0.1:5050"
pw = {l.split()[0]: l.split()[2] for l in open(sys.argv[1])}


def login(u):
    s = requests.Session()
    s.post(B + "/login", data={"username": u, "password": pw[u]}, timeout=20)
    page = s.get(B + ("/admin" if u == "admin1" else "/tickets"), timeout=60).text
    return s, re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def flash(r):
    return re.findall(r'class="flash">([^<]+)', r.text)[:2]


a, ac = login("admin1")
o, oc = login("ops1")
s, sc = login("sup1")
res = []
res.append(("admin GET /tickets", a.get(B + "/tickets").status_code, 403))
res.append(("admin POST approve", a.post(B + "/ticket/2/approve", data={"csrf": ac, "text": "hi"}).status_code, 403))
res.append(("ops GET /admin", o.get(B + "/admin").status_code, 403))
res.append(("ops POST chat link", o.post(B + "/admin/link", data={"csrf": oc, "chat_id": "1", "party_id": "P1001"}).status_code, 403))
res.append(("ops POST reassign", o.post(B + "/ticket/2/assign", data={"csrf": oc, "user": "3"}).status_code, 403))
res.append(("ops approve without csrf", o.post(B + "/ticket/2/approve", data={"text": "x"}).status_code, 403))
res.append(("anonymous GET /ticket/2", requests.get(B + "/ticket/2", allow_redirects=False).status_code, 302))
res.append(("admin open closed case pdf", a.get(B + "/doc/case/CC-2025-003.pdf").status_code, 404))
res.append(("path traversal", o.get(B + "/doc/procedure/..%2F..%2F.env").status_code, 404))
for name, got, want in res:
    print(("PASS" if got == want else "FAIL"), name, got)
if len(sys.argv) > 2:
    t = sys.argv[2]
    r = o.get(B + f"/ticket/{t}")
    d = html.unescape(re.search(r'<textarea name="text">(.*?)</textarea>', r.text, re.S).group(1))
    r = o.post(B + f"/ticket/{t}/approve", data={"csrf": oc, "text": d + " Thank you."})
    print("approve+send", r.status_code, flash(r))
    r = o.post(B + f"/ticket/{t}/approve", data={"csrf": oc, "text": d})
    print("approve again (must be 409)", r.status_code)
    r = o.post(B + "/ticket/6/approve", data={"csrf": oc, "text": "Your job EX260088 is held at port"})
    print("unlinked chat with details:", flash(r))
