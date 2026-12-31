"""Rebuilt: team B's program from build/, given the same input."""
import sys, adapter
from pathlib import Path
sys.argv = ["adapter", sys.executable, str(Path(__file__).resolve().parents[1] / "build" / "audit_new.py")]
adapter.main()
