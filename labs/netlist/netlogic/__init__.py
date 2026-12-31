"""Netlogic: recover readable, provably equal logic from a finished circuit.

VEER proposes hypotheses about every cell, Triada guards the arithmetic of the
learner, an independent SAT solver has the last word.
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
# triada/app provides triada + triada_rtl (SAT prover); stand provides veer, bridge.
for folder in (REPO / "stand", REPO / "triada" / "app"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

__version__ = "0.1.0"
