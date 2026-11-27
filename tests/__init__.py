import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1] / "BPM_Court_Scanner_App"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
