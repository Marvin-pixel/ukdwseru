"""
dashboard.py - Halaman Home, Statistics, dan AI Recommendation untuk Anies.

Dipanggil dari login.py (tidak menjalankan apa pun saat di-import).
Data & algoritma (list of dict, merge sort, filter) dipakai dari search.py.
"""

import difflib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import plotly.express as px
import streamlit as st

from auth import _stretch
from search import (FIELDS, SORTS, XLSX_MIME, _mal_get, _secret, filter_anime, fmt_date,
                    genre_counts, get_client_id, get_season, go_to, linear_search, merge_sort,
                    normalize_mal, push_history, render_cards, show_detail, to_excel)
from watchlist import toggle_watch, watch_label, watched_ids

GEMINI_MODEL = "gemini-2.5-flash"
MAX_CANDIDATES = 10  # sesuai proposal: maksimal 10 kandidat dikirim ke AI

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


def top_genres(counts: dict, n: int) -> list[tuple]:
    """n genre terbanyak, diurutkan dengan merge sort buatan sendiri."""
    rows = [{"genre": g, "n": v} for g, v in counts.items()]
    rows = merge_sort(rows, lambda r: r["n"], True)
    return [(r["genre"], r["n"]) for r in rows[:n]]


def _summary_cards(catalog: list[dict]):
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
# HOME
# =====================================================================
def _home_search():
    q = st.session_state.get("home_q", "").strip()
    push_history(q)
    go_to("Explore", explore_q=q)


def page_home(catalog: list[dict]):
    inject_css()
    best = merge_sort(catalog, lambda a: a["score"], True)[0] if catalog else None
    bg = "linear-gradient(120deg,#1b1530 0%,#3b2a73 100%)"
    if best and best["image"]:
        bg = f"linear-gradient(90deg,rgba(14,17,28,.92) 35%,rgba(14,17,28,.35)),url('{best['image']}')"
    st.markdown(
        f"""<div class="hero" style="background-image:{bg}">
        <span class="badge">DUNIA ANIME, DALAM SATU TEMPAT</span>
        <h1>Temukan Anime Favoritmu.</h1>
        <p>Jelajahi ribuan cerita. Temukan yang paling kamu suka.</p></div>""",
        unsafe_allow_html=True)

    box = st.columns([5, 1])
    box[0].text_input("Cari", key="home_q", label_visibility="collapsed",
                      placeholder="Cari judul anime, genre, atau studio...")
    box[1].button("Cari anime", type="primary", on_click=_home_search, **_stretch())

    _summary_cards(catalog)

    st.subheader("Anime populer")
    st.caption("Cerita yang sedang jadi perbincangan.")
    populer = merge_sort(catalog, SORTS["Paling populer"][0])[:6]
    render_cards(populer, "pop", pool=catalog, cols=6)

    season_items, season_label = get_season()
    if season_items:
        st.subheader(f"Tayang {season_label}")
        st.caption("Jadwal rilis langsung dari MyAnimeList.")
        pool = catalog + [a for a in season_items if a["id"] not in {x["id"] for x in catalog}]
        for a in season_items[:6]:
            with st.container(border=True):
                c = st.columns([1, 6, 2])
                if a["image"]:
                    c[0].image(a["image"], width=60)
                when = fmt_date(a["start_date"]) if a["start_date"] else "Belum ada jadwal"
                c[1].markdown(f"**{a['title']}**  \n{' · '.join(a['genres'][:3]) or '-'}")
                c[1].caption(f"Mulai tayang {when}" + (f" · {a['broadcast']}" if a["broadcast"] else ""))
                if c[2].button("Detail", key=f"sea-{a['id']}", **_stretch()):
                    show_detail(a, pool)

    st.subheader("Rating tinggi, cerita tak terlupakan")
    for n, a in enumerate(merge_sort(catalog, lambda x: x["score"], True)[:5], start=1):
        with st.container(border=True):
            c = st.columns([1, 1, 7, 2])
            c[0].markdown(f"<span class='rank'>#{n:02d}</span>", unsafe_allow_html=True)
            if a["image"]:
                c[1].image(a["image"], width=60)
            c[2].markdown(f"**{a['title']}**  \n{' · '.join(a['genres'][:3])}")
            c[3].markdown(f"⭐ **{a['score']}** / 10")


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

    gc, best = _summary_cards(catalog)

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


# =====================================================================
# AI RECOMMENDATION (Gemini + MyAnimeList)
# =====================================================================
FALLBACK_MODELS = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]   # dicoba bila model utama gagal
BUSY_CODES = ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "overloaded")
AUTH_HINTS = ("401", "403", "API key", "API_KEY", "PERMISSION_DENIED", "UNAUTHENTICATED",
              "not supported by this API")
MISSING_HINTS = ("404", "NOT_FOUND", "not found")
_WORKING: dict = {}          # key -> (vertex, model) yang terakhir berhasil, dicoba duluan berikutnya


class GeminiError(Exception):
    """Semua percobaan ke Gemini gagal; .errors berisi alasan tiap percobaan."""

    def __init__(self, errors: list[str]):
        super().__init__(errors[-1] if errors else "Gemini gagal")
        self.errors = errors


@st.cache_resource
def _make_client(api_key: str, vertex: bool):
    """Client Gemini (dibuat sekali). vertex=True untuk key 'AQ.' jenis Agent Platform/Vertex express."""
    from google import genai
    from google.genai import types
    opts = types.HttpOptions(timeout=45_000)
    if vertex:
        return genai.Client(vertexai=True, api_key=api_key, http_options=opts)
    return genai.Client(api_key=api_key, http_options=opts)


def _gen_config(model: str, thinking: bool):
    from google.genai import types
    cfg = dict(response_mime_type="application/json", temperature=0.3)
    if thinking:  # tekan 'thinking' agar balasan JSON tidak terpotong dan lebih cepat
        try:
            if "2.5" in model:
                cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
            elif "gemini-3" in model:
                cfg["thinking_config"] = types.ThinkingConfig(thinking_level="low")
        except Exception:
            pass
    return types.GenerateContentConfig(**cfg)


def _parse_json(text):
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"(\{.*\}|\[.*\])", t, re.S)
        if m:
            return json.loads(m.group(1))
        raise ValueError(f"balasan kosong/bukan JSON: {t[:120]!r}")


def _try_once(client, model: str, prompt: str, thinking: bool):
    """Satu panggilan Gemini -> (jenis, isi). jenis: ok|busy|json|auth|thinking|missing|other."""
    try:
        resp = client.models.generate_content(model=model, contents=prompt,
                                              config=_gen_config(model, thinking))
        return "ok", _parse_json(resp.text)
    except ValueError as e:
        return "json", str(e)
    except Exception as e:
        msg = str(e)
        if thinking and "thinking" in msg.lower():
            return "thinking", msg
        if any(c in msg for c in BUSY_CODES):
            return "busy", msg
        if any(c in msg for c in MISSING_HINTS):
            return "missing", msg
        if any(h in msg for h in AUTH_HINTS):
            return "auth", msg
        return "other", msg


def _generate(prompt: str):
    """
    Panggil Gemini dan kembalikan JSON. Urutan percobaan: jalur Gemini API biasa, lalu (khusus key 'AQ.')
    jalur Vertex/Agent Platform; tiap jalur mencoba model utama lalu model cadangan.
    Gagal semua -> GeminiError berisi seluruh alasan.
    """
    key = str(_secret("GEMINI_API_KEY")).strip()
    if not key:
        raise GeminiError(["GEMINI_API_KEY kosong di config.py"])
    main = str(_secret("GEMINI_MODEL")).strip() or GEMINI_MODEL
    models: list[str] = []
    for m in [main, str(_secret("GEMINI_FALLBACK_MODEL")).strip(), *FALLBACK_MODELS]:
        if m and m not in models:
            models.append(m)
    routes = [False] + ([True] if key.startswith("AQ.") else [])
    attempts = [(v, m) for v in routes for m in models]
    if _WORKING.get(key) in attempts:                    # yang terakhir berhasil, dicoba paling dulu
        attempts.remove(_WORKING[key])
        attempts.insert(0, _WORKING[key])

    errors: list[str] = []
    bad_routes: set = set()
    for vertex, model in attempts:
        if vertex in bad_routes:
            continue
        client = _make_client(key, vertex)
        thinking, tries = True, 0
        while tries < 3:
            tries += 1
            kind, payload = _try_once(client, model, prompt, thinking)
            if kind == "ok":
                _WORKING[key] = (vertex, model)
                return payload
            errors.append(f"[{model}{' · Vertex' if vertex else ''}] {payload[:300]}")
            if kind == "thinking":
                thinking = False
                continue
            if kind in ("busy", "json") and tries < 2:
                if kind == "busy":
                    time.sleep(0.8)
                continue
            if kind == "auth":
                bad_routes.add(vertex)                   # key ditolak di jalur ini -> ganti jalur
            break
    raise GeminiError(errors)


def ask_gemini(prompt: str) -> list[dict]:
    data = _generate(prompt)
    return data if isinstance(data, list) else data.get("recommendations", [])


def gemini_suggest(note: str, genres, yr, min_score) -> list[dict]:
    """Gemini menebak anime dari deskripsi bebas (ciri karakter, kekuatan, latar, alur, slang)."""
    prompt = (
        "Kamu pakar anime. Pengguna mendeskripsikan anime yang ia cari, kemungkinan dengan kata "
        f"samar atau bahasa sehari-hari Indonesia: \"{note}\".\n"
        f"Preferensi tambahan (hanya pertimbangan): genre {genres or 'bebas'}, tahun {yr[0]}-{yr[1]}, "
        f"skor minimal {min_score}.\n"
        "Tebak sampai 5 anime yang paling mungkin dimaksud, urut dari yang paling cocok. "
        "Pertimbangkan ciri khas karakter, kekuatan, latar, dan alur cerita. Gunakan judul PERSIS seperti "
        "di MyAnimeList (judul utama, mis. 'Shingeki no Kyojin', 'One Punch Man'). Hanya anime yang "
        "benar-benar ada. Jika deskripsi samar, tetap beri tebakan terbaikmu.\n"
        'Balas HANYA JSON: {"recommendations": [{"title": "...", '
        '"reason": "alasan singkat 1 kalimat, bahasa Indonesia"}]}')
    data = _generate(prompt)
    recs = data if isinstance(data, list) else data.get("recommendations", [])
    return [r for r in recs if isinstance(r, dict)]


# ---- Mencocokkan judul tebakan AI ke data nyata MyAnimeList
_REMOTE_CACHE: dict[str, list[dict]] = {}   # dictionary cache (tanpa st.* agar aman di thread)


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def _similarity(a: dict, title: str) -> float:
    t = _norm(title)
    best = 0.0
    for f in (a["title"], a["title_en"], a["title_jp"]):
        n = _norm(f)
        if not n or not t:
            continue
        if n == t:
            return 1.0
        r = difflib.SequenceMatcher(None, n, t).ratio()
        if min(len(n), len(t)) >= 6 and (n in t or t in n):
            r = max(r, 0.85)
        best = max(best, r)
    return best


def _remote_search(client_id: str, title: str) -> list[dict]:
    k = _norm(title)
    if k in _REMOTE_CACHE:
        return _REMOTE_CACHE[k]
    try:
        data = _mal_get(client_id, "/anime", {"q": title[:64], "limit": 25, "fields": FIELDS})
        res = [normalize_mal(i["node"]) for i in data.get("data", [])]
    except Exception:
        return []            # gagal tidak disimpan di cache
    _REMOTE_CACHE[k] = res
    return res


def resolve_titles(titles: list[str], catalog: list[dict]) -> list:
    """Judul tebakan AI -> dictionary anime nyata (katalog dulu, lalu MyAnimeList paralel), atau None."""
    local = []
    for t in titles:
        best, score = None, 0.0
        for a in catalog:
            s = _similarity(a, t)
            if s > score:
                best, score = a, s
        local.append((best, score))
    need = [i for i, (_, s) in enumerate(local) if s < 0.8 and len(_norm(titles[i])) >= 3]
    remote: dict[int, list[dict]] = {}
    client_id = get_client_id()
    if need and client_id:
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = {i: ex.submit(_remote_search, client_id, titles[i]) for i in need}
            remote = {i: f.result() for i, f in futs.items()}
    out = []
    for i, t in enumerate(titles):
        best, score = local[i]
        for a in remote.get(i, []):
            s = _similarity(a, t)
            if s > score:
                best, score = a, s
        out.append(best if score >= 0.6 else None)
    return out


# ---- Tampilan
def _build_prompt(genres, yr, min_score, extra, cands) -> str:
    daftar = "\n".join(
        f"- {a['title']} | {', '.join(a['genres'])} | skor {a['score']} | {a['year']} | "
        f"{a['synopsis'][:200]}" for a in cands)
    return (
        "Kamu adalah asisten rekomendasi anime. Preferensi pengguna: "
        f"genre {genres or 'bebas'}, tahun {yr[0]}-{yr[1]}, skor minimal {min_score}. "
        f"Catatan: {extra or '-'}.\n"
        "Pilih 3 judul TERBAIK hanya dari daftar kandidat, dengan alasan singkat "
        "(1-2 kalimat, bahasa Indonesia).\n"
        'Balas HANYA JSON array: [{"title": "<judul persis dari daftar>", "reason": "<alasan>"}]\n'
        f"Kandidat:\n{daftar}")


def _rec_card(a: dict, reason: str, pool: list[dict], key: str):
    with st.container(border=True):
        c = st.columns([1, 4])
        if a["image"]:
            c[0].image(a["image"])
        c[1].markdown(f"**{a['title']}**  \n⭐ {a['score']} · {a['year'] or '-'} · "
                      f"{' · '.join(a['genres'][:3])}")
        if reason:
            c[1].write(reason)
        b = c[1].columns([1, 1, 2])
        if b[0].button("Lihat detail", key=f"{key}-d", **_stretch()):
            show_detail(a, pool)
        b[1].button(watch_label(a["id"], watched_ids()), key=f"{key}-w",
                    on_click=toggle_watch, args=(a,), **_stretch())


def _gemini_problem(e: Exception):
    errors = getattr(e, "errors", [str(e)])
    joined = " ".join(errors)
    if any(c in joined for c in BUSY_CODES) and not any(h in joined for h in AUTH_HINTS):
        st.warning("Server Gemini sedang sibuk. Coba lagi beberapa saat.")
    elif any(h in joined for h in AUTH_HINTS):
        st.warning("Gemini menolak API key. Periksa GEMINI_API_KEY di config.py "
                   "(lihat detail error di bawah).")
    elif any(h in joined for h in MISSING_HINTS):
        st.warning("Nama model tidak ditemukan. Ganti GEMINI_MODEL di config.py, "
                   "misalnya \"gemini-2.5-flash\".")
    else:
        st.warning("Gemini gagal merespons.")
    with st.expander("Detail error Gemini"):
        st.code("\n".join(errors) or str(e))


def _by_description(catalog, pool, note, genres, yr, min_score, has_key):
    """Ada deskripsi: Gemini menebak judul -> dicocokkan ke MyAnimeList -> tampil dengan alasannya."""
    err, recs = None, []
    if not has_key:
        err = GeminiError(["GEMINI_API_KEY kosong di config.py"])
    else:
        with st.spinner("AI sedang mengenali anime yang kamu maksud..."):
            try:
                recs = gemini_suggest(note, genres, yr, min_score)
            except Exception as e:
                err = e

    shown, seen, dropped, known = [], set(), 0, list(catalog)
    titles = [str(r.get("title", "")) for r in recs]
    if titles:
        with st.spinner("Mencocokkan dengan data MyAnimeList..."):
            resolved = resolve_titles(titles, catalog)
        for r, a in zip(recs, resolved):
            if not a or a["id"] in seen:
                continue
            seen.add(a["id"])
            known.append(a)
            if not filter_anime([a], genres, yr, min_score, match_all=False):
                dropped += 1
                continue
            shown.append((a, str(r.get("reason", ""))))
            if len(shown) >= 3:
                break

    if err is not None:
        _gemini_problem(err)
        # cadangan tanpa AI: cari kata dari catatan pada judul/genre/studio/sinopsis
        cand = linear_search(pool, note, require_all=False)[:3]
        if not cand:
            cand = merge_sort(pool, lambda a: a["score"], True)[:3]
        shown = [(a, "") for a in cand]
        st.caption("Menampilkan hasil cadangan tanpa AI (pencocokan kata pada data anime).")
    if dropped:
        st.caption(f"{dropped} tebakan AI disembunyikan oleh filter genre/tahun/skor.")
    if not shown:
        st.info("Belum ada anime yang cocok dengan deskripsimu. Coba deskripsi lain, atau longgarkan "
                "filter genre, tahun, dan skor.")
        return
    st.markdown(f"**Pilihan untukmu** · {len(shown)} anime")
    for i, (a, reason) in enumerate(shown):
        _rec_card(a, reason, known, f"ai-desc-{i}")


def _by_preferences(catalog, pool, genres, yr, min_score, extra, has_key):
    """Tanpa deskripsi: 10 kandidat skor tertinggi dari hasil filter -> Gemini memilih 3 + alasan."""
    cands = merge_sort(pool, lambda a: a["score"], True)[:MAX_CANDIDATES]
    st.markdown(f"**Pilihan untukmu** · {len(cands)} kandidat diseleksi")
    err, recs = None, []
    if not has_key:
        err = GeminiError(["GEMINI_API_KEY kosong di config.py"])
    else:
        with st.spinner("AI sedang memilih..."):
            try:
                recs = ask_gemini(_build_prompt(genres, yr, min_score, extra, cands))
            except Exception as e:
                err = e
    if err is not None:
        _gemini_problem(err)
        st.caption("Menampilkan kandidat teratas tanpa penjelasan AI.")
        for i, a in enumerate(cands[:3]):
            _rec_card(a, "", catalog, f"ai-err-{i}")
        return
    by_title = {a["title"].lower(): a for a in cands}
    by_title.update({a["title_en"].lower(): a for a in cands if a["title_en"]})
    shown = 0
    for r in recs:
        a = by_title.get(str(r.get("title", "")).strip().lower())
        if a and shown < 3:
            _rec_card(a, r.get("reason", ""), catalog, f"ai-rec-{shown}")
            shown += 1
    if shown == 0:
        st.warning("Jawaban AI tidak cocok dengan kandidat. Menampilkan kandidat teratas.")
        for i, a in enumerate(cands[:3]):
            _rec_card(a, "", catalog, f"ai-fb-{i}")


def _diagnose():
    """Tombol uji koneksi Gemini: tampilkan model/jalur yang berhasil atau semua error."""
    key = str(_secret("GEMINI_API_KEY")).strip()
    t0 = time.time()
    try:
        _generate('Balas HANYA JSON: {"ok": true}')
        vertex, model = _WORKING.get(key, (False, "?"))
        st.success(f"Berhasil dalam {time.time() - t0:.1f} dtk · model `{model}` · jalur "
                   f"{'Vertex/Agent Platform' if vertex else 'Gemini API'}")
    except GeminiError as e:
        st.error("Semua percobaan gagal:")
        st.code("\n".join(e.errors))


def page_ai(catalog: list[dict]):
    inject_css()
    st.markdown("<div class='eyebrow'>DIPILIH BERDASARKAN SELERAMU</div>", unsafe_allow_html=True)
    st.title("Cerita berikutnya, lebih personal.")
    st.caption("Beri tahu apa yang kamu suka. Biarkan AI membantu menemukan anime untukmu.")
    st.markdown("<div class='steps'><span><b>1</b>Pilih preferensi</span>"
                "<span><b>2</b>AI mencocokkan cerita</span>"
                "<span><b>3</b>Temukan favorit baru</span></div>", unsafe_allow_html=True)

    options = sorted(genre_counts(catalog))
    # genre kiriman dari halaman detail ("Suka cerita seperti ini?") harus ada di pilihan
    if "ai_genres" in st.session_state:
        st.session_state["ai_genres"] = [g for g in st.session_state["ai_genres"] if g in options]

    left, right = st.columns([1, 2])
    with left:
        with st.container(border=True):
            st.markdown("**Selera animemu**")
            genres = st.multiselect("Genre favorit", options, key="ai_genres")
            yr = st.slider("Preferensi tahun", 1990, 2026, (1990, 2026), key="ai_year")
            min_score = st.slider("Skor minimum", 0.0, 10.0, 7.5, 0.1, key="ai_score")
            extra = st.text_area("Ceritakan anime yang kamu cari (opsional)", key="ai_extra",
                                 placeholder="Contoh: jagoan kepala botak yang kuat banget, "
                                             "tokoh utama badan karet, petualangan di laut...")
            go = st.button("✨ Dapatkan rekomendasi", type="primary", **_stretch())
        with st.expander("Diagnosa Gemini"):
            if st.button("Tes koneksi Gemini", key="ai_diag", **_stretch()):
                _diagnose()

    with right:
        if not go:
            st.info("Pilih preferensi lalu klik tombol untuk mendapatkan rekomendasi.")
            return
        pool = filter_anime(catalog, genres, yr, min_score, match_all=False)
        has_key = bool(str(_secret("GEMINI_API_KEY")).strip())
        note = extra.strip()
        if note:
            _by_description(catalog, pool, note, genres, yr, min_score, has_key)
        elif not pool:
            st.warning("Tidak ada anime yang cocok. Longgarkan filter.")
        else:
            _by_preferences(catalog, pool, genres, yr, min_score, extra, has_key)
