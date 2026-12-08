import sqlite3
import threading
from config import DB, VAULT_DB


def _open(path):
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("pragma journal_mode=wal")
    c.execute("pragma busy_timeout=30000")
    return c


class Con:
    def __init__(self, path):
        self.path = path
        self.t = threading.local()

    def raw(self):
        if not hasattr(self.t, "c"):
            self.t.c = _open(self.path)
        return self.t.c

    def __getattr__(self, k):
        return getattr(self.raw(), k)


def con(path=DB):
    return Con(path)


def vcon():
    return Con(VAULT_DB)
