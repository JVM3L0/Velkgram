import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent / "js" / "push_test.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_service_worker_and_page_script_behave() -> None:
    result = subprocess.run(
        ["node", str(SCRIPT)], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
