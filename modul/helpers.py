import base64
import html
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import streamlit as st

from modul.logic import (
    cancel_transaction,
    create_auth_session,
    delete_auth_session,
    delete_item,
    get_auth_session,
    money,
)

# =============================================================================
# 1. PATH, KONSTANTA HALAMAN & KOMPONEN CUSTOM
# =============================================================================
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA = ROOT_DIR
ASSETS = ROOT_DIR / "assets"
CSS_FILE = ROOT_DIR / "css" / "style.css"
UPLOADS = ASSETS / "uploads"

USER_PAGES = ["Beranda", "Katalog", "Ajukan Pinjam", "Pengembalian"]
ADMIN_PAGES = ["Beranda", "Katalog", "Ajukan Pinjam", "Pengembalian", "Admin"]
IMAGE_PRESETS = {
    "library": ("photo_library.jpg", "card_library.svg"),
    "lab": ("photo_lab.jpg", "card_lab.svg"),
    "facility": ("photo_facility.jpg", "card_facility.svg"),
}

_SESSION_COOKIE = st.components.v1.declare_component(
    "rk_session_cookie",
    path=str(ASSETS / "session_cookie"),
)
_SWIPE_CALENDAR = st.components.v1.declare_component(
    "rk_swipe_range_calendar",
    path=str(ASSETS / "range_calendar"),
)
_EDITORIAL_STAGE = st.components.v1.declare_component(
    "rk_editorial_stage",
    path=str(ASSETS / "editorial_stage"),
)


def editorial_hero_stage(payload):
    """Tampilkan panggung hero arsitektural utama dan kembalikan event klik UI."""
    return _EDITORIAL_STAGE(key="rk_editorial_stage_hero", data=payload, default=None)


def date_range_calendar(key, start_date, end_date, min_date=None, max_days=14, booked_map=None):
    """Tampilkan kalender seret dua bulan dan kembalikan (tanggal_mulai, tanggal_selesai)."""
    min_d = min_date or date.today()
    safe_start = max(min_d, start_date)
    safe_end = max(safe_start, end_date)
    if (safe_end - safe_start).days > max_days:
        safe_end = safe_start + timedelta(days=max_days)

    payload = {
        "start": safe_start.isoformat(),
        "end": safe_end.isoformat(),
        "min_date": min_d.isoformat(),
        "today": date.today().isoformat(),
        "max_days": int(max_days),
        "booked_map": booked_map or {},
    }

    result = _SWIPE_CALENDAR(
        key=key,
        data=payload,
        default={"start": safe_start.isoformat(), "end": safe_end.isoformat()},
    )

    selected = getattr(result, "range", None) if result is not None else None
    if selected is None and isinstance(result, dict):
        selected = result

    if isinstance(selected, dict):
        try:
            s = date.fromisoformat(str(selected.get("start", ""))[:10])
            e = date.fromisoformat(str(selected.get("end", ""))[:10])
            if e < s:
                return e, s
            return s, e
        except ValueError:
            pass
    return safe_start, safe_end


# =============================================================================
# 2. NAVIGASI & SESI LOGIN PERSISTEN
# =============================================================================
def get_accessible_pages():
    if st.session_state.get("auth_role") == "admin":
        return ADMIN_PAGES
    return USER_PAGES


def go_to(page, kode=None, category=None, search=None, avail=None):
    st.session_state.page = page
    if kode is not None:
        st.session_state.selected_kode = kode
    if category is not None:
        st.session_state.catalog_category = category
    if search is not None:
        st.session_state.catalog_search = search
    if avail is not None:
        st.session_state.catalog_avail = avail


def sync_auth_cookie(sid=""):
    _SESSION_COOKIE(sid=sid, key="rk_session_cookie_sync", default=None)


def login_session(role, user=None, page="Beranda"):
    sid = create_auth_session(DATA, role, user, page=page)
    st.session_state.auth_role = role
    st.session_state.auth_user = user
    st.session_state.admin_ok = (role == "admin")
    st.session_state.auth_sid = sid
    st.session_state.page = page
    st.query_params["sid"] = sid


def restore_session_from_url():
    if st.session_state.get("auth_role") is not None:
        return
    qp_sid = st.query_params.get("sid")
    cookie_sid = st.context.cookies.get("rk_sid")

    sid = None
    entry = None
    for candidate in (qp_sid, cookie_sid):
        if candidate:
            found = get_auth_session(DATA, candidate)
            if found and found.get("role") in ("user", "admin"):
                sid = candidate
                entry = found
                break

    if not entry:
        if "sid" in st.query_params:
            st.query_params.pop("sid", None)
        return

    role = entry["role"]
    st.session_state.auth_role = role
    st.session_state.auth_user = entry.get("user")
    st.session_state.admin_ok = (role == "admin")
    st.session_state.auth_sid = sid
    allowed = ADMIN_PAGES if role == "admin" else USER_PAGES
    if entry.get("page") in allowed:
        st.session_state.page = entry["page"]
    if entry.get("selected_kode"):
        st.session_state.selected_kode = entry["selected_kode"]


def logout_session():
    sid = st.session_state.get("auth_sid") or st.query_params.get("sid") or st.context.cookies.get("rk_sid")
    delete_auth_session(DATA, sid)
    st.query_params.pop("sid", None)
    st.session_state.auth_role = None
    st.session_state.auth_user = None
    st.session_state.admin_ok = False
    st.session_state.auth_sid = None
    st.session_state.page = "Beranda"
    st.session_state.last_receipt = None


# =============================================================================
# 3. TEMA CSS, GAMBAR & FORMAT TANGGAL
# =============================================================================
@st.cache_data(ttl=3600)
def read_data_uri(file_path):
    path = Path(file_path)
    if not path.exists():
        return ""
    mime_map = {
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    mime = mime_map.get(path.suffix.lower(), "application/octet-stream")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _preset_uri(preset_key):
    for fname in IMAGE_PRESETS.get(preset_key, ("photo_facility.jpg", "card_facility.svg")):
        fpath = ASSETS / fname
        if fpath.exists():
            return read_data_uri(str(fpath))
    return ""


def hero_photo_uri():
    hero_photo = ASSETS / "hero_campus_photo.jpg"
    hero_path = hero_photo if hero_photo.exists() else (ASSETS / "hero_campus.svg")
    return read_data_uri(str(hero_path))


def load_styles():
    css = CSS_FILE.read_text(encoding="utf-8")
    css = css.replace("{{HERO_URI}}", hero_photo_uri())
    css = css.replace("{{STORY_URI}}", read_data_uri(str(ASSETS / "card_story.svg")))
    st.html(f"<style>{css}</style>")


def resolve_item_image_uri(gambar, kategori):
    val = str(gambar or "").strip()
    if val.startswith(("http://", "https://", "data:")):
        return val
    if val in IMAGE_PRESETS:
        return _preset_uri(val)
    if val:
        norm_val = val.replace("\\", "/")
        for candidate in (DATA / norm_val, UPLOADS / norm_val):
            if candidate.exists():
                return read_data_uri(str(candidate))
    k_low = str(kategori).lower()
    if "buku" in k_low or "pustaka" in k_low:
        return _preset_uri("library")
    if "lab" in k_low or "alat" in k_low:
        return _preset_uri("lab")
    return _preset_uri("facility")


def save_uploaded_image(uploaded_file, kode):
    UPLOADS.mkdir(parents=True, exist_ok=True)
    ext = Path(uploaded_file.name).suffix.lower() or ".png"
    safe_chars = []
    for ch in str(kode).upper():
        if ch.isalnum() or ch in ("-", "_"):
            safe_chars.append(ch)
    safe_code = "".join(safe_chars) or "ITEM"
    target = UPLOADS / f"{safe_code}{ext}"
    target.write_bytes(uploaded_file.getbuffer())
    return str(target.relative_to(DATA)).replace("\\", "/")


def resolve_form_image(uploaded, preset, url_text, kode, fallback=""):
    if uploaded is not None:
        return save_uploaded_image(uploaded, kode)
    if preset in ("URL gambar kustom", "URL kustom"):
        return url_text.strip()
    if preset in IMAGE_PRESETS:
        return preset
    return fallback


def time_greeting():
    offset_mins = getattr(st.context, "timezone_offset", None)
    if isinstance(offset_mins, (int, float)):
        now = datetime.now(timezone.utc) - timedelta(minutes=int(offset_mins))
    else:
        now = datetime.now()
    hour = now.hour
    if hour < 11:
        return "Selamat pagi"
    if hour < 15:
        return "Selamat siang"
    if hour < 18:
        return "Selamat sore"
    return "Selamat malam"


def category_badge_style(kategori):
    k_low = str(kategori).lower()
    if "buku" in k_low or "pustaka" in k_low:
        return "#ECE7F6", "#4A3478"
    if "lab" in k_low or "alat" in k_low:
        return "#ECE9E2", "#23211E"
    return "#F6ECDC", "#7C5221"


def condition_badge(kondisi):
    if kondisi == "Maintenance":
        return "#FDECEC", "#A62828"
    if kondisi == "Terbatas":
        return "#FEF5E4", "#8D5B14"
    return "#E5F2EB", "#1F5B3D"


def format_id_date(iso_str):
    months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    try:
        dt = date.fromisoformat(str(iso_str)[:10])
        return f"{dt.day} {months[dt.month - 1]} {dt.year}"
    except ValueError:
        return str(iso_str)


# =============================================================================
# 4. KOMPONEN TAMPILAN BERSAMA
# =============================================================================
def render_brand_logo():
    st.html(
        """
        <div style="display:flex;align-items:center;gap:10px;padding:4px 0;">
            <div style="width:34px;height:34px;border-radius:10px;background:#161B1E;color:#FFFFFF;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:14px;letter-spacing:-0.8px;">RK</div>
            <div style="font-size:12px;font-weight:700;letter-spacing:2.4px;color:#171C20;text-transform:uppercase;">RUANG KAMPUS</div>
        </div>
        """
    )


def render_user_chip(display_name, role_tag, is_admin):
    parts = display_name.split()
    initials = "AD" if is_admin else ("".join(p[0].upper() for p in parts[:2]) or "US")
    first_name = parts[0] if parts else display_name
    avatar_cls = "rk-user-avatar is-admin" if is_admin else "rk-user-avatar"
    st.html(
        f"""
        <div class="rk-user-chip">
            <span class="{avatar_cls}">{html.escape(initials)}</span>
            <div style="line-height:1.15;padding-right:2px;">
                <div style="font-size:11.5px;font-weight:700;color:#171C20;">{html.escape(first_name)}</div>
                <div style="font-size:9.5px;color:#6B7379;">{html.escape(role_tag)}</div>
            </div>
        </div>
        """
    )


def render_footer(settings):
    st.html(
        f"""
        <div style="border-top:1px solid #E2DDD2;margin-top:38px;padding-top:16px;display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;color:#6B7379;font-size:11.5px;">
            <span>RUANGKAMPUS · {html.escape(settings['campus_name'])}</span>
            <span>{html.escape(settings['unit_name'])} · Sistem Layanan & Peminjaman Kampus</span>
        </div>
        """
    )


def section_header(title, subtitle="", eyebrow="RUANGKAMPUS"):
    sub_html = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    eyebrow_html = f'<div class="rk-section-eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""
    words = str(title).split()
    if len(words) >= 3:
        split_at = len(words) // 2
        lead = html.escape(" ".join(words[:split_at]))
        accent = html.escape(" ".join(words[split_at:]))
        title_html = f"{lead} <em>{accent}</em>"
    else:
        title_html = html.escape(title)
    st.html(f'<div class="rk-section-head">{eyebrow_html}<h3>{title_html}</h3>{sub_html}</div>')


def render_arch_kpi_strip(items):
    """Tampilkan bar metrik arsitektural bergaya bento dengan pemisah vertikal tipis."""
    cols_html = []
    for title, value, sub in items:
        cols_html.append(
            f"""
            <div class="rk-kpi-cell">
                <div class="rk-kpi-kicker">{html.escape(str(title))}</div>
                <div class="rk-kpi-val">{html.escape(str(value))}</div>
                <div class="rk-kpi-sub">{html.escape(str(sub))}</div>
            </div>
            """
        )
    cols_css = f"repeat({max(1, len(items))}, minmax(0, 1fr))"
    st.html(f'<div class="rk-kpi-strip" style="grid-template-columns:{cols_css};">{"".join(cols_html)}</div>')


def render_item_spotlight(sel_row):
    img_uri = resolve_item_image_uri(sel_row["gambar"], sel_row["kategori"])
    cat_bg, cat_fg = category_badge_style(sel_row["kategori"])
    cond_bg, cond_fg = condition_badge(sel_row["kondisi"])
    st.html(
        f"""
        <div class="rk-spotlight-banner">
            <img src="{img_uri}" alt="{html.escape(sel_row['nama'])}" class="rk-spotlight-thumb">
            <div style="flex:1;min-width:200px;">
                <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:5px;">
                    <span class="rk-badge" style="background:{cat_bg};color:{cat_fg};">{html.escape(sel_row['kategori'])}</span>
                    <span class="rk-badge" style="background:{cond_bg};color:{cond_fg};">{int(sel_row['stok'])} unit siap</span>
                    <span style="font-family:monospace;font-size:11px;color:#7D766D;">{html.escape(sel_row['kode'])}</span>
                </div>
                <div class="rk-serif" style="font-size:26px;font-weight:600;color:#191816;line-height:1.05;">{html.escape(sel_row['nama'])}</div>
                <div style="font-size:12px;color:#5C574F;margin-top:3px;">{html.escape(sel_row['lokasi'] or 'Kampus')} · Maksimal pinjam {int(sel_row['maks_hari'])} hari · {html.escape(sel_row['keterangan'] or 'Tersedia untuk kegiatan akademik.')}</div>
            </div>
        </div>
        """
    )


def render_payment_summary_box(item_name, qty, dur_display, bill_days, fee_rate, total_fee):
    st.html(
        f"""
        <div style="background:#FAF8F4;border:1px solid #E2DDD2;border-radius:14px;padding:12px 14px;margin-bottom:10px;">
            <div style="font-size:12px;color:#6B7379;display:flex;justify-content:space-between;margin-bottom:4px;">
                <span>{int(qty)}× {html.escape(item_name)}</span>
                <span>{html.escape(dur_display)}</span>
            </div>
            <div style="font-size:12px;color:#6B7379;display:flex;justify-content:space-between;margin-bottom:6px;">
                <span>Tarif layanan ({bill_days}h × {money(fee_rate)})</span>
                <span>{money(total_fee)}</span>
            </div>
            <div style="border-top:1px solid #E2DDD2;padding-top:6px;display:flex;justify-content:space-between;align-items:center;">
                <span style="font-size:13px;font-weight:700;color:#171C20;">Total Pembayaran</span>
                <span style="font-size:18px;font-weight:800;color:#23211E;">{money(total_fee)}</span>
            </div>
        </div>
        """
    )


def render_item_card(row, key_prefix, selected_kode=None, detailed=False):
    """Tampilkan kartu fasilitas beserta bar stok. Mengembalikan True jika tombol ditekan."""
    kode_r = str(row["kode"])
    stok_val = int(row["stok"])
    can_pick = stok_val > 0 and row["kondisi"] != "Maintenance"
    is_sel = detailed and selected_kode == kode_r
    badge_bg, badge_fg = category_badge_style(row["kategori"])
    cond_bg, cond_fg = condition_badge(row["kondisi"])
    img_uri = resolve_item_image_uri(row["gambar"], row["kategori"])

    pct = 0 if not can_pick else min(100, max(18, int(stok_val / 15 * 100)))
    fill_cls = "is-out" if not can_pick else ("is-low" if stok_val <= 2 else "")
    sel_tag = '<span class="rk-badge" style="background:#23211E;color:#FAF8F5;">Dipilih</span>' if is_sel else ""

    with st.container(border=True, height="stretch"):
        st.html(
            f"""
            <div class="rk-card-media">
                <img src="{img_uri}" alt="{html.escape(row['nama'])}" style="height:{'136px' if detailed else '128px'};">
                <span class="rk-card-chip">{html.escape(kode_r if detailed else f"Maks {int(row['maks_hari'])}h")}</span>
                <div class="rk-card-overlay-title">{html.escape(row['nama'])}</div>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:6px;">
                <span class="rk-badge" style="background:{badge_bg};color:{badge_fg};">{html.escape(row['kategori'])}</span>
                <span class="rk-badge" style="background:{cond_bg};color:{cond_fg};">{html.escape(row['kondisi'])}</span>
                {sel_tag}
            </div>
            <div style="font-size:12px;color:#5E656B;line-height:1.42;min-height:34px;margin-bottom:8px;">
                {html.escape(row['keterangan'] or 'Fasilitas penunjang kegiatan akademik.')}
            </div>
            <div style="font-size:11.5px;color:#3E4850;display:flex;justify-content:space-between;align-items:center;">
                <span>{html.escape(row['lokasi'] or 'Kampus')}</span>
                <b style="color:#23211E;">{stok_val} unit siap</b>
            </div>
            <div class="rk-stock-track"><div class="rk-stock-fill {fill_cls}" style="width:{pct}%;"></div></div>
            """
        )
        st.write("")
        if can_pick:
            btn_label = "Pinjam fasilitas ini" if detailed else "Pinjam sekarang"
        else:
            btn_label = "Tidak tersedia"
        btn_icon = ":material/arrow_forward:" if detailed else ":material/calendar_month:"
        btn_type = "primary" if (detailed and is_sel) else "secondary"

        return st.button(
            btn_label,
            key=f"{key_prefix}_{kode_r}",
            type=btn_type,
            disabled=not can_pick,
            icon=btn_icon,
            width="stretch",
        )


# =============================================================================
# 5. MODAL DIALOG & POPUP NOTIFIKASI
# =============================================================================
@st.dialog("Panduan peminjaman fasilitas", width="medium")
def show_guide_dialog(settings):
    st.markdown(
        f"""
        Ikuti alur singkat berikut untuk meminjam buku, perangkat lab, atau fasilitas di **{settings['campus_name']}**:

        1. **Cari & pilih fasilitas** di menu **Katalog** atau langsung lewat bilah pencarian cepat.
        2. **Pilih rentang tanggal** di halaman **Ajukan Pinjam** dengan mengklik atau menggeser (*swipe*) kalender interaktif.
        3. **Pilih metode pembayaran sederhana** (`QRIS Kampus`, `Transfer Bank`, atau `Tunai di Loket`) dan simpan nomor transaksi (`TRX-XXXX`).
        """
    )
    with st.container(border=True):
        c1, c2 = st.columns(2)
        c1.metric("Tarif denda keterlambatan", f"{money(settings['fine_per_day'])} / hari")
        c2.metric("Batas durasi standar", f"{settings['default_max_days']} hari")
    st.markdown("")
    if st.button("Mulai pinjam sekarang", type="primary", icon=":material/arrow_forward:", width="stretch", key="dialog_start_loan"):
        go_to("Katalog")
        st.rerun()


def _clear_admin_feedback():
    st.session_state.admin_feedback = None


@st.dialog("Notifikasi Fasilitas", width="small", on_dismiss=_clear_admin_feedback)
def show_admin_feedback_dialog(feedback):
    ok = bool(feedback.get("ok"))
    title = str(feedback.get("title") or ("Berhasil" if ok else "Gagal"))
    message = str(feedback.get("message") or "")
    detail = str(feedback.get("detail") or "")

    st.markdown(f"#### {html.escape(title)}")
    if ok:
        st.success(message, icon=":material/check_circle:")
    else:
        st.error(message, icon=":material/error:")
    if detail:
        st.caption(detail)
    if st.button("OK, Mengerti" if ok else "Tutup", type="primary", width="stretch", key="close_admin_feedback_btn"):
        st.session_state.admin_feedback = None
        st.rerun()


@st.dialog("Konfirmasi hapus inventaris", width="small")
def confirm_delete_dialog(kode, nama):
    st.warning(f"Item **{kode} — {nama}** akan dihapus permanen dari daftar inventaris.", icon=":material/warning:")
    col_a, col_b = st.columns(2)
    if col_a.button("Batal", width="stretch", key="cancel_del_modal"):
        st.session_state.confirm_delete_kode = None
        st.rerun()
    if col_b.button("Ya, hapus", type="primary", icon=":material/delete:", width="stretch", key="confirm_del_modal"):
        try:
            delete_item(DATA, kode)
            st.session_state.confirm_delete_kode = None
            st.session_state.admin_feedback = {
                "ok": True,
                "title": "Fasilitas Berhasil Dihapus",
                "message": f"Fasilitas **{kode} — {nama}** berhasil dihapus dari inventaris.",
            }
            st.rerun()
        except ValueError as err:
            st.session_state.confirm_delete_kode = None
            st.session_state.admin_feedback = {
                "ok": False,
                "title": "Tidak Berhasil Dihapus",
                "message": str(err),
            }
            st.rerun()


@st.dialog("Konfirmasi batalkan transaksi", width="small")
def confirm_cancel_trx_dialog(tid, peminjam, item_name):
    st.warning(
        f"Batalkan transaksi **{tid}** ({peminjam} — {item_name})? Jika berstatus *Dipinjam*, stok akan otomatis dikembalikan.",
        icon=":material/warning:",
    )
    col_a, col_b = st.columns(2)
    if col_a.button("Tutup", width="stretch", key="close_cancel_trx"):
        st.session_state.confirm_cancel_tid = None
        st.rerun()
    if col_b.button("Ya, batalkan", type="primary", icon=":material/delete_forever:", width="stretch", key="exec_cancel_trx"):
        try:
            cancel_transaction(DATA, tid)
            st.session_state.confirm_cancel_tid = None
            st.toast(f"Transaksi {tid} dibatalkan.", icon=":material/check_circle:")
            st.rerun()
        except ValueError as err:
            st.error(str(err))
