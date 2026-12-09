"""
watchlist.py - Fitur Watchlist untuk Anies (Anime List)

Isi modul:
1. Struktur data : singly linked list (Node + WatchlistLinkedList), ditulis manual
2. Data          : simpan/hapus/ubah status lewat storage.py (SQLite, per akun)
3. UI Streamlit  : halaman Watchlist + helper tombol tambah/hapus

Dipanggil dari login.py:  page_watchlist(catalog)

Catatan perbaikan (layar putih saat tambah watchlist dari dialog Detail):
- st.toast tidak lagi dipanggil langsung di dalam callback. Pesan disimpan di
  session_state["_flash"] lalu ditampilkan oleh show_flash() pada rerun penuh.
- Tombol di dalam dialog memakai dialog_watch_button(): toggle, lalu st.rerun()
  supaya dialog tertutup dan label tombol di kartu ikut ter-update.
"""

import json

import streamlit as st

import storage
from auth import _stretch, current_user
from export_watchlist import to_excel_watchlist

STATUSES = ["Ingin ditonton", "Sedang ditonton", "Selesai"]
DEFAULT_STATUS = STATUSES[0]


# =====================================================================
# 1. STRUKTUR DATA: SINGLY LINKED LIST
# =====================================================================
class Node:
    """Satu simpul: menyimpan satu item watchlist dan penunjuk ke simpul berikutnya."""

    __slots__ = ("item", "next")

    def __init__(self, item: dict):
        self.item = item
        self.next: "Node | None" = None


class WatchlistLinkedList:
    """
    Linked list untuk watchlist satu user.
    Setiap item: {"anime": <dict anime>, "status": str, "added_at": str}

    - append  : O(1)  (lewat pointer tail)
    - remove  : O(n)  (telusuri sambil mengingat simpul sebelumnya)
    - find    : O(n)
    - to_list : O(n)
    """

    def __init__(self):
        self.head: Node | None = None
        self.tail: Node | None = None
        self.size = 0

    def __len__(self) -> int:
        return self.size

    def __iter__(self):
        cur = self.head
        while cur is not None:
            yield cur.item
            cur = cur.next

    def append(self, item: dict) -> None:
        node = Node(item)
        if self.head is None:
            self.head = self.tail = node
        else:
            self.tail.next = node
            self.tail = node
        self.size += 1

    def find(self, anime_id: int) -> "dict | None":
        cur = self.head
        while cur is not None:
            if cur.item["anime"]["id"] == anime_id:
                return cur.item
            cur = cur.next
        return None

    def remove(self, anime_id: int) -> bool:
        prev, cur = None, self.head
        while cur is not None:
            if cur.item["anime"]["id"] == anime_id:
                if prev is None:
                    self.head = cur.next
                else:
                    prev.next = cur.next
                if cur is self.tail:
                    self.tail = prev
                self.size -= 1
                return True
            prev, cur = cur, cur.next
        return False

    def to_list(self) -> list[dict]:
        return [item for item in self]


# =====================================================================
# 2. DATA (per akun)
# =====================================================================
def _uid() -> int:
    return current_user()["id"]


def load_watchlist() -> WatchlistLinkedList:
    """Baca watchlist user yang sedang login dari database menjadi linked list."""
    ll = WatchlistLinkedList()
    for row in storage.get_watch_rows(_uid()):
        try:
            anime = json.loads(row["data"])
        except ValueError:
            continue
        ll.append({"anime": anime, "status": row["status"], "added_at": row["added_at"]})
    return ll


def watched_ids() -> set:
    return {item["anime"]["id"] for item in load_watchlist()}


def add_to_watchlist(anime: dict, status: str = DEFAULT_STATUS) -> bool:
    return storage.add_watch(_uid(), anime["id"], status, json.dumps(anime))


def remove_from_watchlist(anime_id: int) -> None:
    storage.remove_watch(_uid(), anime_id)


def set_status(anime_id: int, status: str) -> None:
    if status in STATUSES:
        storage.set_watch_status(_uid(), anime_id, status)


def _flash(msg: str) -> None:
    """Simpan pesan; ditampilkan oleh show_flash() pada rerun berikutnya."""
    st.session_state["_flash"] = msg


def show_flash() -> None:
    """Panggil SEKALI per rerun di halaman utama (login.py), sebelum menu dirender."""
    msg = st.session_state.pop("_flash", None)
    if msg:
        st.toast(msg)


def toggle_watch(anime: dict) -> None:
    """Tambah jika belum ada, hapus jika sudah ada. Aman dipakai sebagai on_click
    maupun dipanggil langsung (tidak memanggil st.toast di sini)."""
    if anime["id"] in watched_ids():
        remove_from_watchlist(anime["id"])
        _flash(f"{anime['title']} dihapus dari Watchlist")
    else:
        add_to_watchlist(anime)
        _flash(f"{anime['title']} ditambahkan ke Watchlist")


def watch_label(anime_id: int, ids: set) -> str:
    return "✓ Di Watchlist" if anime_id in ids else "＋ Watchlist"


def dialog_watch_button(anime: dict) -> None:
    """Tombol watchlist untuk DI DALAM @st.dialog (dipakai di detail_anime.show_detail).

    Setelah toggle, st.rerun() menutup dialog dan menyegarkan seluruh halaman,
    jadi label tombol di kartu belakang dialog ikut benar.
    """
    in_list = anime["id"] in watched_ids()
    label = "✓ Di Watchlist (klik untuk hapus)" if in_list else "＋ Tambah ke Watchlist"
    if st.button(label, key=f"dlg-wl-{anime['id']}", type="primary", **_stretch()):
        toggle_watch(anime)
        st.rerun()


# =====================================================================
# 3. UI STREAMLIT
# =====================================================================
def _on_status_change(anime_id: int, key: str):
    set_status(anime_id, st.session_state[key])


def _on_remove(anime: dict):
    remove_from_watchlist(anime["id"])
    _flash(f"{anime['title']} dihapus dari Watchlist")


def page_watchlist(catalog: list[dict]):
    # import di sini agar tidak melingkar (detail_anime.py memakai watchlist.py)
    from algorithms import merge_sort
    from common import go_to, inject_css
    from detail_anime import show_detail
    from export_excel import XLSX_MIME

    inject_css()
    st.markdown("<div class='eyebrow'>YANG INGIN KAMU TONTON</div>", unsafe_allow_html=True)
    st.title("Watchlist-mu.")
    st.caption("Simpan anime dari halaman Explore atau Home, lalu tandai sudah sampai mana kamu menontonnya.")

    items = load_watchlist().to_list()

    counts = {s: 0 for s in STATUSES}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    m = st.columns(4)
    m[0].metric("Total watchlist", len(items))
    for col, s in zip(m[1:], STATUSES):
        col.metric(s, counts.get(s, 0))

    if not items:
        with st.container(border=True):
            s = st.columns([3, 1])
            s[0].markdown("**Watchlist masih kosong.**  \nTekan tombol **＋ Watchlist** pada kartu "
                          "atau halaman detail anime untuk menyimpannya di sini.")
            s[1].button("Jelajahi anime →", on_click=go_to, args=("Explore",), **_stretch())
        return

    sorts = {
        "Terakhir ditambahkan": (lambda it: it["added_at"], True),
        "Pertama ditambahkan": (lambda it: it["added_at"], False),
        "Skor tertinggi": (lambda it: it["anime"]["score"], True),
        "Judul A-Z": (lambda it: it["anime"]["title"].lower(), False),
    }
    bar = st.columns([4, 2, 1.5])
    show = bar[0].radio("Tampilkan", ["Semua"] + STATUSES, horizontal=True,
                        label_visibility="collapsed", key="wl_filter")
    sort_by = bar[1].selectbox("Urutkan", list(sorts), label_visibility="collapsed", key="wl_sort")

    shown = [it for it in items if show == "Semua" or it["status"] == show]
    keyfn, rev = sorts[sort_by]
    shown = merge_sort(shown, keyfn, rev)

    bar[2].download_button("⬇️ Ekspor Excel", to_excel_watchlist(shown), "anies_watchlist.xlsx",
                           XLSX_MIME, disabled=not shown, **_stretch())

    if not shown:
        st.info(f"Belum ada anime dengan status “{show}”.")
        return

    pool = catalog + [it["anime"] for it in items if it["anime"]["id"] not in {a["id"] for a in catalog}]
    for it in shown:
        a = it["anime"]
        with st.container(border=True):
            c = st.columns([1, 5, 2.4, 1.3])
            if a["image"]:
                c[0].image(a["image"], width=70)
            else:
                c[0].markdown("## 🎬")
            c[1].markdown(f"**{a['title']}**  \n⭐ {a['score'] or '-'} · {a['year'] or '-'} · "
                          f"{' · '.join(a['genres'][:3]) or '-'}")
            c[1].caption(f"Ditambahkan {it['added_at'][:10]}")
            key = f"wl-status-{a['id']}"
            c[2].selectbox("Status", STATUSES, index=STATUSES.index(it["status"]),
                           key=key, label_visibility="collapsed",
                           on_change=_on_status_change, args=(a["id"], key))
            if c[3].button("Detail", key=f"wl-detail-{a['id']}", **_stretch()):
                show_detail(a, pool)
            c[3].button("Hapus", key=f"wl-del-{a['id']}", on_click=_on_remove, args=(a,),
                        **_stretch())