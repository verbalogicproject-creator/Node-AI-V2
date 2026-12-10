"""Resume pinned large model downloads using bounded HTTP ranges."""

import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PARALLEL_THRESHOLD = 1024**3
CHUNK_SIZE = 16 * 1024**2


def download(url, destination, size):
    path = Path(destination)
    offset = path.stat().st_size if path.exists() else 0
    if offset > size:
        raise ValueError("Partial image component exceeds the pinned size")
    if offset == size:
        return
    common = [
        "curl.exe",
        "--fail",
        "--location",
        "--silent",
        "--show-error",
        "--retry",
        "2",
        "--connect-timeout",
        "15",
        "--speed-time",
        "60",
        "--speed-limit",
        "1024",
    ]
    if size < PARALLEL_THRESHOLD:
        subprocess.run(
            [*common, "--continue-at", "-", "-o", str(path), url], check=True
        )
        return

    workers = 6

    def segment(start):
        end = min(start + CHUNK_SIZE, size) - 1
        count = end - start + 1
        for attempt in range(4):
            try:
                result = subprocess.run(
                    [
                        *common,
                        "--range",
                        f"{start}-{end}",
                        "--max-filesize",
                        str(count),
                        "--write-out",
                        "%{http_code}",
                        url,
                    ],
                    capture_output=True,
                    check=True,
                )
                break
            except subprocess.CalledProcessError as exc:
                if exc.returncode not in {18, 28, 52, 55, 56, 92} or attempt == 3:
                    raise
                time.sleep(2**attempt)
        if len(result.stdout) != count + 3 or result.stdout[-3:] != b"206":
            raise ValueError(f"Invalid HTTP range for component at byte {start}")
        return memoryview(result.stdout)[:count]

    with path.open("ab") as out, ThreadPoolExecutor(max_workers=workers) as pool:
        while offset < size:
            starts = range(offset, min(size, offset + workers * CHUNK_SIZE), CHUNK_SIZE)
            for block in pool.map(segment, starts):
                out.write(block)
                offset += len(block)
            out.flush()
