"""Create an actual executable for the subprocess capture tests on each host."""
import os
from pathlib import Path
import sys


def make_test_cli(directory: Path, source: str) -> Path:
    script = directory / "codex-fixture.py"
    script.write_text(source, encoding="utf-8")
    if os.name == "nt":
        wrapper = directory / "codex-fixture.cmd"
        wrapper.write_text(f'@"{sys.executable}" "%~dp0codex-fixture.py" %*\n', encoding="utf-8")
        return wrapper
    script.chmod(0o755)
    return script
