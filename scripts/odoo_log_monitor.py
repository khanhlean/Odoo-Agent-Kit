# ===============================================================================
# Follow the log with default patterns
# > python scripts/odoo_log_monitor.py odoo.log

# Print current content only, do not follow
# > python scripts/odoo_log_monitor.py odoo.log --no-follow

# Follow with custom patterns
# > python scripts/odoo_log_monitor.py odoo.log -p ERROR SQL WARNING

# Show every log level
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
        """Truncate the log file when it grows past max_log_mb"""
        if self.max_log_mb <= 0 or not self.log_file.exists():
            return
            
        try:
            # Size comes from OS metadata, so this is cheap
            size_mb = self.log_file.stat().st_size / (1024 * 1024)
            if size_mb > self.max_log_mb:
                print(f"🧹 Log file exceeds {self.max_log_mb}MB (now {size_mb:.2f}MB). Truncating...")
                self.log_file.write_text("", encoding="utf-8")
        except PermissionError:
            # Odoo may hold a lock on the file: skip this round with a short warning
            print("⚠️ Log file is locked by another process, skipping truncation this round.")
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
                cmd_to_run[0] = sys.executable  # Use the active (venv) interpreter instead of the system python

            cmd_str = " ".join(cmd_to_run)
            print(f"🚀 Starting background process: {cmd_str}")
            # Run Odoo as a child process
            self.process = subprocess.Popen(cmd_to_run, shell=False)
            
            # Wait until the log file exists before validating it
            if not self.log_file.exists():
                print(f"⏳ Waiting for {self.log_file} to be created...")
                while not self.log_file.exists():
                    time.sleep(0.3)

        self._validate_log_file()

        print(f"📊 Monitoring Odoo logs: {self.log_file}")
        print("Press Ctrl+C to exit...")
        print("-" * 80)

        try:
            with self.log_file.open("r", encoding="utf-8", errors="ignore") as f:
                # When launching a command, skip old content and start from the end of the file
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
                print("🛑 Stopping background process (Odoo server)...")
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
        except Exception as e:
            print(f"Error reading log file: {e}")
            sys.exit(1)


def main():
    # Avoid UnicodeEncodeError on legacy Windows consoles (cp1252/cp437)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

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
        help="Command to launch in the background, e.g. the Odoo server (must be last)",
    )

    parser.add_argument(
        "--max-log-mb",
        type=int,
        default=50,
        help="Truncate the log when it exceeds this size in MB, 0 = never (default: 50)",
    )

    args = parser.parse_args()

    tailer = OdooLogTailer(
        log_file=args.log_file, patterns=args.patterns, follow=not args.no_follow, cmd=args.cmd, max_log_mb=args.max_log_mb
    )

    tailer.display_logs()


if __name__ == "__main__":
    main()