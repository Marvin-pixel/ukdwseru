"""
search.py - Fitur Pencarian Anime untuk Anies (Anime List)

Isi modul:
1. Data        : ambil data dari MyAnimeList API v2 -> list of dictionary
2. Algoritma   : linear search berbobot (relevansi), binary search (prefix),
                 filter, dan merge sort (semuanya ditulis manual)
3. UI Streamlit: halaman Explore (pencarian + filter + sorting + detail)

Dipanggil dari login.py:  page_search(catalog, source)

Client ID MyAnimeList disimpan di config.py atau .streamlit/secrets.toml:
    MAL_CLIENT_ID = "isi_client_id_kamu"
Semua data anime (termasuk tanggal rilis) diambil langsung dari MyAnimeList API;
tidak ada data contoh. Jika Client ID kosong / API gagal, aplikasi menampilkan pesan error.
"""

import html
import io
import re
import runpy
from datetime import date
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from auth import _stretch
from watchlist import dialog_watch_button, toggle_watch, watch_label, watched_ids

MAL_API = "https://api.myanimelist.net/v2"
FIELDS = (
    "id,title,main_picture,alternative_titles,start_date,synopsis,mean,rank,"
    "popularity,genres,num_episodes,status,studios,media_type,start_season,broadcast"
)
STATUS_ID = {
    "finished_airing": "Selesai tayang",
    "currently_airing": "Sedang tayang",
    "not_yet_aired": "Belum tayang",
}
PER_PAGE = 12
MIN_QUERY_API = 3  # MyAnimeList mensyaratkan kata kunci minimal 3 karakter


# =====================================================================
# 1. DATA
# =====================================================================
CONFIG_PATH = Path(__file__).parent / "config.py"


def _config_values() -> dict:
    """Baca config.py langsung dari file (selalu terbaru, tanpa perlu restart)."""
    if not CONFIG_PATH.exists():
        return {}
    try:
        return runpy.run_path(str(CONFIG_PATH))
    except Exception:
        return {}


def _secret(name: str) -> str:
    """Ambil kunci dari config.py dulu; kalau kosong, coba .streamlit/secrets.toml."""
    value = str(_config_values().get(name, "") or "").strip().strip("\"'")
    if value:
        return value
    try:
        return str(st.secrets[name])
    except Exception:
        return ""


def config_report() -> str:
    """Penjelasan singkat kenapa key belum terbaca (untuk pesan peringatan)."""
    if not CONFIG_PATH.exists():
        return f"File config.py TIDAK ditemukan di folder `{CONFIG_PATH.parent}`."
    try:
        values = runpy.run_path(str(CONFIG_PATH))
    except Exception as e:
        return f"config.py ada tapi error: {e}"
    if not str(values.get("MAL_CLIENT_ID", "")).strip():
        return (f"config.py ditemukan (`{CONFIG_PATH}`) tetapi MAL_CLIENT_ID masih kosong. "
                "Isi lalu tekan Ctrl+S.")
    return "Key terisi tetapi tidak terbaca."


def get_client_id() -> str:
    return str(_secret("MAL_CLIENT_ID")).strip()


BULAN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
HARI = {"monday": "Senin", "tuesday": "Selasa", "wednesday": "Rabu", "thursday": "Kamis",
        "friday": "Jumat", "saturday": "Sabtu", "sunday": "Minggu"}
SEASON_ID = {"winter": "Musim Dingin", "spring": "Musim Semi", "summer": "Musim Panas",
             "fall": "Musim Gugur"}


def fmt_date(value: str) -> str:
    """'2026-10-05' -> '5 Okt 2026'. MyAnimeList kadang hanya punya tahun atau tahun-bulan."""
    if not value:
        return "Belum ada jadwal"
    parts = value.split("-")
    try:
        if len(parts) >= 3:
            return f"{int(parts[2])} {BULAN[int(parts[1]) - 1]} {int(parts[0])}"
        if len(parts) == 2:
            return f"{BULAN[int(parts[1]) - 1]} {int(parts[0])}"
        return str(int(parts[0]))
    except (ValueError, IndexError):
        return value


def fmt_broadcast(node: dict | None) -> str:
    """Jadwal tayang mingguan dari MyAnimeList, mis. 'Sabtu 23:00 JST'."""
    if not node:
        return ""
    day = HARI.get(node.get("day_of_the_week", ""), "")
    return f"{day} {node.get('start_time', '')} JST".strip() if day else ""


def current_season(today: date | None = None) -> tuple[int, str]:
    """Musim anime saat ini (winter Jan-Mar, spring Apr-Jun, summer Jul-Sep, fall Okt-Des)."""
    today = today or date.today()
    return today.year, ("winter", "spring", "summer", "fall")[(today.month - 1) // 3]


def normalize_mal(node: dict) -> dict:
    """Ubah JSON MyAnimeList menjadi dictionary sederhana (1 dict = 1 anime)."""
    start = node.get("start_date") or ""
    season = node.get("start_season") or {}
    pic = node.get("main_picture") or {}
    alt = node.get("alternative_titles") or {}
    return {
        "id": node.get("id"),
        "title": node.get("title") or "-",
        "title_en": alt.get("en") or "",
        "title_jp": alt.get("ja") or "",
        "image": pic.get("large") or pic.get("medium"),
        "synopsis": node.get("synopsis") or "",
        "score": node.get("mean") or 0.0,
        "rank": node.get("rank"),
        "popularity": node.get("popularity"),
        "genres": [g["name"] for g in node.get("genres", [])],
        "episodes": node.get("num_episodes") or 0,
        "status": STATUS_ID.get(node.get("status"), node.get("status") or "-"),
        "studio": ", ".join(s["name"] for s in node.get("studios", [])) or "-",
        "type": (node.get("media_type") or "-").upper(),
        "year": int(start[:4]) if start[:4].isdigit() else season.get("year"),
        "start_date": start,
        "broadcast": fmt_broadcast(node.get("broadcast")),
    }


def _mal_get(client_id: str, path: str, params: dict) -> dict:
    r = requests.get(
        f"{MAL_API}{path}",
        params=params,
        headers={"X-MAL-CLIENT-ID": client_id},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=3600, show_spinner="Mengambil data dari MyAnimeList...")
def load_catalog(client_id: str) -> list[dict]:
    """Katalog lokal: 300 teratas ranking 'all' + 300 teratas 'bypopularity'."""
    merged: dict[int, dict] = {}
    for ranking_type in ("all", "bypopularity"):
        for offset in (0, 100, 200):
            data = _mal_get(
                client_id,
                "/anime/ranking",
                {"ranking_type": ranking_type, "limit": 100,
                 "offset": offset, "fields": FIELDS},
            )
            for item in data.get("data", []):
                a = normalize_mal(item["node"])
                merged.setdefault(a["id"], a)
    return list(merged.values())


@st.cache_data(ttl=1800, show_spinner=False)
def api_search(client_id: str, query: str) -> list[dict]:
    """Pencarian judul langsung ke MyAnimeList API (endpoint /anime?q=)."""
    data = _mal_get(client_id, "/anime", {"q": query, "limit": 50, "fields": FIELDS})
    return [normalize_mal(i["node"]) for i in data.get("data", [])]


@st.cache_data(ttl=3600, show_spinner=False)
def load_season(client_id: str, year: int, season: str, limit: int = 12) -> list[dict]:
    """Anime yang tayang pada musim tertentu, langsung dari MyAnimeList (dengan tanggal rilis)."""
    data = _mal_get(client_id, f"/anime/season/{year}/{season}",
                    {"sort": "anime_num_list_users", "limit": limit, "fields": FIELDS})
    return [normalize_mal(i["node"]) for i in data.get("data", [])]


def get_season() -> tuple[list[dict], str]:
    """Mengembalikan (anime musim ini, label musim). Gagal -> daftar kosong, tanpa menghentikan app."""
    year, season = current_season()
    label = f"{SEASON_ID[season]} {year}"
    client_id = get_client_id()
    if not client_id:
        return [], label
    try:
        return load_season(client_id, year, season), label
    except requests.RequestException:
        return [], label


def get_catalog() -> tuple[list[dict], str]:
    """Mengembalikan (katalog, nama_sumber) dari MyAnimeList API. Gagal -> tampil error, app berhenti."""
    client_id = get_client_id()
    if not client_id:
        st.error(f"MAL_CLIENT_ID belum diisi, jadi data anime tidak bisa diambil. {config_report()}")
        st.stop()
    try:
        return load_catalog(client_id), "MyAnimeList API v2"
    except requests.RequestException as e:
        st.error(f"MyAnimeList API gagal ({e}). Periksa Client ID dan koneksi internet.")
        st.stop()


# =====================================================================
# 2. ALGORITMA (ditulis manual, tanpa sorted()/filter() bawaan)
# =====================================================================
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


BIG = 10 ** 9
SORTS = {
    "Paling relevan": None,
    "Paling populer": (lambda a: a["popularity"] or BIG, False),
    "Skor tertinggi": (lambda a: a["score"], True),
    "Peringkat terbaik": (lambda a: a["rank"] or BIG, False),
    "Terbaru": (lambda a: a["start_date"] or str(a["year"] or ""), True),
}


# =====================================================================
# 3. EKSPOR EXCEL
# =====================================================================
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def to_excel(items: list[dict], note: str = "") -> bytes:
    """Sheet 'Anime' (hasil) + sheet 'Ringkasan' (filter, jumlah, rata-rata, genre terbanyak)."""
    df = pd.DataFrame([{
        "Judul": a["title"], "Genre": ", ".join(a["genres"]), "Skor": a["score"],
        "Peringkat": a["rank"], "Popularitas": a["popularity"], "Episode": a["episodes"],
        "Status": a["status"], "Studio": a["studio"], "Tahun": a["year"],
        "Tanggal rilis": fmt_date(a["start_date"]) if a["start_date"] else "",
    } for a in items])
    scores = [a["score"] for a in items if a["score"]]
    counts = genre_counts(items)
    top_genre = max(counts, key=counts.get) if counts else "-"
    summary = pd.DataFrame({
        "Ringkasan": ["Filter/pencarian", "Jumlah hasil", "Skor rata-rata", "Genre terbanyak"],
        "Nilai": [note or "-", len(items),
                  round(sum(scores) / len(scores), 2) if scores else 0, top_genre],
    })
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="Anime", index=False)
        summary.to_excel(w, sheet_name="Ringkasan", index=False)
    return buf.getvalue()


# =====================================================================
# 4. UI STREAMLIT
# =====================================================================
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


def _on_query_change():
    push_history(st.session_state.get("explore_q", ""))


def _go_back():
    """Tombol Kembali: pop pencarian terakhir, tampilkan yang sebelumnya."""
    stack = st.session_state.get("search_stack", [])
    if stack:
        stack.pop()
    st.session_state["explore_q"] = stack[-1] if stack else ""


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
