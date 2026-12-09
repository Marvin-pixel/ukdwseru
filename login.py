"""
login.py - Titik masuk aplikasi Anies. Jalankan:  streamlit run login.py

Alur: require_login() -> sidebar menu -> halaman (Home, Explore, Watchlist, Statistics, AI Recommendation)
"""

from pathlib import Path

import streamlit as st

from auth import current_user, logout_button, require_login
from ai_recommendation import page_ai
from explore import page_search
from home import page_home
from mal_api import get_catalog
from stats import page_stats
from watchlist import page_watchlist, show_flash

LOGO_PATH = Path(__file__).parent / "logo.png"

st.set_page_config(
    page_title="Anies - Anime List",
    page_icon=str(LOGO_PATH) if LOGO_PATH.exists() else "🎌",
    layout="wide",
)

# Wajib sebelum konten apa pun: belum login -> tampil form login lalu berhenti.
require_login()
show_flash()

# ---- Mulai dari sini hanya dilihat user yang sudah login ----
if LOGO_PATH.exists():
    st.sidebar.image(str(LOGO_PATH), width=120)
else:
    st.sidebar.markdown("## anies")
logout_button()

page = st.sidebar.radio("Menu", ["Home", "Explore", "Watchlist", "Statistics", "AI Recommendation"], key="menu")

catalog, source = get_catalog()
st.sidebar.caption(f"Sumber data: {source}")
st.sidebar.caption(f"Halo, {current_user()['username']} 👋")

if page == "Home":
    page_home(catalog)
elif page == "Explore":
    page_search(catalog, source)
elif page == "Watchlist":
    page_watchlist(catalog)
elif page == "Statistics":
    page_stats(catalog)
else:
    page_ai(catalog)
