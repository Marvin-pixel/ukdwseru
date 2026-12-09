"""
export_watchlist.py - EXPORT Watchlist: ekspor watchlist pengguna ke Excel (.xlsx).
"""

import io

import pandas as pd


def to_excel_watchlist(items: list[dict]) -> bytes:
    rows = []
    for it in items:
        a = it["anime"]
        rows.append({
            "Judul": a["title"], "Status": it["status"], "Genre": ", ".join(a["genres"]),
            "Skor": a["score"], "Episode": a["episodes"], "Studio": a["studio"],
            "Tahun": a["year"], "Ditambahkan": it["added_at"].replace("T", " "),
        })
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame(rows).to_excel(w, sheet_name="Watchlist", index=False)
    return buf.getvalue()
