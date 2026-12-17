import hashlib
import json
import os
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
import pandas as pd

# =============================================================================
# 1. KONSTANTA & CLASS OOP (MODEL DATA)
# =============================================================================
INVENTORY_COLUMNS = [
    "kode", "nama", "kategori", "stok", "lokasi",
    "keterangan", "kondisi", "maks_hari", "gambar",
]
TRANSACTION_COLUMNS = [
    "id_transaksi", "nama", "nim", "kode_barang", "nama_item",
    "jumlah", "tanggal_pinjam", "jatuh_tempo", "tanggal_kembali",
    "status", "denda", "keperluan", "biaya_pinjam", "metode_bayar", "status_bayar",
]
USER_COLUMNS = ["username", "nama", "nim", "prodi", "password_hash", "created_at"]

FINE_PER_DAY = 2000
LOAN_FEE_PER_DAY = 2000
PAYMENT_METHODS = ["QRIS Kampus", "Transfer Bank", "Tunai di Loket"]
DEFAULT_CATEGORIES = ["Buku", "Alat Lab", "Fasilitas Kampus"]
DEFAULT_CONDITIONS = ["Tersedia", "Terbatas", "Maintenance"]
SESSION_TTL_SECONDS = 7 * 24 * 3600


def _hash_password(raw):
    """Ubah kata sandi teks menjadi hash SHA-256."""
    return hashlib.sha256(str(raw).encode("utf-8")).hexdigest()


DEFAULT_SETTINGS = {
    "campus_name": "STT Terpadu Nurul Fikri",
    "unit_name": "Kelompok 13 · TI02",
    "fine_per_day": FINE_PER_DAY,
    "loan_fee_per_day": LOAN_FEE_PER_DAY,
    "default_max_days": 14,
    "categories": list(DEFAULT_CATEGORIES),
    "admin_password_hash": _hash_password("admin123"),
}


class ItemInventaris:
    """Class induk untuk semua barang dan fasilitas kampus."""

    def __init__(self, kode, nama, kategori, stok, lokasi="", keterangan="", kondisi="Tersedia", maks_hari=14, gambar=""):
        self.kode = kode
        self.nama = nama
        self.kategori = kategori
        self.stok = int(stok)
        self.lokasi = lokasi
        self.keterangan = keterangan
        self.kondisi = kondisi or "Tersedia"
        self.maks_hari = max(1, int(maks_hari))
        self.gambar = gambar

    def to_record(self):
        return [
            self.kode, self.nama, self.kategori, self.stok, self.lokasi,
            self.keterangan, self.kondisi, self.maks_hari, self.gambar,
        ]


class Buku(ItemInventaris):
    def __init__(self, kode, nama, stok, lokasi="", keterangan="", kondisi="Tersedia", maks_hari=14, gambar=""):
        super().__init__(kode, nama, "Buku", stok, lokasi, keterangan, kondisi, maks_hari, gambar)


class AlatLab(ItemInventaris):
    def __init__(self, kode, nama, stok, lokasi="", keterangan="", kondisi="Tersedia", maks_hari=14, gambar=""):
        super().__init__(kode, nama, "Alat Lab", stok, lokasi, keterangan, kondisi, maks_hari, gambar)


class FasilitasKampus(ItemInventaris):
    def __init__(self, kode, nama, stok, lokasi="", keterangan="", kondisi="Tersedia", maks_hari=7, gambar=""):
        super().__init__(kode, nama, "Fasilitas Kampus", stok, lokasi, keterangan, kondisi, maks_hari, gambar)


class Peminjaman:
    """Class untuk mencatat satu transaksi peminjaman."""

    def __init__(self, tid, nama, nim, kode, nama_item, jumlah, mulai, selesai, keperluan="", biaya_pinjam=0, metode_bayar="QRIS Kampus", status_bayar="Lunas"):
        self.id_transaksi = tid
        self.nama = nama
        self.nim = nim
        self.kode_barang = kode
        self.nama_item = nama_item
        self.jumlah = int(jumlah)
        self.tanggal_pinjam = mulai
        self.jatuh_tempo = selesai
        self.status = "Dipinjam"
        self.denda = 0
        self.keperluan = keperluan
        self.biaya_pinjam = int(biaya_pinjam)
        self.metode_bayar = metode_bayar
        self.status_bayar = status_bayar

    def to_record(self):
        return [
            self.id_transaksi, self.nama, self.nim, self.kode_barang,
            self.nama_item, self.jumlah, self.tanggal_pinjam,
            self.jatuh_tempo, "", self.status, self.denda, self.keperluan,
            self.biaya_pinjam, self.metode_bayar, self.status_bayar,
        ]


# =============================================================================
# 2. PENGATURAN KAMPUS & AUTENTIKASI (USER, ADMIN, SESI)
# =============================================================================
def _normalize_settings(raw):
    clean = dict(DEFAULT_SETTINGS)
    clean.update(raw)

    daftar_kat = []
    for item in clean.get("categories", []):
        teks = str(item).strip()
        if teks and teks not in daftar_kat:
            daftar_kat.append(teks)

    clean["categories"] = daftar_kat if daftar_kat else list(DEFAULT_CATEGORIES)
    clean["fine_per_day"] = max(0, int(clean.get("fine_per_day", FINE_PER_DAY)))
    clean["loan_fee_per_day"] = max(0, int(clean.get("loan_fee_per_day", LOAN_FEE_PER_DAY)))
    clean["default_max_days"] = max(1, int(clean.get("default_max_days", 14)))
    return clean


def load_settings(folder):
    """Baca pengaturan dari settings.json."""
    path = Path(folder) / "settings.json"
    stored = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                stored = data
        except Exception:
            stored = {}
    return _normalize_settings(stored)


def save_settings(folder, settings):
    clean = _normalize_settings(settings)
    path = Path(folder) / "settings.json"
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")


def verify_admin_password(folder, password):
    env_pw = os.getenv("CAMPUSHUB_ADMIN_PASSWORD")
    if not env_pw:
        try:
            import streamlit as st
            env_pw = st.secrets.get("CAMPUSHUB_ADMIN_PASSWORD")
        except Exception:
            env_pw = None
    if env_pw:
        return password == str(env_pw)
    stored_hash = load_settings(folder).get("admin_password_hash", _hash_password("admin123"))
    return _hash_password(password) == stored_hash


def set_admin_password(folder, new_password):
    pw = str(new_password).strip()
    if len(pw) < 4:
        raise ValueError("Kata sandi minimal 4 karakter.")
    settings = load_settings(folder)
    settings["admin_password_hash"] = _hash_password(pw)
    save_settings(folder, settings)


def _default_user_rows():
    hari_ini = date.today().isoformat()
    sandi_demo = _hash_password("user123")
    return [
        ["nadia", "Nadia Putri", "0110223011", "Teknik Informatika", sandi_demo, hari_ini],
        ["dimas", "Dimas Wijaya", "0110223092", "Sistem Informasi", sandi_demo, hari_ini],
    ]


def load_users(folder):
    path = Path(folder) / "users.csv"
    if not path.exists():
        pd.DataFrame(_default_user_rows(), columns=USER_COLUMNS).to_csv(path, index=False)
    df = pd.read_csv(path, dtype=str)
    for col in USER_COLUMNS:
        if col not in df.columns:
            df[col] = ""
        df[col] = df[col].fillna("").astype(str)
    return df[USER_COLUMNS]


def save_users(folder, df):
    out = df.copy()
    for col in USER_COLUMNS:
        if col not in out.columns:
            out[col] = ""
    out[USER_COLUMNS].to_csv(Path(folder) / "users.csv", index=False)


def register_user(folder, username, nama, nim, password, prodi=""):
    """Daftarkan akun user baru ke users.csv."""
    uname = str(username).strip().lower()
    nama_clean = str(nama).strip()
    nim_clean = str(nim).strip()
    pw = str(password)
    prodi_clean = str(prodi).strip() or "Mahasiswa"

    karakter_valid = True
    for ch in uname:
        if not (ch.isalnum() or ch in "._-"):
            karakter_valid = False
            break
    if len(uname) < 3 or not karakter_valid:
        raise ValueError("Username minimal 3 karakter (huruf, angka, titik, atau garis bawah).")
    if uname in ("admin", "administrator", "root"):
        raise ValueError("Username tersebut khusus untuk sistem.")
    if not nama_clean:
        raise ValueError("Nama lengkap wajib diisi.")
    if len(nim_clean) < 5:
        raise ValueError("NIM / nomor identitas minimal 5 karakter.")
    if len(pw.strip()) < 4:
        raise ValueError("Kata sandi minimal 4 karakter.")

    users = load_users(folder)
    if uname in users["username"].str.lower().tolist():
        raise ValueError("Username sudah terdaftar. Silakan gunakan username lain.")
    if nim_clean in users["nim"].tolist():
        raise ValueError("NIM / nomor identitas sudah terdaftar. Silakan langsung masuk.")

    users.loc[len(users)] = [uname, nama_clean, nim_clean, prodi_clean, _hash_password(pw), date.today().isoformat()]
    save_users(folder, users)
    return {"username": uname, "nama": nama_clean, "nim": nim_clean, "prodi": prodi_clean}


def verify_user_login(folder, identifier, password):
    """Cocokkan login user menggunakan username atau NIM."""
    ident = str(identifier).strip().lower()
    if not ident or not password:
        return None
    users = load_users(folder)
    pw_hash = _hash_password(password)
    for _, row in users.iterrows():
        cocok_id = str(row["username"]).lower() == ident or str(row["nim"]).lower() == ident
        if cocok_id and str(row["password_hash"]) == pw_hash:
            return {
                "username": str(row["username"]),
                "nama": str(row["nama"]),
                "nim": str(row["nim"]),
                "prodi": str(row["prodi"]) or "Mahasiswa",
            }
    return None


def _load_sessions_map(folder):
    path = Path(folder) / "sessions.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
    except Exception:
        return {}

    sekarang = time.time()
    aktif = {}
    for token, isi in data.items():
        if isinstance(isi, dict) and (sekarang - float(isi.get("ts", 0))) < SESSION_TTL_SECONDS:
            aktif[token] = isi
    return aktif


def _save_sessions_map(folder, sessions):
    path = Path(folder) / "sessions.json"
    path.write_text(json.dumps(sessions, indent=2, ensure_ascii=False), encoding="utf-8")


def create_auth_session(folder, role, user=None, page="Beranda"):
    sessions = _load_sessions_map(folder)
    token = uuid.uuid4().hex
    sessions[token] = {
        "role": role,
        "user": user,
        "page": page,
        "selected_kode": None,
        "ts": time.time(),
    }
    _save_sessions_map(folder, sessions)
    return token


def get_auth_session(folder, token):
    if not token:
        return None
    sessions = _load_sessions_map(folder)
    return sessions.get(str(token))


def update_auth_session_state(folder, token, page=None, selected_kode=None):
    if not token:
        return
    sessions = _load_sessions_map(folder)
    entry = sessions.get(str(token))
    if not entry:
        return
    changed = False
    if page is not None and entry.get("page") != page:
        entry["page"] = page
        changed = True
    if selected_kode is not None and entry.get("selected_kode") != selected_kode:
        entry["selected_kode"] = selected_kode
        changed = True
    if changed:
        entry["ts"] = time.time()
        _save_sessions_map(folder, sessions)


def delete_auth_session(folder, token):
    if not token:
        return
    sessions = _load_sessions_map(folder)
    if str(token) in sessions:
        del sessions[str(token)]
        _save_sessions_map(folder, sessions)


# =============================================================================
# 3. PENYIMPANAN CSV & DATA DEMO
# =============================================================================
def _default_inventory_rows():
    return [
        ["BK-001", "Algoritma dan Pemrograman", "Buku", 12, "Perpustakaan Lt. 2", "Referensi dasar pemrograman Python & logika terstruktur", "Tersedia", 14, "library"],
        ["BK-002", "Struktur Data dengan Python", "Buku", 7, "Perpustakaan Lt. 2", "Buku teks algoritma, graph, dan struktur data lanjutan", "Tersedia", 14, "library"],
        ["BK-003", "Basis Data", "Buku", 6, "Perpustakaan Lt. 1", "Referensi desain relasional, normalisasi, dan SQL", "Tersedia", 14, "library"],
        ["LAB-001", "Arduino Uno", "Alat Lab", 13, "Laboratorium IoT", "Kit mikrokontroler lengkap dengan kabel USB & breadboard", "Tersedia", 7, "lab"],
        ["LAB-002", "Multimeter Digital", "Alat Lab", 10, "Laboratorium Elektronika", "Alat ukur tegangan, arus, dan resistansi presisi tinggi", "Tersedia", 7, "lab"],
        ["LAB-003", "Laptop Praktikum", "Alat Lab", 7, "Laboratorium Komputer", "Unit praktikum pemrograman, desain, dan komputasi", "Tersedia", 5, "lab"],
        ["FAS-001", "Ruang Diskusi A", "Fasilitas Kampus", 2, "Gedung A · Lantai 3", "Ruang diskusi kedap suara kapasitas 8 orang dengan papan tulis", "Tersedia", 3, "facility"],
        ["FAS-002", "Proyektor Portabel", "Fasilitas Kampus", 4, "Ruang Sarana", "Proyektor HD portabel dengan konektor HDMI & wireless", "Tersedia", 3, "facility"],
    ]


def _default_transaction_rows(today=None):
    ref = today or date.today()

    def tgl(selisih):
        return (ref + timedelta(days=selisih)).isoformat()

    return [
        ["TRX-0001", "Nadia Putri", "0110223011", "BK-001", "Algoritma dan Pemrograman", 1, tgl(-12), tgl(-5), tgl(-6), "Dikembalikan", 0, "Belajar UTS", 14000, "QRIS Kampus", "Lunas"],
        ["TRX-0002", "Raka Pratama", "0110223045", "FAS-001", "Ruang Diskusi A", 1, tgl(-9), tgl(-7), tgl(-6), "Dikembalikan", 2000, "Rapat kelompok DDP", 4000, "Tunai di Loket", "Lunas"],
        ["TRX-0003", "Salsa Aulia", "0110223078", "LAB-002", "Multimeter Digital", 2, tgl(-6), tgl(-3), tgl(-3), "Dikembalikan", 0, "Praktikum rangkaian", 12000, "Transfer Bank", "Lunas"],
        ["TRX-0004", "Dimas Wijaya", "0110223092", "BK-002", "Struktur Data dengan Python", 1, tgl(-8), tgl(-2), "", "Dipinjam", 0, "Referensi tugas akhir", 12000, "QRIS Kampus", "Lunas"],
        ["TRX-0005", "Farah Nabila", "0110223104", "LAB-001", "Arduino Uno", 2, tgl(-1), tgl(4), "", "Dipinjam", 0, "Proyek IoT kampus", 20000, "Transfer Bank", "Lunas"],
    ]


def seed_data(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "settings.json").exists():
        save_settings(folder, DEFAULT_SETTINGS)
    if not (folder / "inventaris.csv").exists():
        pd.DataFrame(_default_inventory_rows(), columns=INVENTORY_COLUMNS).to_csv(folder / "inventaris.csv", index=False)
    if not (folder / "transaksi.csv").exists():
        pd.DataFrame(_default_transaction_rows(), columns=TRANSACTION_COLUMNS).to_csv(folder / "transaksi.csv", index=False)
    if not (folder / "users.csv").exists():
        pd.DataFrame(_default_user_rows(), columns=USER_COLUMNS).to_csv(folder / "users.csv", index=False)


def reset_demo_data(folder, clear_transactions=False):
    """Pulihkan data contoh inventaris dan transaksi."""
    folder = Path(folder)
    inv_df = pd.DataFrame(_default_inventory_rows(), columns=INVENTORY_COLUMNS)
    if clear_transactions:
        inv_df.loc[inv_df["kode"] == "BK-002", "stok"] = 8
        inv_df.loc[inv_df["kode"] == "LAB-001", "stok"] = 15
        trx_df = pd.DataFrame(columns=TRANSACTION_COLUMNS)
    else:
        trx_df = pd.DataFrame(_default_transaction_rows(), columns=TRANSACTION_COLUMNS)
    save_inventory(folder, inv_df)
    save_transactions(folder, trx_df)


def load_inventory(folder):
    path = Path(folder) / "inventaris.csv"
    if not path.exists():
        seed_data(folder)
    df = pd.read_csv(path, dtype=str)
    defaults = {
        "kode": "", "nama": "", "kategori": "Fasilitas Kampus", "stok": 0,
        "lokasi": "", "keterangan": "", "kondisi": "Tersedia", "maks_hari": 14, "gambar": "",
    }
    for col, val in defaults.items():
        if col not in df.columns:
            df[col] = val
    for col in ["kode", "nama", "kategori", "lokasi", "keterangan", "kondisi", "gambar"]:
        df[col] = df[col].fillna(defaults[col]).astype(str)
    df["stok"] = pd.to_numeric(df["stok"], errors="coerce").fillna(0).astype(int)
    df["maks_hari"] = pd.to_numeric(df["maks_hari"], errors="coerce").fillna(14).astype(int).clip(lower=1)
    df.loc[df["kondisi"] == "", "kondisi"] = "Tersedia"
    return df[INVENTORY_COLUMNS]


def save_inventory(folder, df):
    out = df.copy()
    for col in INVENTORY_COLUMNS:
        if col not in out.columns:
            out[col] = 0 if col == "stok" else (14 if col == "maks_hari" else "")
    out[INVENTORY_COLUMNS].to_csv(Path(folder) / "inventaris.csv", index=False)


def load_transactions(folder):
    path = Path(folder) / "transaksi.csv"
    if not path.exists():
        seed_data(folder)
    df = pd.read_csv(path, dtype=str)
    for col in TRANSACTION_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    text_cols = [
        "id_transaksi", "nama", "nim", "kode_barang", "nama_item",
        "tanggal_pinjam", "jatuh_tempo", "tanggal_kembali", "status",
        "keperluan", "metode_bayar", "status_bayar",
    ]
    for col in text_cols:
        df[col] = df[col].fillna("").astype(str)
    df.loc[df["metode_bayar"] == "", "metode_bayar"] = "Tunai di Loket"
    df.loc[df["status_bayar"] == "", "status_bayar"] = "Lunas"
    df["jumlah"] = pd.to_numeric(df["jumlah"], errors="coerce").fillna(1).astype(int)
    df["denda"] = pd.to_numeric(df["denda"], errors="coerce").fillna(0).astype(int)
    df["biaya_pinjam"] = pd.to_numeric(df["biaya_pinjam"], errors="coerce").fillna(0).astype(int)
    return df[TRANSACTION_COLUMNS]


def save_transactions(folder, df):
    out = df.copy()
    for col in TRANSACTION_COLUMNS:
        if col not in out.columns:
            out[col] = 0 if col in ("jumlah", "denda", "biaya_pinjam") else ""
    out[TRANSACTION_COLUMNS].to_csv(Path(folder) / "transaksi.csv", index=False)


# =============================================================================
# 4. MANAJEMEN KATEGORI & INVENTARIS
# =============================================================================
def _ensure_category(folder, category):
    settings = load_settings(folder)
    if category not in settings["categories"]:
        settings["categories"].append(category)
        save_settings(folder, settings)


def _validate_item_fields(nama, kategori, stok):
    nama_clean = str(nama).strip()
    kat_clean = str(kategori).strip()
    if not nama_clean:
        raise ValueError("Nama barang wajib diisi.")
    if not kat_clean:
        raise ValueError("Kategori wajib dipilih atau diisi.")
    if int(stok) < 0:
        raise ValueError("Stok tidak boleh negatif.")
    return nama_clean, kat_clean


def get_categories(folder):
    cats = list(load_settings(folder).get("categories", DEFAULT_CATEGORIES))
    inv = load_inventory(folder)
    for c in inv["kategori"].dropna().astype(str):
        c_clean = c.strip()
        if c_clean and c_clean not in cats:
            cats.append(c_clean)
    return cats


def add_category(folder, name):
    clean = str(name).strip()
    if not clean:
        raise ValueError("Nama kategori tidak boleh kosong.")
    settings = load_settings(folder)
    if clean in settings["categories"]:
        raise ValueError("Kategori sudah ada.")
    settings["categories"].append(clean)
    save_settings(folder, settings)


def rename_category(folder, old_name, new_name):
    old_clean = str(old_name).strip()
    new_clean = str(new_name).strip()
    if not new_clean:
        raise ValueError("Nama kategori baru wajib diisi.")
    settings = load_settings(folder)
    if old_clean not in settings["categories"]:
        raise ValueError("Kategori asal tidak ditemukan.")
    if new_clean != old_clean and new_clean in settings["categories"]:
        raise ValueError("Nama kategori baru sudah digunakan.")

    daftar_baru = []
    for c in settings["categories"]:
        daftar_baru.append(new_clean if c == old_clean else c)
    settings["categories"] = daftar_baru
    save_settings(folder, settings)

    inv = load_inventory(folder)
    if len(inv):
        inv.loc[inv["kategori"] == old_clean, "kategori"] = new_clean
        save_inventory(folder, inv)


def delete_category(folder, name):
    clean = str(name).strip()
    inv = load_inventory(folder)
    if len(inv) and (inv["kategori"] == clean).any():
        raise ValueError("Kategori masih dipakai oleh item inventaris.")
    settings = load_settings(folder)
    if len(settings["categories"]) <= 1:
        raise ValueError("Minimal harus ada satu kategori.")
    settings["categories"] = [c for c in settings["categories"] if c != clean]
    save_settings(folder, settings)


def add_item(folder, kode, nama, kategori, stok, lokasi="", keterangan="", kondisi="Tersedia", maks_hari=14, gambar=""):
    kode_clean = str(kode).strip().upper()
    if not kode_clean:
        raise ValueError("Kode dan nama barang wajib diisi.")
    nama_clean, kat_clean = _validate_item_fields(nama, kategori, stok)

    inv = load_inventory(folder)
    if kode_clean in inv["kode"].astype(str).str.upper().tolist():
        raise ValueError("Kode barang sudah digunakan.")

    _ensure_category(folder, kat_clean)
    if kat_clean == "Buku":
        item = Buku(kode_clean, nama_clean, int(stok), lokasi.strip(), keterangan.strip(), kondisi, int(maks_hari), gambar.strip())
    elif kat_clean == "Alat Lab":
        item = AlatLab(kode_clean, nama_clean, int(stok), lokasi.strip(), keterangan.strip(), kondisi, int(maks_hari), gambar.strip())
    elif kat_clean == "Fasilitas Kampus":
        item = FasilitasKampus(kode_clean, nama_clean, int(stok), lokasi.strip(), keterangan.strip(), kondisi, int(maks_hari), gambar.strip())
    else:
        item = ItemInventaris(kode_clean, nama_clean, kat_clean, int(stok), lokasi.strip(), keterangan.strip(), kondisi, int(maks_hari), gambar.strip())

    inv.loc[len(inv)] = item.to_record()
    save_inventory(folder, inv)


def update_item(folder, kode, nama, kategori, stok, lokasi, keterangan, new_kode=None, kondisi=None, maks_hari=None, gambar=None):
    inv = load_inventory(folder)
    matches = inv.index[inv["kode"] == kode]
    if not len(matches):
        raise ValueError("Item tidak ditemukan.")
    nama_clean, kat_clean = _validate_item_fields(nama, kategori, stok)

    idx = matches[0]
    target_kode = str(new_kode).strip().upper() if new_kode is not None and str(new_kode).strip() else kode
    if target_kode != kode and target_kode in inv["kode"].astype(str).str.upper().tolist():
        raise ValueError(f"Kode baru {target_kode} sudah dipakai item lain.")

    _ensure_category(folder, kat_clean)
    inv.loc[idx, ["kode", "nama", "kategori", "stok", "lokasi", "keterangan"]] = [
        target_kode, nama_clean, kat_clean, int(stok), str(lokasi).strip(), str(keterangan).strip(),
    ]
    if kondisi is not None:
        inv.loc[idx, "kondisi"] = str(kondisi).strip() or "Tersedia"
    if maks_hari is not None:
        inv.loc[idx, "maks_hari"] = max(1, int(maks_hari))
    if gambar is not None:
        inv.loc[idx, "gambar"] = str(gambar).strip()
    save_inventory(folder, inv)

    if target_kode != kode:
        trx = load_transactions(folder)
        if len(trx) and (trx["kode_barang"] == kode).any():
            trx.loc[trx["kode_barang"] == kode, "kode_barang"] = target_kode
            save_transactions(folder, trx)


def delete_item(folder, kode):
    trx = load_transactions(folder)
    if len(trx) and ((trx["kode_barang"] == kode) & (trx["status"] == "Dipinjam")).any():
        raise ValueError("Item masih memiliki transaksi aktif dan tidak dapat dihapus.")
    inv = load_inventory(folder)
    save_inventory(folder, inv[inv["kode"] != kode])


# =============================================================================
# 5. TRANSAKSI PEMINJAMAN, PEMBAYARAN, PENGEMBALIAN & DENDA
# =============================================================================
def _safe_date(raw):
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _find_tx_index(trx, tid):
    match = trx.index[trx["id_transaksi"].astype(str) == str(tid)]
    if not len(match):
        raise ValueError("ID transaksi tidak ditemukan.")
    return int(match[0])


def _adjust_stock(inv, kode, delta):
    item_idx = inv.index[inv["kode"] == kode]
    if not len(item_idx):
        return False
    inv.loc[item_idx[0], "stok"] = int(inv.loc[item_idx[0], "stok"]) + int(delta)
    return True


def calculate_loan_fee(folder, jumlah, durasi_hari):
    """Hitung biaya layanan sederhana: jumlah unit x durasi hari x tarif harian."""
    fee_rate = int(load_settings(folder).get("loan_fee_per_day", LOAN_FEE_PER_DAY))
    return max(1, int(jumlah)) * max(1, int(durasi_hari)) * fee_rate


def create_loan(folder, nama, nim, kode, jumlah, lama, tgl_mulai, tgl_selesai=None, keperluan="", metode_bayar="QRIS Kampus", biaya_pinjam=None):
    nama_clean = str(nama).strip()
    nim_clean = str(nim).strip()
    if not nama_clean or not nim_clean:
        raise ValueError("Nama dan NIM/nomor identitas wajib diisi.")
    if len(nim_clean) < 5:
        raise ValueError("NIM/nomor identitas minimal 5 karakter.")

    if tgl_selesai is None:
        tgl_selesai = tgl_mulai + timedelta(days=int(lama))
    if tgl_selesai < tgl_mulai:
        raise ValueError("Tanggal selesai tidak boleh sebelum tanggal mulai.")

    inv = load_inventory(folder)
    match = inv.index[inv["kode"] == kode]
    if not len(match):
        raise ValueError("Barang tidak ditemukan.")
    idx = match[0]

    if str(inv.loc[idx, "kondisi"]) == "Maintenance":
        raise ValueError("Item ini sedang dalam perawatan (Maintenance) dan belum dapat dipinjam.")

    maks_hari = int(inv.loc[idx, "maks_hari"])
    durasi = max(1, (tgl_selesai - tgl_mulai).days)
    if durasi > maks_hari:
        raise ValueError(f"Durasi melebihi batas maksimal ({maks_hari} hari) untuk item ini.")

    stock = int(inv.loc[idx, "stok"])
    if int(jumlah) < 1:
        raise ValueError("Jumlah minimal 1.")
    if int(jumlah) > stock:
        raise ValueError(f"Stok tidak cukup. Tersedia {stock} unit.")

    trx = load_transactions(folder)
    next_num = 1
    if len(trx):
        nums = pd.to_numeric(trx["id_transaksi"].astype(str).str.replace("TRX-", "", regex=False), errors="coerce").dropna()
        if len(nums):
            next_num = int(nums.max()) + 1

    tid = f"TRX-{next_num:04d}"
    inv.loc[idx, "stok"] = stock - int(jumlah)
    save_inventory(folder, inv)

    total_fee = calculate_loan_fee(folder, int(jumlah), durasi) if biaya_pinjam is None else max(0, int(biaya_pinjam))
    method_clean = str(metode_bayar or "QRIS Kampus").strip()
    pay_status = "Bayar di Loket" if method_clean == "Tunai di Loket" else "Lunas"

    loan = Peminjaman(
        tid, nama_clean, nim_clean, kode, str(inv.loc[idx, "nama"]),
        jumlah, tgl_mulai.isoformat(), tgl_selesai.isoformat(), str(keperluan).strip(),
        biaya_pinjam=total_fee, metode_bayar=method_clean, status_bayar=pay_status,
    )
    trx.loc[len(trx)] = loan.to_record()
    save_transactions(folder, trx)
    return tid


def mark_loan_paid(folder, tid):
    trx = load_transactions(folder)
    idx = _find_tx_index(trx, tid)
    trx.loc[idx, "status_bayar"] = "Lunas"
    save_transactions(folder, trx)


def return_loan(folder, tid, actual):
    trx = load_transactions(folder)
    inv = load_inventory(folder)
    fine_rate = int(load_settings(folder).get("fine_per_day", FINE_PER_DAY))

    idx = _find_tx_index(trx, tid)
    if trx.loc[idx, "status"] != "Dipinjam":
        raise ValueError("Transaksi sudah dikembalikan.")

    due = date.fromisoformat(str(trx.loc[idx, "jatuh_tempo"])[:10])
    late = max(0, (actual - due).days)
    fee = late * fine_rate

    _adjust_stock(inv, str(trx.loc[idx, "kode_barang"]), int(trx.loc[idx, "jumlah"]))
    trx.loc[idx, ["status", "tanggal_kembali", "denda"]] = ["Dikembalikan", actual.isoformat(), fee]
    save_inventory(folder, inv)
    save_transactions(folder, trx)
    return late, fee


def extend_loan(folder, tid, new_due):
    trx = load_transactions(folder)
    idx = _find_tx_index(trx, tid)
    if trx.loc[idx, "status"] != "Dipinjam":
        raise ValueError("Hanya transaksi aktif yang dapat diperpanjang.")
    start = date.fromisoformat(str(trx.loc[idx, "tanggal_pinjam"])[:10])
    if new_due < start:
        raise ValueError("Tenggat baru tidak boleh sebelum tanggal pinjam.")
    trx.loc[idx, "jatuh_tempo"] = new_due.isoformat()
    save_transactions(folder, trx)


def cancel_transaction(folder, tid):
    trx = load_transactions(folder)
    inv = load_inventory(folder)
    idx = _find_tx_index(trx, tid)
    if trx.loc[idx, "status"] == "Dipinjam":
        if _adjust_stock(inv, str(trx.loc[idx, "kode_barang"]), int(trx.loc[idx, "jumlah"])):
            save_inventory(folder, inv)
    save_transactions(folder, trx[trx["id_transaksi"].astype(str) != str(tid)])


def get_item_booked_dates(folder, kode):
    """Kembalikan jadwal tanggal yang sedang dipinjam untuk kalender."""
    trx = load_transactions(folder)
    if not len(trx):
        return {}, []

    booked_map = {}
    bookings = []
    for _, row in trx[(trx["kode_barang"] == kode) & (trx["status"] == "Dipinjam")].iterrows():
        start = _safe_date(row["tanggal_pinjam"])
        end = _safe_date(row["jatuh_tempo"])
        if not start or not end:
            continue
        qty = int(row["jumlah"])
        bookings.append({
            "id": row["id_transaksi"], "nama": row["nama"], "jumlah": qty,
            "mulai": start.isoformat(), "selesai": end.isoformat(),
        })
        cur = start
        while cur <= end:
            iso = cur.isoformat()
            booked_map[iso] = booked_map.get(iso, 0) + qty
            cur += timedelta(days=1)
    return booked_map, bookings


def enrich_transactions_status(trx, fine_per_day, ref_date=None):
    """Hitung kolom hari_terlambat dan estimasi_denda untuk tiap transaksi."""
    df = trx.copy()
    if df.empty:
        df["hari_terlambat"] = pd.Series(dtype="int")
        df["estimasi_denda"] = pd.Series(dtype="int")
        return df

    today = ref_date or date.today()
    late_days = []
    est_fines = []
    for _, row in df.iterrows():
        due = _safe_date(row["jatuh_tempo"])
        if row["status"] == "Dipinjam":
            late = max(0, (today - due).days) if due else 0
            fine = late * fine_per_day
        else:
            ret = _safe_date(row["tanggal_kembali"])
            late = max(0, (ret - due).days) if (due and ret) else 0
            fine = int(row["denda"])
        late_days.append(late)
        est_fines.append(fine)

    df["hari_terlambat"] = late_days
    df["estimasi_denda"] = est_fines
    return df


def filter_transactions(df, status="Semua", query="", category="Semua", date_range=None):
    """Saring tabel transaksi berdasarkan tanggal, kategori, status, dan kata kunci."""
    out = df.copy()
    if date_range and len(date_range) == 2:
        parsed = pd.to_datetime(out["tanggal_pinjam"], errors="coerce").dt.date
        out = out[(parsed >= date_range[0]) & (parsed <= date_range[1])]
    if category != "Semua" and "kategori" in out.columns:
        out = out[out["kategori"] == category]
    if status == "Terlambat":
        out = out[(out["status"] == "Dipinjam") & (out["hari_terlambat"] > 0)]
    elif status != "Semua":
        out = out[out["status"] == status]

    q = query.strip().lower()
    if q and len(out):
        cocok = []
        for _, row in out.iterrows():
            teks_baris = " ".join(str(val).lower() for val in row.values)
            cocok.append(q in teks_baris)
        out = out[cocok]
    return out


def money(value):
    return "Rp" + f"{int(value):,}".replace(",", ".")
