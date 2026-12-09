"""
explore.py - EXPLORE (pencarian + FILTER): kata kunci, filter genre/tahun/skor, sorting,
riwayat pencarian (stack), saran judul (binary search), dan tombol ekspor Excel.
"""

import requests
import streamlit as st

from algorithms import SORTS, filter_anime, genre_counts, merge_sort
from auth import _stretch
from common import push_history
from detail_anime import render_cards
from export_excel import XLSX_MIME, to_excel
from mal_api import api_search, get_client_id
from searching import binary_search_prefix, build_title_index, linear_search

PER_PAGE = 12
MIN_QUERY_API = 3  # MyAnimeList mensyaratkan kata kunci minimal 3 karakter


def _on_query_change():
    push_history(st.session_state.get("explore_q", ""))


def _go_back():
    """Tombol Kembali: pop pencarian terakhir, tampilkan yang sebelumnya."""
    stack = st.session_state.get("search_stack", [])
    if stack:
        stack.pop()
    st.session_state["explore_q"] = stack[-1] if stack else ""


def page_search(catalog: list[dict], source: str):
    """Halaman Explore: pencarian + filter + sorting + detail + riwayat (stack) + ekspor Excel."""
    st.markdown("<div class='eyebrow'>SELURUH DUNIA ANIME</div>", unsafe_allow_html=True)
    st.title("Jelajahi cerita tanpa batas.")
    st.caption("Dari petualangan epik sampai kisah sehari-hari. Anime berikutnya menantimu.")

    stack = st.session_state.get("search_stack", [])
    box = st.columns([6, 1.2, 1.2] if stack else [6, 1.2])
    q = box[0].text_input("Cari", key="explore_q", label_visibility="collapsed",
                          placeholder="Cari judul anime, genre, atau studio...",
                          on_change=_on_query_change).strip()
    box[1].button("Cari anime", type="primary", **_stretch())
    if stack:
        box[2].button("← Kembali", on_click=_go_back, **_stretch(),
                      help=f"Riwayat: {' › '.join(stack[-5:])}")

    # --- Katalog lokal + hasil pencarian API (tanpa duplikat, kunci = id)
    pool = {a["id"]: a for a in catalog}
    remote_ids = set()
    if len(q) >= MIN_QUERY_API:
        try:
            for a in api_search(get_client_id(), q):
                remote_ids.add(a["id"])
                pool.setdefault(a["id"], a)
        except requests.RequestException as e:
            st.warning(f"Pencarian API gagal, memakai data lokal. ({e})")
    pool = list(pool.values())

    left, right = st.columns([1, 3.2])
    years = [a["year"] for a in pool if a["year"]] or [1990, 2026]
    y_min, y_max = min(years), max(years)
    with left, st.container(border=True):
        st.markdown("**Filter anime**")
        genres = st.multiselect("Genre", sorted(genre_counts(pool)))
        yr = st.slider("Tahun rilis", y_min, y_max, (y_min, y_max)) if y_min < y_max else (y_min, y_max)
        min_score = st.slider("Skor minimum", 0.0, 10.0, 0.0, 0.1)

    with right:
        top = st.columns([3, 1.3, 2])
        sort_by = top[2].selectbox("Urutkan", list(SORTS), label_visibility="collapsed")

    # --- Searching -> Filtering -> Sorting
    result = linear_search(pool, q, remote_ids)
    result = filter_anime(result, genres, yr, min_score)
    if SORTS[sort_by] is not None:
        keyfn, rev = SORTS[sort_by]
        result = merge_sort(result, keyfn, rev)

    with right:
        top[0].markdown(f"**{len(result):,} anime ditemukan**")
        note = f"kata kunci='{q}', genre={genres or 'semua'}, tahun={yr}, skor>={min_score}"
        top[1].download_button("⬇️ Ekspor Excel", to_excel(result, note), "anies_hasil.xlsx",
                               XLSX_MIME, disabled=not result, **_stretch())

        if not result:
            st.info("Tidak ada hasil. Coba kata kunci lain atau longgarkan filter.")
            if q:
                saran = binary_search_prefix(build_title_index(pool), q[:3])[:5]
                if saran:
                    st.markdown("**Mungkin maksud kamu:** " + ", ".join(a["title"] for a in saran))
            return

        pages = -(-len(result) // PER_PAGE)
        page = st.number_input("Halaman", 1, pages, 1) if pages > 1 else 1
        start = (page - 1) * PER_PAGE
        render_cards(result[start:start + PER_PAGE], "exp", pool=pool, cols=4)
        st.caption(f"Menampilkan {start + 1}-{min(start + PER_PAGE, len(result))} "
                   f"dari {len(result):,} anime · halaman {page}/{pages}")
