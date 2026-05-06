from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Two sibling projects share keys/JWT logic; expose the orchestrator's
# signer to tests so we exercise both sides together.
ORCH_SRC = ROOT.parent / "a2a_orchestrator" / "src"
sys.path.insert(0, str(ORCH_SRC))
