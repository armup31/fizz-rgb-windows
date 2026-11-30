import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fizz_win.daemon import run_daemon


if __name__ == "__main__":
    args = set(sys.argv[1:])
    run_daemon(
        mock="--mock" in args,
        with_tray="--tray" in args or not args,
        open_ui="--open-ui" in args or "--silent" not in args,
    )
