import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["SCANPROOF_DB"] = tempfile.mktemp(suffix=".db")
os.environ.pop("GEMINI_API_KEY", None)
