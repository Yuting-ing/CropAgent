"""Small helpers for pipeline manifests, checksums and JSON output."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def utc_now():
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def sanitize_name(value, fallback="item"):
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value or "")).strip("._-")
    return text or fallback


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def file_record(path, base_dir=None):
    resolved = Path(path).resolve()
    if not resolved.exists():
        raise FileNotFoundError("文件不存在：%s" % resolved)
    path_value = str(resolved)
    if base_dir is not None:
        try:
            path_value = str(resolved.relative_to(Path(base_dir).resolve())).replace("\\", "/")
        except ValueError:
            path_value = str(resolved)
    return {
        "path": path_value,
        "size_bytes": resolved.stat().st_size,
        "sha256": sha256_file(resolved),
    }


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return path