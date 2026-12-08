import csv
import getpass
import sys
from werkzeug.security import generate_password_hash
from config import COMPANY
import agent
import privacy as P

c = agent.c


def create_user(username, name, email, role, password=None):
    if role not in ("ops", "supervisor", "admin"):
        sys.exit("role must be ops, supervisor or admin")
    password = password or getpass.getpass(f"password for {username}: ")
    if len(password) < 10:
        sys.exit("password must be at least 10 characters")
    c.execute("insert into users(username,name,email,role,pw,created) values(?,?,?,?,?,?)", (username.lower(), name, email, role, generate_password_hash(password), agent.now()))
    c.commit()
    P.add_name(name)
    agent.audit("cli", "user_created", username, role)
    print("created", username, role)


def import_links(admin):
    if not c.execute("select 1 from users where username=? and role='admin'", (admin,)).fetchone():
        sys.exit("give an existing admin username")
    n = 0
    for r in csv.DictReader(open(COMPANY / "telegram_contacts.csv", encoding="utf-8")):
        c.execute("insert or replace into chat_links values(?,?,?,?,?)", (r["chat_id"], r["party_id"], admin, agent.now(), "imported from verified contact list"))
        n += 1
    c.commit()
    agent.audit(admin, "chat_links_imported", "telegram_contacts.csv", str(n))
    print("linked", n, "chats")


def setup():
    import ingest, docs, rag
    ingest.run()
    docs.build()
    rag.index()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "create-user":
        create_user(*sys.argv[2:])
    elif cmd == "import-links":
        import_links(sys.argv[2])
    elif cmd == "setup":
        setup()
    else:
        print("usage: manage.py setup | create-user USERNAME 'Full Name' EMAIL ROLE | import-links ADMIN_USERNAME")
