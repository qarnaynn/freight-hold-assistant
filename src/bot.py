import threading
import time
import traceback
import agent
import telegram
from db import con

c = con()


def offset():
    r = c.execute("select v from kv where k='tg_offset'").fetchone()
    return int(r[0]) if r else 0


def poll():
    telegram.call("deleteWebhook")
    me = telegram.call("getMe")
    print("bot", me.get("username"), flush=True)
    while True:
        try:
            ups = telegram.call("getUpdates", offset=offset(), timeout=25, allowed_updates=["message"])
            for u in ups:
                agent.intake(u)
                c.execute("insert or replace into kv values('tg_offset', ?)", (str(u["update_id"] + 1),))
                c.commit()
        except Exception as e:
            print("poll error", type(e).__name__, str(e)[:120], flush=True)
            time.sleep(5)


def worker(n):
    while True:
        try:
            if not agent.work_once():
                time.sleep(1)
        except Exception:
            traceback.print_exc()
            time.sleep(2)


if __name__ == "__main__":
    for i in range(3):
        threading.Thread(target=worker, args=(i,), daemon=True).start()
    poll()
