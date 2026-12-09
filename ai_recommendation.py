"""
ai_recommendation.py - REKOMENDASI AI: Gemini menebak/menyeleksi anime, lalu dicocokkan ke data
MyAnimeList. Termasuk klien Gemini (fallback model), pencocokan judul, dan halaman page_ai.
"""

import difflib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import streamlit as st

from algorithms import filter_anime, genre_counts, merge_sort
from searching import linear_search
from auth import _stretch
from common import inject_css
from detail_anime import show_detail
from mal_api import FIELDS, _mal_get, _secret, get_client_id, normalize_mal
from watchlist import toggle_watch, watch_label, watched_ids

GEMINI_MODEL = "gemini-3.5-flash-lite"
MAX_CANDIDATES = 10  # sesuai proposal: maksimal 10 kandidat dikirim ke AI

FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.1-flash-lite"]   # dicoba bila model utama gagal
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


def _generate_raw(prompt: str):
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


def _generate(prompt: str):
    """
    Seperti _generate_raw, tapi jawabannya disimpan per sesi. Streamlit menjalankan ulang halaman
    setiap ada klik (mis. 'Lihat detail'); tanpa cache, Gemini akan dipanggil lagi setiap kali.
    """
    cache = st.session_state.setdefault("ai_cache", {})
    if prompt not in cache:
        try:
            cache[prompt] = ("ok", _generate_raw(prompt))
        except GeminiError as e:
            cache[prompt] = ("err", e)
    kind, value = cache[prompt]
    if kind == "err":
        raise value
    return value


def ask_gemini(prompt: str) -> list[dict]:
    data = _generate(prompt)
    return data if isinstance(data, list) else data.get("recommendations", [])


def gemini_suggest(note: str, genres, yr, min_score, limit: int = 15):
    """
    Gemini menebak anime dari deskripsi bebas (ciri karakter, kekuatan, latar, alur, slang).
    Mengembalikan (daftar rekomendasi, daftar kata kunci pencarian bahasa Inggris/Jepang).
    """
    prompt = (
        "Kamu pakar anime. Pengguna mendeskripsikan anime yang ia cari, kemungkinan dengan kata "
        f"samar atau bahasa sehari-hari Indonesia: \"{note}\".\n"
        f"Preferensi tambahan (hanya pertimbangan): genre {genres or 'bebas'}, tahun {yr[0]}-{yr[1]}, "
        f"skor minimal {min_score}.\n"
        f"Sebutkan sampai {limit} anime yang cocok, urut dari yang paling cocok. Jika deskripsi berupa "
        "tema umum (mis. raja iblis / isekai / sekolah), berikan SEBANYAK MUNGKIN anime berbeda yang "
        "bertema itu, bukan hanya satu atau dua. Pertimbangkan ciri khas karakter, kekuatan, latar, dan "
        "alur cerita. Gunakan judul PERSIS seperti di MyAnimeList (judul utama, mis. 'Shingeki no Kyojin'). "
        "Hanya anime yang benar-benar ada.\n"
        "Selain itu, beri 3-6 kata kunci pencarian pendek (bahasa Inggris/Jepang romaji, mis. "
        "'demon lord', 'maou', 'maou-sama') yang cocok dipakai untuk mencari judul-judul bertema sama.\n"
        'Balas HANYA JSON: {"recommendations": [{"title": "...", '
        '"reason": "alasan singkat 1 kalimat, bahasa Indonesia"}], "keywords": ["..."]}')
    data = _generate(prompt)
    if isinstance(data, list):
        recs, kws = data, []
    else:
        recs, kws = data.get("recommendations", []), data.get("keywords", [])
    recs = [r for r in recs if isinstance(r, dict)]
    kws = [str(k).strip() for k in kws if str(k).strip()][:6]
    return recs, kws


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


def keyword_candidates(keywords: list[str], catalog: list[dict]) -> list[dict]:
    """
    Cari anime bertema sama lewat kata kunci: cocokkan ke katalog lokal (judul + sinopsis),
    lalu ke MyAnimeList (paralel, tiap kata kunci). Hasil digabung tanpa duplikat.
    """
    kws = [k.lower() for k in keywords if len(k.strip()) >= 3]
    if not kws:
        return []
    found: dict = {}
    for a in catalog:
        text = " ".join((a["title"], a["title_en"], a["title_jp"], a["synopsis"])).lower()
        if any(k in text for k in kws):
            found[a["id"]] = a
    client_id = get_client_id()
    if client_id:
        with ThreadPoolExecutor(max_workers=5) as ex:
            futs = [ex.submit(_remote_search, client_id, k) for k in kws]
            for f in futs:
                for a in f.result():
                    found.setdefault(a["id"], a)
    return list(found.values())


# ---- Tampilan
def _build_prompt(genres, yr, min_score, extra, cands, limit=3) -> str:
    daftar = "\n".join(
        f"- {a['title']} | {', '.join(a['genres'])} | skor {a['score']} | {a['year']} | "
        f"{a['synopsis'][:200]}" for a in cands)
    return (
        "Kamu adalah asisten rekomendasi anime. Preferensi pengguna: "
        f"genre {genres or 'bebas'}, tahun {yr[0]}-{yr[1]}, skor minimal {min_score}. "
        f"Catatan: {extra or '-'}.\n"
        f"Pilih {limit} judul TERBAIK hanya dari daftar kandidat, dengan alasan singkat "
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
                   "misalnya \"gemini-3.5-flash\".")
    else:
        st.warning("Gemini gagal merespons.")
    with st.expander("Detail error Gemini"):
        st.code("\n".join(errors) or str(e))


def _by_description(catalog, pool, note, genres, yr, min_score, has_key, limit):
    """Ada deskripsi: Gemini menebak judul -> dicocokkan ke MyAnimeList -> tampil dengan alasannya."""
    err, recs, kws = None, [], []
    if not has_key:
        err = GeminiError(["GEMINI_API_KEY kosong di config.py"])
    else:
        with st.spinner("AI sedang mengenali anime yang kamu maksud..."):
            try:
                recs, kws = gemini_suggest(note, genres, yr, min_score, limit)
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
            if len(shown) >= limit:
                break

    # lengkapi dengan anime lain yang bertema sama (kata kunci), urut skor tertinggi
    if err is None and kws and len(shown) < limit:
        with st.spinner("Mencari anime lain yang bertema sama..."):
            extra = keyword_candidates(kws, catalog)
        extra = [a for a in extra if a["id"] not in seen]
        known.extend(extra)
        extra = filter_anime(extra, genres, yr, min_score, match_all=False)
        for a in merge_sort(extra, lambda a: a["score"], True):
            if len(shown) >= limit:
                break
            seen.add(a["id"])
            shown.append((a, "Bertema serupa dengan yang kamu cari."))

    if err is not None:
        _gemini_problem(err)
        # cadangan tanpa AI: cari kata dari catatan pada judul/genre/studio/sinopsis
        cand = linear_search(pool, note, require_all=False)[:limit]
        if not cand:
            cand = merge_sort(pool, lambda a: a["score"], True)[:limit]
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


def _by_preferences(catalog, pool, genres, yr, min_score, extra, has_key, limit):
    """Tanpa deskripsi: 10 kandidat skor tertinggi dari hasil filter -> Gemini memilih 3 + alasan."""
    cands = merge_sort(pool, lambda a: a["score"], True)[:max(MAX_CANDIDATES, limit * 2)]
    st.markdown(f"**Pilihan untukmu** · {len(cands)} kandidat diseleksi")
    err, recs = None, []
    if not has_key:
        err = GeminiError(["GEMINI_API_KEY kosong di config.py"])
    else:
        with st.spinner("AI sedang memilih..."):
            try:
                recs = ask_gemini(_build_prompt(genres, yr, min_score, extra, cands, limit))
            except Exception as e:
                err = e
    if err is not None:
        _gemini_problem(err)
        st.caption("Menampilkan kandidat teratas tanpa penjelasan AI.")
        for i, a in enumerate(cands[:limit]):
            _rec_card(a, "", catalog, f"ai-err-{i}")
        return
    by_title = {a["title"].lower(): a for a in cands}
    by_title.update({a["title_en"].lower(): a for a in cands if a["title_en"]})
    shown = 0
    for r in recs:
        a = by_title.get(str(r.get("title", "")).strip().lower())
        if a and shown < limit:
            _rec_card(a, r.get("reason", ""), catalog, f"ai-rec-{shown}")
            shown += 1
    if shown == 0:
        st.warning("Jawaban AI tidak cocok dengan kandidat. Menampilkan kandidat teratas.")
        for i, a in enumerate(cands[:limit]):
            _rec_card(a, "", catalog, f"ai-fb-{i}")


def _diagnose():
    """Tombol uji koneksi Gemini: tampilkan model/jalur yang berhasil atau semua error."""
    key = str(_secret("GEMINI_API_KEY")).strip()
    t0 = time.time()
    try:
        _generate_raw('Balas HANYA JSON: {"ok": true}')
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
            limit = st.slider("Jumlah rekomendasi", 3, 30, 12, key="ai_limit")
            extra = st.text_area("Ceritakan anime yang kamu cari (opsional)", key="ai_extra",
                                 placeholder="Contoh: jagoan kepala botak yang kuat banget, "
                                             "tokoh utama badan karet, petualangan di laut...")
            go = st.button("✨ Dapatkan rekomendasi", type="primary", **_stretch())
        with st.expander("Diagnosa Gemini"):
            if st.button("Tes koneksi Gemini", key="ai_diag", **_stretch()):
                _diagnose()

    with right:
        if go:  # tombol ditekan = minta hasil baru; simpan pilihan agar hasil tidak hilang saat klik 'Lihat detail'
            st.session_state["ai_cache"] = {}
            st.session_state["ai_params"] = dict(genres=list(genres), yr=tuple(yr), min_score=min_score,
                                                 limit=limit, extra=extra)
        params = st.session_state.get("ai_params")
        if not params:
            st.info("Pilih preferensi lalu klik tombol untuk mendapatkan rekomendasi.")
            return
        genres, yr, min_score = params["genres"], params["yr"], params["min_score"]
        limit, extra = params["limit"], params["extra"]
        pool = filter_anime(catalog, genres, yr, min_score, match_all=False)
        has_key = bool(str(_secret("GEMINI_API_KEY")).strip())
        note = extra.strip()
        if note:
            _by_description(catalog, pool, note, genres, yr, min_score, has_key, limit)
        elif not pool:
            st.warning("Tidak ada anime yang cocok. Longgarkan filter.")
        else:
            _by_preferences(catalog, pool, genres, yr, min_score, extra, has_key, limit)
