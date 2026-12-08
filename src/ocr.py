import json
import sys
import numpy as np
import pymupdf
from config import EXPORTS, COMPANY, VAULT

CACHE = VAULT / "ocr_cache.json"
_eng = None


def engine():
    global _eng
    if _eng is None:
        from rapidocr_onnxruntime import RapidOCR
        _eng = RapidOCR()
    return _eng


def score(res):
    if not res:
        return 0, 0
    conf = float(np.mean([r[2] for r in res]))
    return sum(float(r[2]) * len(r[1]) for r in res), conf


def ocr_page(page):
    pix = page.get_pixmap(dpi=200)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3].copy()
    best = None
    for rot in (0, 90, 270, 180):
        res, _ = engine()(np.ascontiguousarray(np.rot90(img, rot // 90)))
        sc, conf = score(res)
        if best is None or sc > best[0]:
            best = (sc, conf, rot, res)
        if rot == 0 and conf > 0.9 and len(res or []) > 8:
            wide = sum(1 for r in res if (r[0][1][0] - r[0][0][0]) > (r[0][3][1] - r[0][0][1]))
            if wide > len(res) * 0.7:
                break
    sc, conf, rot, res = best
    lines = sorted(res or [], key=lambda r: (round(r[0][0][1] / 25), r[0][0][0]))
    return {"text": "\n".join(r[1] for r in lines), "conf": round(conf, 3), "rot": rot, "method": "ocr"}


def read_pdf(path, cache):
    key = f"{path.name}:{path.stat().st_size}"
    if key in cache:
        return cache[key]
    out = []
    doc = pymupdf.open(path)
    for p in doc:
        t = p.get_text().strip()
        if len(t) > 40:
            out.append({"text": t, "conf": 1.0, "rot": 0, "method": "text"})
        else:
            out.append(ocr_page(p))
    cache[key] = out
    return out


def load():
    return json.loads(CACHE.read_text()) if CACHE.exists() else {}


def run(folders):
    cache = load()
    files = [f for d in folders for f in sorted(d.glob("*.pdf"))]
    for i, f in enumerate(files):
        read_pdf(f, cache)
        if i % 20 == 0:
            CACHE.write_text(json.dumps(cache))
            print(i, len(files), f.name, flush=True)
    CACHE.write_text(json.dumps(cache))


if __name__ == "__main__":
    run([EXPORTS / "documents", COMPANY / "closed_cases", COMPANY / "procedures"])
