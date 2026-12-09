"""
searching.py - SEARCHING: linear search berbobot (relevansi judul > genre > studio > sinopsis)
dan binary search prefix untuk saran judul. Ditulis manual.
"""

import re

from algorithms import merge_sort


def _token_score(a: dict, t: str) -> int:
    """Skor kecocokan satu kata kunci terhadap satu anime (0 = tidak cocok)."""
    best = 0
    for field in ("title", "title_en", "title_jp"):
        text = a.get(field, "").lower()
        if not text:
            continue
        if text == t:
            best = max(best, 100)                              # judul persis
        elif text.startswith(t):
            best = max(best, 80)                               # awal judul
        elif any(w.startswith(t) for w in text.replace(":", " ").split()):
            best = max(best, 60)                               # awal salah satu kata
        elif t in text:
            best = max(best, 40)                               # ada di dalam judul
    if best == 0:
        for g in a.get("genres", []):
            gl = g.lower()
            if gl == t or gl.startswith(t):
                best = max(best, 30)                           # genre
        if best == 0 and t in a.get("studio", "").lower():
            best = 25                                          # studio
        if best == 0 and t in set(re.findall(r"[a-z0-9]+", a.get("synopsis", "").lower())):
            best = 10                                          # kata di sinopsis
    return best


def linear_search(items: list[dict], query: str, remote_ids: set | None = None,
                  require_all: bool = True) -> list[dict]:
    """
    Linear search berbobot: setiap anime diberi skor relevansi (judul > genre > studio > sinopsis),
    lalu diurutkan dengan merge sort. require_all=True -> semua kata harus cocok.
    """
    tokens = re.findall(r"\w+", query.lower())
    if not tokens:
        return list(items)
    remote_ids = remote_ids or set()
    rows = []
    for a in items:
        scores = [_token_score(a, t) for t in tokens]
        ok = all(s > 0 for s in scores) if require_all else any(s > 0 for s in scores)
        total = sum(scores) if ok else (1 if a["id"] in remote_ids else 0)
        if total:
            rows.append({"key": (total, a["score"]), "anime": a})
    rows = merge_sort(rows, lambda r: r["key"], reverse=True)
    return [r["anime"] for r in rows]


def build_title_index(items: list[dict]) -> list[dict]:
    """Indeks judul terurut (untuk binary search)."""
    return merge_sort([{"t": a["title"].lower(), "anime": a} for a in items], lambda r: r["t"])


def binary_search_prefix(index: list[dict], prefix: str) -> list[dict]:
    """Binary search: cari posisi pertama judul >= prefix, lalu kumpulkan yang berawalan sama."""
    p = prefix.lower()
    lo, hi = 0, len(index)
    while lo < hi:
        mid = (lo + hi) // 2
        if index[mid]["t"] < p:
            lo = mid + 1
        else:
            hi = mid
    out = []
    while lo < len(index) and index[lo]["t"].startswith(p):
        out.append(index[lo]["anime"])
        lo += 1
    return out
