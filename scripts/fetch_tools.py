"""Optional command-line setup for source users."""
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from linkdrop.setup_tools import install_tools
from linkdrop.i18n import translate

if __name__ == "__main__":
    install_tools(ROOT / "tools", threading.Event(), lambda key, **values: print(translate("en", key, **values)))
