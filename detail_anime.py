"""
detail_anime.py - DETAIL ANIME: dialog detail, anime sebanding, dan kartu poster
(kartu memiliki tombol 'Lihat detail' + 'Watchlist').
"""

import html

import streamlit as st

from algorithms import merge_sort
from auth import _stretch
from common import go_to
from mal_api import fmt_date
from watchlist import dialog_watch_button, toggle_watch, watch_label, watched_ids


def similar_anime(a: dict, pool: list[dict], n: int = 3) -> list[dict]:
    """Anime sebanding dari data lokal: paling banyak genre sama, lalu skor tertinggi."""
    mine = set(a["genres"])
    rows = []
    for b in pool:
        if b["id"] == a["id"]:
            continue
        overlap = len(mine & set(b["genres"]))
        if overlap:
            rows.append({"rank": overlap * 100 + b["score"], "anime": b})
    rows = merge_sort(rows, lambda r: r["rank"], reverse=True)
    return [r["anime"] for r in rows[:n]]


@st.dialog("Detail anime", width="large")
def show_detail(a: dict, pool: list[dict]):
    c1, c2 = st.columns([1, 2])
    with c1:
        if a["image"]:
            st.image(a["image"])
        else:
            st.markdown("## 🎬")
    with c2:
        st.subheader(a["title"])
        if a["title_en"] or a["title_jp"]:
            st.caption(" · ".join(x for x in (a["title_en"], a["title_jp"]) if x))
        st.markdown(" ".join(f"`{g}`" for g in a["genres"]) or "-")
        m = st.columns(3)
        m[0].metric("Skor", a["score"] or "-")
        m[1].metric("Peringkat", f"#{a['rank']}" if a["rank"] else "-")
        m[2].metric("Popularitas", f"#{a['popularity']}" if a["popularity"] else "-")
        st.markdown(f"**Tipe:** {a['type']} · **Episode:** {a['episodes'] or '?'} · "
                    f"**Tahun:** {a['year'] or '-'}")
        st.markdown(f"**Tanggal rilis:** {fmt_date(a['start_date'])}"
                    + (f" · **Jadwal tayang:** {a['broadcast']}" if a["broadcast"] else ""))
        st.markdown(f"**Studio:** {a['studio']} · **Status:** {a['status']}")
    st.markdown("**Sinopsis**")
    st.write(a["synopsis"] or "Tidak ada sinopsis.")

    dialog_watch_button(a)
    st.button("✨ Suka cerita seperti ini? Cari rekomendasi AI", key=f"dlg-ai-{a['id']}",
              on_click=go_to, args=("AI Recommendation",), kwargs={"ai_genres": a["genres"]},
              **_stretch())

    mirip = similar_anime(a, pool)
    if mirip:
        st.markdown("**Cerita lain untuk kamu**")
        for col, b in zip(st.columns(len(mirip)), mirip):
            with col:
                if b["image"]:
                    st.image(b["image"])
                st.caption(f"**{b['title']}**  \n⭐ {b['score'] or '-'}")


def _poster_html(a: dict) -> str:
    badge = f"<span class='pc-badge'>★ {a['score']:.1f}</span>" if a["score"] else ""
    img = (f"<img src='{html.escape(a['image'])}' loading='lazy'>" if a["image"]
           else "<div class='noimg'>🎬</div>")
    genres = html.escape(" · ".join(a["genres"][:2]) or "-")
    when = fmt_date(a["start_date"]) if a["start_date"] else (a["year"] or "-")
    meta = html.escape(f"{a['type']} · {when}")
    return (f"<div class='pc'><div class='pc-img'>{img}{badge}</div>"
            f"<div class='pc-title'>{html.escape(a['title'])}</div>"
            f"<div class='pc-meta'>{genres}</div><div class='pc-meta'>{meta}</div></div>")


def render_cards(items: list[dict], prefix: str, pool: list[dict] | None = None, cols: int = 4):
    """Kartu poster + tombol Lihat detail + tombol Watchlist."""
    pool = pool if pool is not None else items
    ids = watched_ids()
    for i in range(0, len(items), cols):
        row = st.columns(cols)
        for col, a in zip(row, items[i:i + cols]):
            with col:
                st.markdown(_poster_html(a), unsafe_allow_html=True)
                if st.button("Lihat detail", key=f"{prefix}-{a['id']}", **_stretch()):
                    show_detail(a, pool)
                st.button(watch_label(a["id"], ids), key=f"{prefix}-wl-{a['id']}",
                          on_click=toggle_watch, args=(a,), **_stretch())
