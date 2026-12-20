"""The library that runs the embedding model sends no usage data to its maker."""

import subprocess
import sys

import pytest

# Runs in a new Python process, and prints the setting at the moment onnxruntime is imported.
CHECK = """
import importlib, os, sys

class Watch:
    def find_spec(self, name, path=None, target=None):
        if name == "onnxruntime":
            print("telemetry disabled:", os.environ.get("ORT_DISABLE_TELEMETRY"))

sys.meta_path.insert(0, Watch())
importlib.import_module(sys.argv[1])
"""


@pytest.mark.parametrize("module", ["insurance_mcp.main", "insurance_database.embed"])
def test_telemetry_is_off_before_onnxruntime_is_imported(module):
    result = subprocess.run(
        [sys.executable, "-c", CHECK, module], capture_output=True, text=True, check=True
    )

    assert "telemetry disabled: 1" in result.stdout
