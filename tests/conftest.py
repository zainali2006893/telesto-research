"""Shared test setup. All test data is FAKE (made up), see examples/FAKECO/README.md."""
import sys
from pathlib import Path

POD = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(POD / "tools"))
EXAMPLE = POD / "examples" / "FAKECO"
