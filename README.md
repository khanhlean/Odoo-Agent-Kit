# Odoo-Devtool

Công cụ phát triển Odoo dùng ở local.

| Thành phần | Dùng để |
|---|---|
| `local_debug/` | Addon debug local (HUD, SQL console, đăng nhập nhanh), xem `local_debug/README.md` |
| `scripts/odoo_log_monitor.py` | Lọc và tô màu log Odoo, có thể bọc lệnh chạy Odoo (`--cmd`) |
| `scripts/run_odoo_w_monitor.bat` | Chạy Odoo kèm log monitor; sửa `ODOO_ROOT`, `DB`, `MODULE` ở đầu file theo máy |

`scripts/` không có `__manifest__.py` nên Odoo bỏ qua khi repo nằm trong `addons_path`.
