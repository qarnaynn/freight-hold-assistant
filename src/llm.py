import hashlib
import json
import time
import uuid
from datetime import datetime
import numpy as np
from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT, LLM_PRICE_IN, LLM_PRICE_OUT, EMBEDDING_MODEL, LOGS, PROMPTS, ROOT
from db import con
import privacy as P

c = con()
c.executescript("""
create table if not exists llm_cache(h text primary key, out text, at text);
create table if not exists traces(id text primary key, at text, prompt text, version text, model text, tin int, tout int, ms int, ok int, err text, cost real);
""")
c.commit()
_client = None
_emb = None
state = {"fails": 0, "open_until": 0}


class Blocked(Exception):
    pass


def prompt(name):
    p = sorted(PROMPTS.glob(f"{name}_v*.txt"))[-1]
    return p.read_text(), p.stem.split("_v")[-1]


def client():
    global _client
    if _client is None and LLM_API_KEY:
        from openai import OpenAI
        _client = OpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL, timeout=LLM_TIMEOUT, max_retries=0)
    return _client


def available():
    return bool(LLM_API_KEY) and time.time() > state["open_until"]


def log(rec):
    with open(LOGS / "masked_run_log.jsonl", "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def chat_json(name, data, validate=None, tries=3):
    system, version = prompt(name)
    user = json.dumps(data, ensure_ascii=False, default=str)
    leak = P.leaks(system + user)
    if leak:
        log({"at": datetime.now().isoformat(), "prompt": name, "blocked": True, "kinds": sorted({k for k, _ in leak})})
        raise Blocked(f"privacy gateway blocked the call ({len(leak)} item(s))")
    h = hashlib.sha256(f"{LLM_MODEL}|{name}|{version}|{user}".encode()).hexdigest()
    r = c.execute("select out from llm_cache where h=?", (h,)).fetchone()
    if r:
        return json.loads(r[0]), {"cached": True, "version": version}
    if not available():
        return None, {"error": "model unavailable", "version": version}
    err = None
    for i in range(tries):
        rid = uuid.uuid4().hex[:12]
        t = time.time()
        try:
            resp = client().chat.completions.create(model=LLM_MODEL, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], response_format={"type": "json_object"})
            txt = resp.choices[0].message.content
            out = json.loads(txt)
            if validate:
                problem = validate(out)
                if problem:
                    raise ValueError("validation: " + problem)
            if P.leaks(txt):
                raise ValueError("output contained personal data")
            u = resp.usage
            cost = (u.prompt_tokens * LLM_PRICE_IN + u.completion_tokens * LLM_PRICE_OUT) / 1e6
            c.execute("insert into traces values(?,?,?,?,?,?,?,?,?,?,?)", (rid, datetime.now().isoformat(), name, version, LLM_MODEL, u.prompt_tokens, u.completion_tokens, int((time.time() - t) * 1000), 1, None, cost))
            c.execute("insert or replace into llm_cache values(?,?,?)", (h, json.dumps(out), datetime.now().isoformat()))
            c.commit()
            log({"id": rid, "at": datetime.now().isoformat(), "prompt": name, "version": version, "model": LLM_MODEL, "in": json.loads(user), "out": out, "tin": u.prompt_tokens, "tout": u.completion_tokens, "ms": int((time.time() - t) * 1000)})
            state["fails"] = 0
            return out, {"id": rid, "version": version, "tin": u.prompt_tokens, "tout": u.completion_tokens}
        except Exception as e:
            err = f"{type(e).__name__}: {str(e)[:200]}"
            c.execute("insert into traces values(?,?,?,?,?,?,?,?,?,?,?)", (rid, datetime.now().isoformat(), name, version, LLM_MODEL, 0, 0, int((time.time() - t) * 1000), 0, P.mask(err), 0))
            c.commit()
            time.sleep(min(8, 1.5 * 2 ** i))
    state["fails"] += 1
    if state["fails"] >= 3:
        state["open_until"] = time.time() + 120
    return None, {"error": err, "version": version}


def embedder():
    global _emb
    if _emb is None:
        from fastembed import TextEmbedding
        _emb = TextEmbedding(EMBEDDING_MODEL, cache_dir=str(ROOT / "models"))
    return _emb


def embed(texts):
    for t in texts:
        if P.leaks(t):
            raise Blocked("unmasked personal data in text to embed")
    v = np.array(list(embedder().embed(list(texts))), dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)
