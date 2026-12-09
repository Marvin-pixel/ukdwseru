"""
algorithms.py - Algoritma manual (tanpa sorted()/filter() bawaan):
merge sort, filter, penghitung genre, dan SORTS. (Searching ada di searching.py)
Murni Python, tidak bergantung pada Streamlit.
"""


def merge_sort(items: list, key, reverse: bool = False) -> list:
    """Merge sort (stabil). Kompleksitas O(n log n)."""
    if len(items) <= 1:
        return list(items)
    mid = len(items) // 2
    left = merge_sort(items[:mid], key, reverse)
    right = merge_sort(items[mid:], key, reverse)

    out, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        if reverse:
            take_left = key(left[i]) >= key(right[j])
        else:
            take_left = key(left[i]) <= key(right[j])
        if take_left:
            out.append(left[i])
            i += 1
        else:
            out.append(right[j])
            j += 1
    return out + left[i:] + right[j:]


def filter_anime(items: list[dict], genres: list, yr: tuple, min_score: float,
                 match_all: bool = True) -> list[dict]:
    """Filter genre (semua / salah satu), rentang tahun, dan skor minimum."""
    out = []
    for a in items:
        if genres:
            have = set(a["genres"])
            ok = all(g in have for g in genres) if match_all else any(g in have for g in genres)
            if not ok:
                continue
        if a["year"] and not (yr[0] <= a["year"] <= yr[1]):
            continue
        if a["score"] < min_score:
            continue
        out.append(a)
    return out


def genre_counts(items: list[dict]) -> dict:
    """Dictionary penghitung frekuensi genre."""
    counts: dict[str, int] = {}
    for a in items:
        for g in a["genres"]:
            counts[g] = counts.get(g, 0) + 1
    return counts


BIG = 10 ** 9
SORTS = {
    "Paling relevan": None,
    "Paling populer": (lambda a: a["popularity"] or BIG, False),
    "Skor tertinggi": (lambda a: a["score"], True),
    "Peringkat terbaik": (lambda a: a["rank"] or BIG, False),
    "Terbaru": (lambda a: a["start_date"] or str(a["year"] or ""), True),
}


def top_genres(counts: dict, n: int) -> list[tuple]:
    """n genre terbanyak, diurutkan dengan merge sort buatan sendiri."""
    rows = [{"genre": g, "n": v} for g, v in counts.items()]
    rows = merge_sort(rows, lambda r: r["n"], True)
    return [(r["genre"], r["n"]) for r in rows[:n]]


