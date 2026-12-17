import sys
from datetime import date, timedelta
from pathlib import Path
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from modul import (
    render_admin,
    render_auth_portal,
    render_beranda,
    render_katalog,
    render_pengembalian,
    render_pinjam,
)
from modul.helpers import (
    DATA,
    get_accessible_pages,
    go_to,
    load_styles,
    logout_session,
    render_brand_logo,
    render_footer,
    render_user_chip,
    restore_session_from_url,
    sync_auth_cookie,
)
from modul.logic import (
    get_categories,
    load_inventory,
    load_settings,
    load_transactions,
    seed_data,
    update_auth_session_state,
)

st.set_page_config(
    page_title="RuangKampus — Sistem Peminjaman & Fasilitas Kampus",
    page_icon=":material/account_balance:",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def init_state():
    """Siapkan nilai awal session_state dan pulihkan sesi login bila ada."""
    today = date.today()
    defaults = {
        "auth_role": None,
        "auth_user": None,
        "auth_sid": None,
        "page": "Beranda",
        "admin_ok": False,
        "selected_kode": None,
        "catalog_search": "",
        "catalog_category": "Semua",
        "catalog_avail": "Semua Item",
        "cal_start": today,
        "cal_end": today + timedelta(days=7),
        "featured_idx": 0,
        "last_receipt": None,
        "confirm_delete_kode": None,
        "confirm_cancel_tid": None,
        "admin_feedback": None,
        "last_stage_seq": 0,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val

    if st.session_state.admin_ok and st.session_state.auth_role is None:
        st.session_state.auth_role = "admin"

    restore_session_from_url()


def render_topbar(pages):
    """Tampilkan logo, menu navigasi atas, profil aktif, dan tombol keluar."""
    role = st.session_state.get("auth_role")
    user = st.session_state.get("auth_user") or {}
    is_admin = (role == "admin")
    display_name = "Administrator" if is_admin else user.get("nama", "User")
    role_tag = "Admin" if is_admin else user.get("nim", "User")

    nav_left, nav_center, nav_right = st.columns([2.0, 4.8, 2.9], vertical_alignment="center")
    with nav_left:
        render_brand_logo()

    with nav_center:
        with st.container(key="nav_pill_group", horizontal=True, horizontal_alignment="center"):
            for p in pages:
                btn_type = "primary" if st.session_state.page == p else "tertiary"
                if st.button(p, key=f"topnav_{p}", type=btn_type):
                    go_to(p)
                    st.rerun()

    with nav_right:
        with st.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center"):
            render_user_chip(display_name, role_tag, is_admin)
            if st.button("Keluar", key="top_logout_btn", icon=":material/logout:", type="secondary", help="Keluar dari akun"):
                logout_session()
                st.rerun()


def main():
    seed_data(DATA)
    init_state()
    load_styles()

    settings = load_settings(DATA)
    inventory = load_inventory(DATA)
    transactions = load_transactions(DATA)
    categories = get_categories(DATA)

    if st.session_state.auth_role is None:
        if "sid" in st.query_params:
            st.query_params.pop("sid", None)
        render_auth_portal(inventory, categories, settings)
        cookie_sid = ""
    else:
        pages = get_accessible_pages()
        if st.session_state.page not in pages:
            st.session_state.page = pages[0]

        sid = st.session_state.get("auth_sid")
        if sid and st.query_params.get("sid") != sid:
            st.query_params["sid"] = sid
        cookie_sid = sid or ""

        update_auth_session_state(
            DATA, sid, page=st.session_state.page, selected_kode=st.session_state.selected_kode
        )

        halaman = st.session_state.page
        if halaman != "Beranda":
            render_topbar(pages)

        if halaman == "Beranda":
            render_beranda(inventory, transactions, categories, settings)
        elif halaman == "Katalog":
            render_katalog(inventory, categories, settings)
        elif halaman == "Ajukan Pinjam":
            render_pinjam(inventory, settings)
        elif halaman == "Pengembalian":
            render_pengembalian(transactions, settings)
        elif halaman == "Admin" and st.session_state.auth_role == "admin":
            render_admin(inventory, transactions, categories, settings)

    render_footer(settings)
    sync_auth_cookie(cookie_sid)


main()
