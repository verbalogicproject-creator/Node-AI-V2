"""Stream a bounded workspace shell check and keep the full transcript for inspection."""

import os
import signal
import subprocess
import time
from pathlib import Path
from threading import Thread
from uuid import uuid4


def check(command, cwd, state, timeout, *, notify=None, cancelled=None):
    folder = Path(state) / "checks" / uuid4().hex
    folder.mkdir(parents=True)
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    proc = subprocess.Popen(
        command,
        shell=True,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **options,
    )
    captured = {}

    def collect(name, stream, maximum):
        excerpt = bytearray()
        with stream, (folder / (name + ".log")).open("wb") as log:
            while block := stream.read1(8192):
                log.write(block)
                log.flush()
                excerpt.extend(block[: max(0, maximum - len(excerpt))])
                if notify:
                    notify(block.decode(errors="replace"))
        captured[name] = excerpt.decode(errors="replace")

    threads = [
        Thread(target=collect, args=args, daemon=True)
        for args in (("stdout", proc.stdout, 3000), ("stderr", proc.stderr, 1500))
    ]
    for worker in threads:
        worker.start()
    start = time.monotonic()
    try:
        while proc.poll() is None:
            if cancelled and cancelled():
                raise InterruptedError("Build cancellation requested")
            if time.monotonic() - start > timeout:
                raise TimeoutError(
                    f"Command timed out after {timeout}s. Output in {folder}"
                )
            time.sleep(0.1)
    except BaseException:
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                )
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        raise
    finally:
        for worker in threads:
            worker.join(timeout=1)
    return {
        **captured,
        "exit_code": proc.returncode,
        "command": command,
        "log_dir": str(folder),
        "seconds": round(time.monotonic() - start, 3),
    }
