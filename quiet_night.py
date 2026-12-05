"""Run the Quiet Night comparison and its focused tests using only the standard library."""
from pathlib import Path
import subprocess
import sys


def main():
    cwd = Path(__file__).resolve().parent / "gap-aware-ledger"
    def run(*args):
        subprocess.run([sys.executable, "-B", "-m", *args], cwd=cwd, check=True)
    run("canary.compare")
    for module in ("test_canary.py", "test_mcp_coverage.py", "test_webhook.py"):
        run("unittest", "discover", "-s", "tests", "-p", module)


if __name__ == "__main__":
    main()
