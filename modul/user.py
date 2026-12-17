import html
from datetime import date, timedelta
import streamlit as st

from modul.helpers import (
    DATA,
    date_range_calendar,
    editorial_hero_stage,
    format_id_date,
    get_accessible_pages,
    go_to,
    hero_photo_uri,
    logout_session,
    render_arch_kpi_strip,
    render_item_card,
    render_item_spotlight,
    render_payment_summary_box,
    resolve_item_image_uri,
    section_header,
    show_guide_dialog,
    time_greeting,
)
from modul.logic import (
    PAYMENT_METHODS,
    calculate_loan_fee,
    create_loan,
    enrich_transactions_status,
    get_item_booked_dates,
    money,
    return_loan,
)


# =============================================================================
# 1. HALAMAN BERANDA
# =============================================================================
def _build_stage_payload(inventory, transactions, settings):
    user = st.session_state.get("auth_user") or {}
    role = st.session_state.get("auth_role")
    is_admin = (role == "admin")
    display_name = "Administrator" if is_admin else user.get("nama", "User")
    parts = str(display_name).split()
    initials = "AD" if is_admin else ("".join(p[0].upper() for p in parts[:2]) or "RK")

    total_types = len(inventory)
    total_units = int(inventory["stok"].sum()) if total_types else 0
    active_cnt = int((transactions["status"] == "Dipinjam").sum()) if len(transactions) else 0
    greeting_line = (
        f"{time_greeting()}, {display_name} · {active_cnt} transaksi aktif"
        if is_admin
        else f"{time_greeting()}, {display_name} · {total_units} unit siap pinjam"
    )

    ready = inventory[(inventory["stok"] > 0) & (inventory["kondisi"] != "Maintenance")] if total_types else inventory
    pool = ready if len(ready) else inventory
    featured_items = []
    for _, row in pool.head(6).iterrows():
        featured_items.append({
            "kode": str(row["kode"]),
            "nama": str(row["nama"]),
            "kategori": str(row["kategori"]),
            "stok": int(row["stok"]),
            "maks_hari": int(row["maks_hari"]),
            "lokasi": str(row["lokasi"] or "Kampus"),
            "keterangan": str(row["keterangan"] or "Siap digunakan untuk kegiatan akademik."),
            "img_uri": resolve_item_image_uri(row["gambar"], row["kategori"]),
        })

    return {
        "hero_uri": hero_photo_uri(),
        "pages": get_accessible_pages(),
        "active_page": "Beranda",
        "user_name": display_name,
        "user_role": "Admin" if is_admin else "User",
        "user_initials": initials,
        "greeting_line": greeting_line,
        "campus_name": str(settings["campus_name"]).upper(),
        "featured_items": featured_items,
        "stats": [
            {"label": "Jenis Fasilitas", "value": f"{total_types}+", "target": "Katalog"},
            {"label": "Unit Siap Pinjam", "value": str(total_units), "target": "Katalog"},
            {"label": "Transaksi Aktif", "value": str(active_cnt), "target": "Pengembalian"},
        ],
    }


def _handle_stage_event(event, settings):
    if not isinstance(event, dict):
        return
    seq = event.get("seq", 0)
    if not seq or seq == st.session_state.get("last_stage_seq", 0):
        return
    st.session_state.last_stage_seq = seq
    action = event.get("action")
    target = event.get("target")
    if action == "nav" and target in get_accessible_pages():
        go_to(target)
        st.rerun()
    elif action == "borrow" and target:
        go_to("Ajukan Pinjam", kode=str(target))
        st.rerun()
    elif action == "guide":
        show_guide_dialog(settings)
    elif action == "logout":
        logout_session()
        st.rerun()


def _render_search_dock(categories):
    with st.container(key="floating_search_bar"):
        q1, q2, q3, q4, q5 = st.columns([2.1, 2.0, 1.6, 1.4, 1.4], vertical_alignment="bottom")
        hero_q = q1.text_input("Fasilitas atau buku", value=st.session_state.catalog_search, placeholder="Mau pinjam apa?", key="hero_search_input")
        hero_dates = q2.date_input(
            "Rentang tanggal",
            value=(st.session_state.cal_start, st.session_state.cal_end),
            min_value=date.today(),
            format="DD/MM/YYYY",
            key="hero_date_picker",
        )
        hero_cat = q3.selectbox("Kategori", ["Semua"] + categories, key="hero_cat_select")
        hero_avail = q4.selectbox("Ketersediaan", ["Tersedia Saja", "Semua Item"], key="hero_avail_select")
        if q5.button("Cari Fasilitas", key="hero_search_submit", type="primary", icon=":material/search:", width="stretch"):
            if isinstance(hero_dates, tuple) and len(hero_dates) == 2:
                st.session_state.cal_start, st.session_state.cal_end = hero_dates
            go_to("Katalog", search=hero_q, category=hero_cat, avail=hero_avail)
            st.rerun()


def render_beranda(inventory, transactions, categories, settings):
    """Halaman Beranda utama untuk user dan admin."""
    stage_event = editorial_hero_stage(_build_stage_payload(inventory, transactions, settings))
    _handle_stage_event(stage_event, settings)
    _render_search_dock(categories)

    section_header("Fasilitas & inventaris tersedia", "Pilih kategori di bawah atau klik langsung item untuk mengecek jadwal dan mengajukan peminjaman.")
    home_cat = st.pills("Filter kategori beranda", ["Semua"] + categories, default="Semua", key="home_cat_pills", label_visibility="collapsed")

    preview_df = inventory if (not home_cat or home_cat == "Semua") else inventory[inventory["kategori"] == home_cat]
    if preview_df.empty:
        st.info("Belum ada item di kategori ini.", icon=":material/inventory_2:")
        return

    grid_items = list(preview_df.head(8).iterrows())
    for i in range(0, len(grid_items), 4):
        cols = st.columns(4, gap="medium")
        for col, (_, row) in zip(cols, grid_items[i : i + 4]):
            with col:
                if render_item_card(row, key_prefix="home_pick", detailed=False):
                    go_to("Ajukan Pinjam", kode=str(row["kode"]))
                    st.rerun()


# =============================================================================
# 2. HALAMAN KATALOG (CARI & PILIH FASILITAS)
# =============================================================================
def _filter_catalog(inventory, categories):
    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([2.2, 1.5, 1.3, 1.1], vertical_alignment="bottom")
        search_val = f1.text_input(
            "Cari item, kode, atau lokasi",
            value=st.session_state.catalog_search,
            placeholder="Contoh: Arduino, Basis Data, Gedung A...",
            key="cat_search_box",
        )
        cat_opts = ["Semua"] + categories
        cat_idx = cat_opts.index(st.session_state.catalog_category) if st.session_state.catalog_category in cat_opts else 0
        cat_val = f2.selectbox("Kategori", cat_opts, index=cat_idx, key="cat_filter_box")
        avail_opts = ["Semua Item", "Tersedia Saja"]
        avail_idx = avail_opts.index(st.session_state.catalog_avail) if st.session_state.catalog_avail in avail_opts else 0
        avail_val = f3.selectbox("Ketersediaan", avail_opts, index=avail_idx, key="cat_avail_box")
        sort_val = f4.selectbox("Urutkan", ["Stok Terbanyak", "Nama A-Z", "Kode"], key="cat_sort_box")

        st.session_state.catalog_search = search_val
        st.session_state.catalog_category = cat_val
        st.session_state.catalog_avail = avail_val

    shown = inventory.copy()
    q = search_val.strip().lower()
    if q and len(shown):
        cocok = []
        for _, row in shown.iterrows():
            teks = f"{row['kode']} {row['nama']} {row['lokasi']} {row['keterangan']}".lower()
            cocok.append(q in teks)
        shown = shown[cocok]

    if cat_val != "Semua":
        shown = shown[shown["kategori"] == cat_val]
    if avail_val == "Tersedia Saja":
        shown = shown[(shown["stok"] > 0) & (shown["kondisi"] != "Maintenance")]

    if sort_val == "Stok Terbanyak":
        return shown.sort_values("stok", ascending=False)
    if sort_val == "Nama A-Z":
        return shown.sort_values("nama", ascending=True)
    return shown.sort_values("kode", ascending=True)


def render_katalog(inventory, categories, settings):
    """Halaman khusus penjelajahan dan filter katalog fasilitas."""
    section_header(
        "Katalog fasilitas & inventaris kampus",
        "Jelajahi ketersediaan buku, alat lab, dan ruangan. Klik 'Pinjam fasilitas ini' untuk lanjut ke halaman pengajuan & pembayaran.",
        eyebrow="KOLEKSI KAMPUS",
    )
    shown = _filter_catalog(inventory, categories)
    ready_cnt = int((shown["stok"] > 0).sum()) if len(shown) else 0
    render_arch_kpi_strip([
        ("DITAMPILKAN", f"{len(shown)} dari {len(inventory)}", "Item sesuai filter"),
        ("SIAP PINJAM", ready_cnt, "Item stok tersedia"),
        ("TOTAL UNIT", int(shown["stok"].sum()) if len(shown) else 0, "Unit pada hasil ini"),
    ])
    st.markdown("")

    if shown.empty:
        st.info("Tidak ada fasilitas yang cocok dengan filter pencarian.", icon=":material/search_off:")
        return

    grid_items = list(shown.iterrows())
    for i in range(0, len(grid_items), 3):
        cols = st.columns(3, gap="medium")
        for col, (_, row) in zip(cols, grid_items[i : i + 3]):
            with col:
                if render_item_card(row, key_prefix="cat_pick", selected_kode=st.session_state.selected_kode, detailed=True):
                    go_to("Ajukan Pinjam", kode=str(row["kode"]))
                    st.rerun()


# =============================================================================
# 3. HALAMAN AJUKAN PINJAM & PEMBAYARAN SEDERHANA
# =============================================================================
def _render_receipt_banner(settings):
    rc = st.session_state.last_receipt
    if not rc:
        return
    fine_per_day = int(settings["fine_per_day"])
    with st.container(border=True):
        st.success(
            f"**Peminjaman tercatat!** Nomor transaksi: **{rc['id']}** · Status Pembayaran: **{rc.get('status_bayar', 'Lunas')}**",
            icon=":material/check_circle:",
        )
        receipt_text = (
            f"BUKTI PEMINJAMAN & PEMBAYARAN RUANGKAMPUS ({settings['campus_name']})\n"
            f"ID Transaksi : {rc['id']}\n"
            f"Peminjam     : {rc['nama']} ({rc['nim']})\n"
            f"Item         : {rc['kode']} - {rc['nama_item']}\n"
            f"Jumlah       : {rc['jumlah']} unit\n"
            f"Periode      : {rc['mulai']} s/d {rc['selesai']}\n"
            f"Keperluan    : {rc['keperluan'] or '-'}\n"
            f"Total Bayar  : {money(rc.get('biaya_pinjam', 0))} ({rc.get('metode_bayar', '-')})\n"
            f"Status Bayar : {rc.get('status_bayar', 'Lunas')}\n"
            f"Tarif Denda  : {money(fine_per_day)}/hari keterlambatan\n"
        )
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.caption(
            f"Peminjam: **{rc['nama']}** · Item: **{rc['nama_item']}** ({rc['jumlah']} unit) · "
            f"Total: **{money(rc.get('biaya_pinjam', 0))}** ({rc.get('metode_bayar', '-')})"
        )
        c2.download_button(
            "Unduh bukti (.txt)",
            data=receipt_text.encode("utf-8"),
            file_name=f"{rc['id']}_bukti.txt",
            mime="text/plain",
            icon=":material/download:",
            width="stretch",
            key="download_receipt_btn",
        )


def _payment_instruction(method, total_fee, kode, nim):
    ref_suffix = nim[-4:] if len(nim) >= 4 else "0001"
    if method == "QRIS Kampus":
        return f"Kode QRIS: `QRIS-RK-{kode}-{ref_suffix}` · Total **{money(total_fee)}** (status otomatis tercatat **Lunas** setelah konfirmasi)."
    if method == "Transfer Bank":
        return f"Virtual Account Kampus: `8810-00{ref_suffix}` · Total **{money(total_fee)}** (status otomatis tercatat **Lunas** setelah konfirmasi)."
    return f"Bayar tunai sebesar **{money(total_fee)}** di Loket Sarana saat pengambilan barang (status tercatat **Bayar di Loket**)."


def render_pinjam(inventory, settings):
    """Halaman khusus pengajuan peminjaman, kalender seret, dan pembayaran sederhana."""
    head_l, head_r = st.columns([3.5, 1], vertical_alignment="center")
    with head_l:
        section_header(
            "Pengajuan peminjaman & pembayaran",
            "Lengkapi data peminjaman, seret tanggal pada kalender, lalu selesaikan pembayaran sederhana.",
        )
    with head_r:
        if st.button("Kembali ke Katalog", icon=":material/arrow_back:", width="stretch", key="back_to_catalog_btn"):
            go_to("Katalog")
            st.rerun()

    _render_receipt_banner(settings)

    available_df = inventory[(inventory["stok"] > 0) & (inventory["kondisi"] != "Maintenance")] if len(inventory) else inventory
    if available_df.empty:
        st.warning("Saat ini semua item sedang habis dipinjam atau dalam perawatan.", icon=":material/inventory:")
        return

    avail_codes = available_df["kode"].tolist()
    if st.session_state.selected_kode not in avail_codes:
        st.session_state.selected_kode = avail_codes[0]

    # Peta label kode -> nama & stok agar mudah dibaca
    label_item = {}
    for _, row in available_df.iterrows():
        label_item[row["kode"]] = f"{row['kode']} — {row['nama']} (stok {int(row['stok'])})"

    sel_preview = available_df.loc[available_df["kode"] == st.session_state.selected_kode].iloc[0]
    render_item_spotlight(sel_preview)

    user = st.session_state.get("auth_user") or {}
    cal_col, form_col = st.columns([1.3, 1.0], gap="large")

    with form_col:
        with st.container(border=True):
            st.subheader(":material/assignment: Detail Peminjaman")
            selected_kode = st.selectbox(
                "Pilih fasilitas / buku yang dipinjam",
                avail_codes,
                index=avail_codes.index(st.session_state.selected_kode),
                format_func=label_item.get,
                key="loan_item_select",
            )
            st.session_state.selected_kode = selected_kode
            sel_row = available_df.loc[available_df["kode"] == selected_kode].iloc[0]
            max_qty = max(1, int(sel_row["stok"]))
            item_max_days = int(sel_row["maks_hari"])

            booked_map, active_bookings = get_item_booked_dates(DATA, selected_kode)
            if active_bookings:
                info_list = []
                for b in active_bookings[:3]:
                    info_list.append(f"{b['nama']} ({b['jumlah']} unit: {format_id_date(b['mulai'])}–{format_id_date(b['selesai'])})")
                st.info(f"Unit sedang digunakan oleh: {', '.join(info_list)}. Sisa stok tersedia: **{max_qty} unit**.", icon=":material/event_busy:")
            else:
                st.caption(f"Lokasi: **{sel_row['lokasi'] or 'Kampus'}** · Maksimal pinjam: **{item_max_days} hari** · Tersedia **{max_qty} unit**.")

            borrower_name = st.text_input("Nama lengkap", value=user.get("nama", ""), placeholder="Nama mahasiswa / dosen", key="loan_borrower_name")
            borrower_nim = st.text_input("NIM / nomor identitas", value=user.get("nim", ""), placeholder="Minimal 5 karakter", key="loan_borrower_nim")
            borrower_qty = st.number_input("Jumlah unit", min_value=1, max_value=max_qty, value=1, key="loan_qty")
            borrower_note = st.text_input("Keperluan peminjaman (opsional)", placeholder="Contoh: Praktikum IoT / Diskusi kelompok", key="loan_purpose")

    with cal_col:
        st.session_state.cal_start = max(date.today(), st.session_state.cal_start)
        st.session_state.cal_end = max(st.session_state.cal_start, st.session_state.cal_end)
        if (st.session_state.cal_end - st.session_state.cal_start).days > item_max_days:
            st.session_state.cal_end = st.session_state.cal_start + timedelta(days=item_max_days)

        cal_ver = st.session_state.get("cal_ver", 0)
        picked_start, picked_end = date_range_calendar(
            key=f"loan_swipe_calendar_{cal_ver}",
            start_date=st.session_state.cal_start,
            end_date=st.session_state.cal_end,
            min_date=date.today(),
            max_days=item_max_days,
            booked_map=booked_map,
        )

        st.session_state.cal_start = picked_start
        st.session_state.cal_end = picked_end
        st.session_state["loan_manual_date_input"] = (picked_start, picked_end)

        def _sync_manual_dates():
            val = st.session_state.get("loan_manual_date_input")
            if isinstance(val, tuple) and len(val) == 2:
                st.session_state.cal_start, st.session_state.cal_end = val
                st.session_state["cal_ver"] = st.session_state.get("cal_ver", 0) + 1

        with st.expander("Atau atur tanggal lewat input kalender teks", expanded=False):
            st.date_input(
                "Rentang tanggal manual",
                min_value=date.today(),
                max_value=date.today() + timedelta(days=365),
                format="DD/MM/YYYY",
                key="loan_manual_date_input",
                on_change=_sync_manual_dates,
            )

    dur_days = (picked_end - picked_start).days
    bill_days = max(1, dur_days)
    dur_display = "1 hari (hari yang sama)" if dur_days == 0 else f"{dur_days} hari"
    fee_rate = int(settings.get("loan_fee_per_day", 2000))
    total_fee = calculate_loan_fee(DATA, int(borrower_qty), bill_days)

    with st.container(border=True):
        st.subheader(":material/payments: Pembayaran Sederhana")
        pay_l, pay_r = st.columns([1.35, 1.0], gap="large", vertical_alignment="center")

        with pay_l:
            pay_method = st.radio("Pilih metode pembayaran", PAYMENT_METHODS, horizontal=True, key="loan_payment_method")
            st.info(_payment_instruction(pay_method, total_fee, selected_kode, borrower_nim), icon=":material/qr_code_2:")

        with pay_r:
            render_payment_summary_box(str(sel_row["nama"]), int(borrower_qty), dur_display, bill_days, fee_rate, total_fee)
            btn_label = "Ajukan & Bayar di Loket" if pay_method == "Tunai di Loket" else "Bayar & Ajukan Peminjaman"
            submit_loan = st.button(btn_label, type="primary", icon=":material/check_circle:", width="stretch", key="submit_loan_btn")

        if submit_loan:
            try:
                tid = create_loan(
                    DATA, borrower_name, borrower_nim, selected_kode,
                    int(borrower_qty), bill_days, picked_start, picked_end,
                    borrower_note, metode_bayar=pay_method, biaya_pinjam=total_fee,
                )
                pay_status = "Bayar di Loket" if pay_method == "Tunai di Loket" else "Lunas"
                st.session_state.last_receipt = {
                    "id": tid, "nama": borrower_name.strip(), "nim": borrower_nim.strip(),
                    "kode": selected_kode, "nama_item": str(sel_row["nama"]),
                    "jumlah": int(borrower_qty), "mulai": picked_start.isoformat(),
                    "selesai": picked_end.isoformat(), "keperluan": borrower_note.strip(),
                    "biaya_pinjam": total_fee, "metode_bayar": pay_method, "status_bayar": pay_status,
                }
                st.toast(f"Transaksi {tid} berhasil dicatat ({pay_status})!", icon=":material/check_circle:")
                st.rerun()
            except ValueError as err:
                st.error(str(err), icon=":material/error:")


# =============================================================================
# 4. HALAMAN PENGEMBALIAN & HITUNG DENDA
# =============================================================================
def render_pengembalian(transactions, settings):
    """Halaman pengembalian fasilitas dan kalkulasi denda otomatis."""
    section_header(
        "Pengembalian fasilitas & penyelesaian transaksi",
        "Pilih transaksi aktif untuk mengembalikan stok dan menghitung denda keterlambatan secara otomatis.",
    )
    fine_per_day = int(settings["fine_per_day"])
    enriched = enrich_transactions_status(transactions, fine_per_day)
    active = enriched[enriched["status"] == "Dipinjam"] if len(enriched) else enriched

    user = st.session_state.get("auth_user")
    if st.session_state.get("auth_role") == "user" and user and len(active):
        scope = st.radio("Tampilkan transaksi", ["Semua Aktif", "Pinjaman Saya"], horizontal=True, key="return_scope_filter")
        if scope == "Pinjaman Saya":
            active = active[active["nim"].astype(str) == str(user["nim"])]

    overdue_cnt = int((active["hari_terlambat"] > 0).sum()) if len(active) else 0

    render_arch_kpi_strip([
        ("PEMINJAMAN AKTIF", len(active), "Transaksi berjalan"),
        ("DALAM TENGGAT", len(active) - overdue_cnt, "Masih tepat waktu"),
        ("MELEWATI TENGGAT", overdue_cnt, "Perlu pengembalian"),
        ("TARIF DENDA", f"{money(fine_per_day)}/h", "Denda keterlambatan"),
    ])
    st.markdown("")

    if active.empty:
        st.success("Tidak ada peminjaman aktif pada tampilan ini.", icon=":material/check_circle:")
        return

    label_trx = {}
    for _, row in active.iterrows():
        label_trx[row["id_transaksi"]] = f"{row['id_transaksi']} — {row['nama']} ({row['nama_item']})"

    ret_left, ret_right = st.columns([1.05, 1.45], gap="large")
    with ret_left:
        with st.container(border=True):
            st.subheader(":material/assignment_return: Proses pengembalian")
            tid = st.selectbox(
                "Pilih transaksi aktif",
                active["id_transaksi"].tolist(),
                format_func=label_trx.get,
                key="return_tid_select",
            )
            sel_trx = active.loc[active["id_transaksi"] == tid].iloc[0]
            actual_date = st.date_input("Tanggal barang dikembalikan", value=date.today(), format="DD/MM/YYYY", key="return_actual_date")

            due_dt = date.fromisoformat(str(sel_trx["jatuh_tempo"])[:10])
            preview_late = max(0, (actual_date - due_dt).days)
            preview_fee = preview_late * fine_per_day

            if preview_late > 0:
                st.warning(f"Terlambat **{preview_late} hari** dari jatuh tempo ({format_id_date(sel_trx['jatuh_tempo'])}). Estimasi denda: **{money(preview_fee)}**.", icon=":material/schedule:")
                st.selectbox("Metode pembayaran denda", PAYMENT_METHODS, key="return_fine_method")
            else:
                st.info(f"Dikembalikan tepat waktu (jatuh tempo {format_id_date(sel_trx['jatuh_tempo'])}). Denda: **Rp0**.", icon=":material/verified:")

            if st.button("Konfirmasi pengembalian", type="primary", icon=":material/check_circle:", width="stretch", key="confirm_return_btn"):
                try:
                    _, fee = return_loan(DATA, tid, actual_date)
                    st.toast(f"Pengembalian {tid} selesai. Denda: {money(fee)}", icon=":material/check_circle:")
                    st.rerun()
                except ValueError as err:
                    st.error(str(err))

    with ret_right:
        with st.container(border=True):
            st.subheader(":material/list_alt: Daftar peminjaman aktif")
            st.dataframe(
                active[["id_transaksi", "nama", "nim", "nama_item", "jumlah", "tanggal_pinjam", "jatuh_tempo", "hari_terlambat", "estimasi_denda"]],
                hide_index=True,
                column_config={
                    "id_transaksi": st.column_config.TextColumn("ID"),
                    "nama": st.column_config.TextColumn("Peminjam"),
                    "nim": st.column_config.TextColumn("NIM"),
                    "nama_item": st.column_config.TextColumn("Fasilitas"),
                    "jumlah": st.column_config.NumberColumn("Qty"),
                    "tanggal_pinjam": st.column_config.TextColumn("Tgl Pinjam"),
                    "jatuh_tempo": st.column_config.TextColumn("Jatuh Tempo"),
                    "hari_terlambat": st.column_config.NumberColumn("Telat (Hari)"),
                    "estimasi_denda": st.column_config.NumberColumn("Est. Denda", format="Rp%d"),
                },
            )
