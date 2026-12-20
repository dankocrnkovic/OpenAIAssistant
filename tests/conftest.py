"""Load the HA-independent modules of the component without Home Assistant.

The package __init__.py imports Home Assistant, so a stub package named
``openai_assistant`` pointing at the component folder is registered instead.
"""

from pathlib import Path
import sys
import types

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "openai_assistant"

if "openai_assistant" not in sys.modules:
    package = types.ModuleType("openai_assistant")
    package.__path__ = [str(COMPONENT)]
    sys.modules["openai_assistant"] = package
sys.path.insert(0, str(Path(__file__).resolve().parent))
