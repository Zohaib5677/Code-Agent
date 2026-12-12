import sys
import os
from pathlib import Path

# When running from src/ directly, make sure src/ is on sys.path
_src = Path(__file__).parent
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

# When bundled by PyInstaller the temp extraction dir also needs to be on path
if getattr(sys, "frozen", False):
    _bundle = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    if str(_bundle) not in sys.path:
        sys.path.insert(0, str(_bundle))

from gui.window import MainWindow


def main() -> None:
    app = MainWindow()
    app.mainloop()


if __name__ == "__main__":
    main()
