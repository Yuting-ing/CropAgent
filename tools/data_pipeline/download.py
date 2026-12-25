"""Download selected Sentinel-2/HLS assets for the data preparation pipeline."""

import os
import shutil
import time
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

import requests

from .errors import DataPipelineError
from .manifest import file_record, sanitize_name


DEFAULT_ASSET_CANDIDATES = {
    "B02": ("B02_10m", "B02"),
    "B03": ("B03_10m", "B03"),
    "B04": ("B04_10m", "B04"),
    "B08": ("B08_10m", "B08"),
    "B11": ("B11_20m", "B11"),
    "B12": ("B12_20m", "B12"),
    "B8A": ("B8A_20m", "B8A"),
    "SCL": ("SCL_20m", "SCL"),
    "Fmask": ("Fmask", "Fmask_30m"),
}


def resolve_asset_key(assets, band, asset_map=None):
    """Resolve a logical band name to a STAC asset key."""
    assets = assets or {}
    if asset_map and band in asset_map:
        candidate = asset_map[band]
        if candidate in assets:
            return candidate
        raise DataPipelineError(
            "download",
            "场景缺少指定资产：%s -> %s" % (band, candidate),
            {"band": band, "asset_key": candidate, "available_assets": sorted(assets)},
        )

    candidates = list(DEFAULT_ASSET_CANDIDATES.get(band, (band,)))
    for candidate in candidates:
        if candidate in assets:
            return candidate

    # Case-insensitive fallback for custom/local STAC fixtures.
    lowered = {str(key).lower(): key for key in assets}
    for candidate in candidates:
        if candidate.lower() in lowered:
            return lowered[candidate.lower()]

    raise DataPipelineError(
        "download",
        "场景缺少 %s 波段对应的资产" % band,
        {"band": band, "candidates": candidates, "available_assets": sorted(assets)},
    )


def asset_href(asset_value):
    if isinstance(asset_value, str) and asset_value.strip():
        return asset_value.strip()
    if isinstance(asset_value, dict):
        for key in ("href", "url", "path", "source"):
            value = asset_value.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    raise DataPipelineError("download", "资产缺少可用的 href/URL", {"asset": asset_value})


def resolve_asset_source(primary_source, asset_metadata=None):
    """Choose an accessible source, preferring CDSE HTTPS alternate over s3://."""
    asset_metadata = asset_metadata or {}
    source_text = str(primary_source)
    if Path(source_text).is_file() or (
        len(source_text) >= 3 and source_text[1] == ":" and source_text[2] in ("\\", "/")
    ):
        return primary_source, {
            "original_source": primary_source,
            "used_alternate": None,
        }
    parsed = urlparse(source_text)
    scheme = parsed.scheme.lower()
    alternate = None
    for key in ("alternate_https", "alternate_https_href", "https_alternate"):
        value = asset_metadata.get(key)
        if isinstance(value, str) and value.strip():
            alternate = value.strip()
            break
    if alternate is None and isinstance(asset_metadata.get("alternate"), dict):
        alternate = ((asset_metadata["alternate"].get("https") or {}).get("href"))

    if scheme == "s3":
        if alternate:
            return alternate, {
                "original_source": primary_source,
                "used_alternate": "https",
            }
        raise DataPipelineError(
            "download",
            "S3 资产缺少 HTTPS alternate，无法直接下载。CDSE 资产请使用 OIDC Token 或提供本地/公开 HTTPS 资产。",
            {"source": primary_source},
        )

    if scheme in ("http", "https"):
        return primary_source, {
            "original_source": primary_source,
            "used_alternate": None,
        }
    if scheme in ("", "file"):
        return primary_source, {
            "original_source": primary_source,
            "used_alternate": None,
        }
    raise DataPipelineError(
        "download",
        "不支持的资产地址协议：%s" % (scheme or "<local>"),
        {"source": primary_source},
    )


def _source_suffix(source, fallback=".tif"):
    text = str(source)
    path_candidate = Path(text)
    if path_candidate.suffix:
        suffix = path_candidate.suffix.lower()
        if 1 < len(suffix) <= 10:
            return suffix
    parsed = urlparse(text)
    suffix = Path(unquote(parsed.path)).suffix.lower()
    if 1 < len(suffix) <= 10:
        return suffix
    return fallback


def _file_uri_to_path(source):
    parsed = urlparse(source)
    path_text = url2pathname(unquote(parsed.path))
    if parsed.netloc and parsed.netloc not in ("", "localhost"):
        path_text = "//" + parsed.netloc + path_text
    return Path(path_text)


def _copy_local(source_path, destination):
    source = Path(source_path)
    if not source.exists() or not source.is_file():
        raise DataPipelineError("download", "本地资产不存在：%s" % source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != destination.resolve():
        shutil.copyfile(str(source), str(destination))


def _auth_headers(source, headers=None):
    result = dict(headers or {})
    if "Authorization" in result:
        return result
    token = os.environ.get("CDSE_ACCESS_TOKEN") or os.environ.get("CDSE_TOKEN")
    host = urlparse(str(source)).netloc.lower()
    if token and "dataspace.copernicus.eu" in host:
        result["Authorization"] = "Bearer " + token
    return result


def download_asset(source, destination, session=None, timeout=60, max_retries=2, headers=None):
    """Download/copy one asset.

    Supports local paths, file:// URIs, http:// and https:// URLs.
    ``max_retries`` is the number of retries after the first failed attempt.
    CDSE HTTPS assets require env ``CDSE_ACCESS_TOKEN`` (or ``CDSE_TOKEN``).
    """
    if not source or not isinstance(source, str):
        raise DataPipelineError("download", "资产地址为空或格式无效")

    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)

    source_path = Path(source)
    if source_path.is_file():
        _copy_local(source_path, destination)
        return

    parsed = urlparse(source)
    if parsed.scheme == "file":
        _copy_local(_file_uri_to_path(source), destination)
        return

    if parsed.scheme not in ("http", "https"):
        raise DataPipelineError(
            "download",
            "不支持的资产地址协议：%s" % (parsed.scheme or "<local>"),
            {"source": source},
        )

    client = session or requests.Session()
    effective_headers = _auth_headers(source, headers=headers)
    last_error = None
    for attempt in range(int(max_retries) + 1):
        temporary = destination.with_name(destination.name + ".part")
        try:
            with client.get(source, stream=True, timeout=timeout, headers=effective_headers) as response:
                if response.status_code in (401, 403):
                    raise DataPipelineError(
                        "download",
                        "资产下载被拒绝（HTTP %s）。CDSE 资产需要 OIDC Token：请设置 CDSE_ACCESS_TOKEN，或使用本地/公开 HTTP(S) 资产。" % response.status_code,
                        {"source": source, "status_code": response.status_code},
                    )
                response.raise_for_status()
                with temporary.open("wb") as handle:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            handle.write(chunk)
            temporary.replace(destination)
            return
        except DataPipelineError:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            raise
        except Exception as exc:  # noqa: BLE001 - retry network/client errors
            last_error = exc
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            if attempt < int(max_retries):
                time.sleep(min(0.5 * (attempt + 1), 2.0))

    raise DataPipelineError(
        "download",
        "资产下载失败：%s" % source,
        {"source": source, "error": str(last_error)},
    )


def download_scene_assets(
    scenes,
    output_dir,
    bands=None,
    scl_band="SCL",
    asset_map=None,
    timeout=60,
    max_retries=2,
    session=None,
):
    """Download required assets for every scene.

    Returns a structured record with local paths and SHA256 checksums.
    """
    bands = list(bands or ["B02", "B03", "B04", "B08"])
    required = list(dict.fromkeys(bands + ([scl_band] if scl_band else [])))
    output_root = Path(output_dir)
    output_root.mkdir(parents=True, exist_ok=True)

    downloaded_scenes = []
    for index, scene in enumerate(scenes or []):
        if not isinstance(scene, dict):
            raise DataPipelineError("download", "场景记录必须是 JSON 对象", {"index": index})
        assets = scene.get("assets") or {}
        asset_metadata = scene.get("asset_metadata") or {}
        scene_id = str(scene.get("id") or scene.get("scene_id") or "scene_%03d" % (index + 1))
        scene_dir = output_root / sanitize_name(scene_id, "scene")

        downloaded_assets = {}
        for band in required:
            asset_key = resolve_asset_key(assets, band, asset_map=asset_map)
            primary_source = asset_href(assets[asset_key])
            metadata = asset_metadata.get(asset_key) or {}
            source, source_info = resolve_asset_source(primary_source, asset_metadata=metadata)
            suffix = _source_suffix(source)
            destination = scene_dir / (sanitize_name(band, "band") + suffix)
            download_asset(
                source,
                destination,
                session=session,
                timeout=timeout,
                max_retries=max_retries,
            )
            record = file_record(destination, base_dir=output_root)
            record.update({
                "asset_key": asset_key,
                "source": source,
                "original_source": source_info.get("original_source"),
                "used_alternate": source_info.get("used_alternate"),
                "absolute_path": str(destination.resolve()),
            })
            downloaded_assets[band] = record

        downloaded_scenes.append({
            "scene_id": scene_id,
            "datetime": scene.get("datetime"),
            "cloud_cover": scene.get("cloud_cover"),
            "assets": downloaded_assets,
        })

    return {
        "status": "success",
        "output_dir": str(output_root.resolve()),
        "scenes": downloaded_scenes,
    }