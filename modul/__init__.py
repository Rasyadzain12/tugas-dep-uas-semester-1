from modul.admin import render_admin
from modul.auth import render_auth_portal
from modul.user import render_beranda, render_katalog, render_pengembalian, render_pinjam

__all__ = [
    "render_auth_portal",
    "render_beranda",
    "render_katalog",
    "render_pinjam",
    "render_pengembalian",
    "render_admin",
]
