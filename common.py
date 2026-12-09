"""
common.py - Helper UI bersama: CSS, navigasi antar-menu, dan riwayat pencarian (stack).
Tidak mengimpor modul halaman lain, jadi aman dipakai semua modul.
"""

import streamlit as st

_CSS = """
<style>
.block-container{padding-top:1.2rem;max-width:1250px}
.brand{font-size:1.5rem;font-weight:800;display:flex;align-items:center;gap:.55rem;margin-top:.25rem}
.brand .dot{background:#a78bfa;color:#0c0c14;border-radius:8px;width:30px;height:30px;
display:inline-flex;align-items:center;justify-content:center;font-weight:900}
.eyebrow{color:#a78bfa;font-size:.72rem;letter-spacing:.12em;font-weight:700;margin-bottom:-.6rem}
[data-testid="stMetric"]{background:#14141f;border:1px solid #23233a;border-radius:14px;padding:.9rem 1.1rem}
[data-testid="stMetricValue"]{font-size:2rem;font-weight:700}
.hero{padding:2.6rem 2.4rem;border-radius:20px;margin:1rem 0;color:#fff;
background-size:cover;background-position:center 25%;}
.hero h1{margin:.2rem 0 .4rem 0;font-size:2.8rem;color:#fff;line-height:1.1}
.hero p{margin:0;opacity:.85}
.hero .badge{display:inline-block;padding:.2rem .65rem;border-radius:6px;font-size:.7rem;
background:rgba(167,139,250,.25);color:#c4b5fd;letter-spacing:.06em}
.rank{color:#a78bfa;font-weight:700}
.pc{margin-bottom:.35rem}
.pc-img{position:relative;aspect-ratio:2/3;border-radius:12px;overflow:hidden;background:#1b1b2b}
.pc-img img{width:100%;height:100%;object-fit:cover;display:block}
.pc-img .noimg{height:100%;display:flex;align-items:center;justify-content:center;font-size:2.5rem;
background:linear-gradient(160deg,#1b1530,#3b2a73)}
.pc-badge{position:absolute;top:8px;right:8px;background:rgba(0,0,0,.7);color:#fde68a;
padding:2px 8px;border-radius:8px;font-size:.75rem;font-weight:700}
.pc-title{font-weight:700;margin-top:.5rem;font-size:.92rem;line-height:1.25;
display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;min-height:2.3em}
.pc-meta{font-size:.74rem;opacity:.6}
.steps{display:flex;gap:.6rem;margin:.3rem 0 1rem 0}
.steps span{flex:1;background:#14141f;border:1px solid #23233a;border-radius:10px;
padding:.55rem .8rem;font-size:.82rem}
.steps b{color:#a78bfa;margin-right:.4rem}
.footer{opacity:.55;font-size:.8rem;margin-top:1rem}
</style>
"""


def inject_css():
    st.markdown(_CSS, unsafe_allow_html=True)



def go_to(menu: str, **state):
    """Dipakai sebagai on_click: pindah menu + isi state widget halaman tujuan."""
    st.session_state["menu"] = menu
    st.session_state.update(state)


def push_history(q: str):
    """STACK riwayat pencarian: setiap pencarian baru di-push."""
    q = q.strip()
    stack = st.session_state.setdefault("search_stack", [])
    if q and (not stack or stack[-1] != q):
        stack.append(q)
