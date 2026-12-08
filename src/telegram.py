import time
import requests
from config import TELEGRAM_API_BASE, TELEGRAM_BOT_TOKEN


def call(method, timeout=35, **params):
    url = f"{TELEGRAM_API_BASE}/bot{TELEGRAM_BOT_TOKEN}/{method}"
    for i in range(3):
        try:
            r = requests.post(url, json=params, timeout=timeout)
            data = r.json()
            if data.get("ok"):
                return data["result"]
            if r.status_code == 429:
                time.sleep(int(data.get("parameters", {}).get("retry_after", 2)))
                continue
            raise RuntimeError(f"telegram {method}: {data.get('description')}")
        except requests.RequestException:
            if i == 2:
                raise
            time.sleep(2 ** i)


def send(chat_id, text):
    return call("sendMessage", chat_id=int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id, text=text)
