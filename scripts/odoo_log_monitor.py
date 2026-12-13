# ===============================================================================
# Theo dõi log với các pattern mặc định
# > python scripts/odoo_log_monitor.py odoo.log

# Chỉ hiển thị log hiện tại, không theo dõi
# > python scripts/odoo_log_monitor.py odoo.log --no-follow

# Theo dõi với patterns tùy chỉnh
# > python scripts/odoo_log_monitor.py odoo.log -p ERROR SQL WARNING

# Hiển thị tất cả log levels
# > python scripts/odoo_log_monitor.py odoo.log -p DEBUG INFO WARNING ERROR CRITICAL SQL

# ===============================================================================

import re
import time
import argparse
from pathlib import Path
from typing import Pattern, Dict, Optional
import sys
import subprocess


class OdooLogTailer:
    """Advanced log tailer specifically designed for Odoo logs"""

    # Color codes for different log levels
    COLORS = {
        "DEBUG": "\033[90m",  # White
        "INFO": "\033[94m",  # Blue
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[43m",  # Red background
        "SQL": "\033[96m",  # Cyan
    }
    RESET = "\033[0m"

    def __init__(self, log_file: str, patterns: Optional[list] = None, follow: bool = True, cmd: Optional[list] = None, max_log_mb: int = 50):
        self.log_file = Path(log_file)
        self.max_log_mb = max_log_mb
        self.follow = follow
        self.cmd = cmd
        self.process: Optional[subprocess.Popen] = None
        self.compiled_patterns = self._compile_patterns(patterns)
        self.log_level_pattern = re.compile(r"(DEBUG|INFO|WARNING|ERROR|CRITICAL)")
        self.sql_pattern = re.compile(r"^(SELECT|UPDATE|DELETE|INSERT|CREATE|ALTER)")

    def _compile_patterns(self, patterns: list) -> Dict[str, Pattern]:
        """Compile search patterns with their respective colors"""
        if not patterns:
            patterns = ["ERROR", "WARNING", "CRITICAL"]

        compiled = {}
        for pattern in patterns:
            if pattern.upper() in self.COLORS:
                compiled[pattern.upper()] = re.compile(pattern, re.IGNORECASE)
        return compiled

    def _get_log_level_color(self, line: str) -> str:
        """Determine log level and return appropriate color"""
        # Check for SQL queries
        if self.sql_pattern.search(line):
            return self.COLORS["SQL"]

        # Check for standard log levels
        level_match = self.log_level_pattern.search(line)
        if level_match:
            level = level_match.group(1)
            return self.COLORS.get(level, self.RESET)

        return self.RESET

    def _colorize_line(self, line: str) -> str:
        """Apply color to log line based on its content"""
        color = self._get_log_level_color(line)

        # Apply additional pattern highlighting
        for pattern_name, pattern in self.compiled_patterns.items():
            if pattern.search(line):
                color = self.COLORS.get(pattern_name, color)
                break

        return f"{color}{line.rstrip()}{self.RESET}"

    def _check_and_clear_log(self):
        """Kiểm tra và dọn dẹp file log lớn bằng cách xoá trắng"""
        if self.max_log_mb <= 0 or not self.log_file.exists():
            return
            
        try:
            # Lấy size qua metatdata OS nên siêu nhanh
            size_mb = self.log_file.stat().st_size / (1024 * 1024)
            if size_mb > self.max_log_mb:
                print(f"🧹 File log vượt quá {self.max_log_mb}MB (hiện tại: {size_mb:.2f}MB). Đang xoá trắng log cũ...")
                self.log_file.write_text("", encoding="utf-8")
        except PermissionError:
            # Nếu Odoo đang khoá file, skip không log gì cả để tránh phiền toái hoặc log 1 cảnh báo nhỏ
            print("⚠️ Log bị khoá bởi tiến trình khác, skip việc xoá log ở lượt này.")
        except Exception:
            pass

    def _validate_log_file(self):
        """Validate log file existence and accessibility"""
        if not self.log_file.exists():
            print(f"Error: Log file '{self.log_file}' not found.")
            sys.exit(1)

        if not self.log_file.is_file():
            print(f"Error: '{self.log_file}' is not a file.")
            sys.exit(1)

    def display_logs(self):
        """Main method to display logs"""
        self._check_and_clear_log()
        start_size = self.log_file.stat().st_size if self.log_file.exists() else 0

        if self.cmd:
            cmd_to_run = list(self.cmd)
            if cmd_to_run and cmd_to_run[0] == "python":
                cmd_to_run[0] = sys.executable  # Ép dùng đúng core Python của .venv thay vì python global của System

            cmd_str = " ".join(cmd_to_run)
            print(f"🚀 Bắt đầu khởi động hệ thống ngầm: {cmd_str}")
            # Chạy Odoo như một tiến trình ngầm
            self.process = subprocess.Popen(cmd_to_run, shell=False)
            
            # Đảm bảo file được tạo trước khi validate
            if not self.log_file.exists():
                print(f"⏳ Đang chờ hệ thống khởi tạo log {self.log_file}...")
                while not self.log_file.exists():
                    time.sleep(0.3)

        self._validate_log_file()

        print(f"📊 Monitoring Odoo logs: {self.log_file}")
        print("Press Ctrl+C to exit...")
        print("-" * 80)

        try:
            with self.log_file.open("r", encoding="utf-8", errors="ignore") as f:
                # Bỏ qua log cũ nếu đang chạy command mới, hoặc di chuyển cuối file
                if self.cmd:
                    f.seek(start_size)
                elif self.follow:
                    f.seek(0, 2)

                while True:
                    line = f.readline()

                    if not line:
                        if not self.follow:
                            break
                        time.sleep(0.1)
                        continue

                    colored_line = self._colorize_line(line)
                    print(colored_line)

        except KeyboardInterrupt:
            print("\n👋 Stopping log monitor...")
            if getattr(self, "process", None):
                print("🛑 Đang đóng tiến trình ngầm (Odoo Server)...")
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
        except Exception as e:
            print(f"Error reading log file: {e}")
            sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Advanced Odoo Log Monitor",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python odoo_log_monitor.py /var/log/odoo/odoo-server.log
  python odoo_log_monitor.py ./odoo.log --no-follow
  python odoo_log_monitor.py ./odoo.log -p ERROR WARNING SQL
        """,
    )

    parser.add_argument("log_file", help="Path to Odoo log file")

    parser.add_argument(
        "-p",
        "--patterns",
        nargs="+",
        default=["ERROR", "WARNING", "CRITICAL"],
        help="Patterns to highlight (default: ERROR WARNING CRITICAL)",
    )

    parser.add_argument(
        "--no-follow",
        action="store_true",
        help="Do not follow log, just display current content",
    )

    parser.add_argument(
        "-c",
        "--cmd",
        nargs=argparse.REMAINDER,
        help="Lệnh khởi chạy nền (VD: start Odoo server)",
    )

    parser.add_argument(
        "--max-log-mb",
        type=int,
        default=50,
        help="Dung lượng tối đa (MB) của log (mặc định: 50)",
    )

    args = parser.parse_args()

    tailer = OdooLogTailer(
        log_file=args.log_file, patterns=args.patterns, follow=not args.no_follow, cmd=args.cmd, max_log_mb=args.max_log_mb
    )

    tailer.display_logs()


if __name__ == "__main__":
    main()