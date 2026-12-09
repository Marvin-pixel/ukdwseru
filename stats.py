"""
stats.py - STATISTIK: kartu ringkasan, grafik genre, scatter skor vs popularitas.
"""

import pandas as pd
import plotly.express as px
import streamlit as st

from algorithms import genre_counts, merge_sort, top_genres
from auth import _stretch
from common import go_to, inject_css
from export_excel import XLSX_MIME, to_excel


def summary_cards(catalog: list[dict]):
    gc = genre_counts(catalog)
    scores = [a["score"] for a in catalog if a["score"]]
    best = merge_sort(catalog, lambda a: a["score"], True)[0] if catalog else None
    m = st.columns(4)
    m[0].metric("Anime dalam katalog", f"{len(catalog):,}")
    m[1].metric("Genre untuk dijelajahi", len(gc))
    m[2].metric("Skor tertinggi", max(scores) if scores else 0,
                help=best["title"] if best else None)
    m[3].metric("Rata-rata skor", round(sum(scores) / len(scores), 2) if scores else 0)
    return gc, best



# =====================================================================
# STATISTICS
# =====================================================================
def page_stats(catalog: list[dict]):
    inject_css()
    head = st.columns([4, 1])
    head[0].markdown("<div class='eyebrow'>DI BALIK SETIAP CERITA</div>", unsafe_allow_html=True)
    head[0].title("Dunia anime dalam angka.")
    head[0].caption("Kenali genre favorit komunitas dan bandingkan skor anime dalam katalog.")
    head[1].markdown("<div style='height:2rem'></div>", unsafe_allow_html=True)
    head[1].download_button("⬇️ Ekspor Excel", to_excel(catalog, "seluruh katalog"),
                            "anies_katalog.xlsx", XLSX_MIME, **_stretch())

    gc, best = summary_cards(catalog)

    c1, c2 = st.columns(2)
    with c1:  # Visualisasi 1: grafik batang jumlah anime per genre
        df = pd.DataFrame(top_genres(gc, 8), columns=["Genre", "Jumlah"]).iloc[::-1]
        fig = px.bar(df, x="Jumlah", y="Genre", orientation="h", text="Jumlah",
                     title="Genre paling banyak dijelajahi",
                     color_discrete_sequence=["#a78bfa"])
        fig.update_traces(textposition="outside")
        st.plotly_chart(fig, key="chart_genre")
    with c2:  # Visualisasi 2: scatter popularitas vs skor
        df = pd.DataFrame([{"Judul": a["title"], "Skor": a["score"],
                            "Peringkat popularitas": a["popularity"]}
                           for a in catalog if a["score"] and a["popularity"]])
        fig = px.scatter(df, x="Peringkat popularitas", y="Skor", hover_name="Judul",
                         title="Skor vs popularitas (kecil = lebih populer)",
                         color_discrete_sequence=["#a78bfa"])
        fig.update_xaxes(autorange="reversed")
        st.plotly_chart(fig, key="chart_scatter")

    if gc:
        name, n = top_genres(gc, 1)[0]
        with st.container(border=True):
            s = st.columns([3, 1])
            s[0].markdown(f"**Sekilas dari katalog**  \n**{name}** memimpin dengan {n:,} judul. "
                          "Biarkan AI membantu memilih cerita berikutnya.")
            s[1].button("Coba rekomendasi AI →", on_click=go_to, args=("AI Recommendation",),
                        **_stretch())

