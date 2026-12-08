import smtplib
import time
from email.message import EmailMessage
from config import SMTP_HOST, SMTP_PORT, MAIL_FROM, REVIEW_REMINDER_MINUTES, APP_URL
from db import con
import agent

c = con()


def due():
    return c.execute("select * from tickets where status='Pending review' and reminder_sent_at is null and pending_since <= datetime('now','localtime',?)", (f"-{REVIEW_REMINDER_MINUTES} minutes",)).fetchall()


def send(t):
    cur = c.execute("update tickets set reminder_sent_at=? where id=? and reminder_sent_at is null", (agent.now(), t["id"]))
    c.commit()
    if not cur.rowcount:
        return
    to = [r[0] for r in c.execute("select email from users where active=1 and (id=? or role='supervisor')", (t["assigned_to"],))]
    m = EmailMessage()
    m["From"] = MAIL_FROM
    m["To"] = ", ".join(to)
    m["Subject"] = f"Reminder: drafted reply for ticket #{t['id']} waiting over {REVIEW_REMINDER_MINUTES} minutes"
    m.set_content(f"A drafted customer reply has waited for review since {t['pending_since']}.\n\nOpen it here (sign-in needed): {APP_URL}/ticket/{t['id']}\n\nThis email has no customer details on purpose.\n")
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as s:
            s.send_message(m)
        agent.audit("reminder", "reminder_email_sent", t["id"], f"to {len(to)} staff")
    except Exception as e:
        c.execute("update tickets set reminder_sent_at=null where id=?", (t["id"],))
        c.commit()
        print("smtp error", e, flush=True)


if __name__ == "__main__":
    print("reminders every 30s, threshold", REVIEW_REMINDER_MINUTES, "min", flush=True)
    while True:
        for t in due():
            send(t)
        time.sleep(30)
