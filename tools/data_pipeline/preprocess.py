"""Cloud masking, band alignment and basic preprocessing for Sentinel-2 scenes."""

from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject

from .errors import DataPipelineError
from .manifest import file_record, sanitize_name, write_json


DEFAULT_BANDS = ("B02", "B03", "B04", "B08")
# Sentinel-2 SCL: 0=no data, 1=saturated/defective, 3=cloud shadow,
# 8=cloud medium probability, 9=cloud high probability, 10=thin cirrus, 11=snow/ice.
DEFAULT_SCL_MASKED_CLASSES = (0, 1, 3, 8, 9, 10, 11)


def _asset_path(asset, band):
    candidates = []
    if isinstance(asset, dict):
        for key in ("absolute_path", "path", "source", "href", "local_path"):
            value = asset.get(key)
            if isinstance(value, (str, Path)) and str(value).strip():
                candidates.append(Path(str(value)))
    elif isinstance(asset, (str, Path)):
        candidates = [Path(str(asset))]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    raise DataPipelineError(
        "preprocess",
        "找不到已下载的波段文件：%s" % band,
        {"band": band, "asset": asset},
    )


def _build_target_grid(reference_path, target_crs=None, target_resolution=None):
    with rasterio.open(reference_path) as ref:
        if ref.crs is None:
            raise DataPipelineError(
                "preprocess", "参考波段缺少 CRS：%s" % reference_path
            )
        dst_crs = CRS.from_user_input(target_crs) if target_crs else ref.crs
        if target_crs is None and target_resolution is None:
            return {
                "crs": ref.crs,
                "transform": ref.transform,
                "width": int(ref.width),
                "height": int(ref.height),
            }
        resolution = None
        if target_resolution is not None:
            if isinstance(target_resolution, (list, tuple)):
                resolution = (float(target_resolution[0]), float(target_resolution[1]))
            else:
                resolution = (float(target_resolution), float(target_resolution))
        transform, width, height = calculate_default_transform(
            ref.crs,
            dst_crs,
            ref.width,
            ref.height,
            *ref.bounds,
            resolution=resolution,
        )
        return {
            "crs": dst_crs,
            "transform": transform,
            "width": int(width),
            "height": int(height),
        }


def _same_grid(src, grid):
    return (
        src.crs == grid["crs"]
        and src.transform == grid["transform"]
        and src.width == grid["width"]
        and src.height == grid["height"]
    )


def _read_spectral_band(
    path,
    grid,
    out_nodata,
    apply_scale=False,
    resampling=Resampling.bilinear,
):
    with rasterio.open(path) as src:
        if src.crs is None:
            raise DataPipelineError("preprocess", "波段缺少 CRS：%s" % path)
        values = src.read(1, masked=True).astype(np.float32)
        if apply_scale:
            scale = float(src.scales[0]) if src.scales and src.scales[0] not in (None, 0) else 1.0
            offset = float(src.offsets[0]) if src.offsets and src.offsets[0] is not None else 0.0
            values = values * scale + offset
        filled = np.ma.filled(values, out_nodata).astype(np.float32)
        if _same_grid(src, grid):
            return filled.copy()
        destination = np.full(
            (grid["height"], grid["width"]), out_nodata, dtype=np.float32
        )
        reproject(
            source=filled,
            destination=destination,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=out_nodata,
            dst_transform=grid["transform"],
            dst_crs=grid["crs"],
            dst_nodata=out_nodata,
            resampling=resampling,
        )
        return destination


def _read_scl_band(path, grid):
    with rasterio.open(path) as src:
        if src.crs is None:
            raise DataPipelineError("preprocess", "SCL 缺少 CRS：%s" % path)
        values = src.read(1, masked=True)
        filled = np.ma.filled(values, 0).astype(np.uint8)
        if _same_grid(src, grid):
            return filled.copy()
        destination = np.zeros((grid["height"], grid["width"]), dtype=np.uint8)
        reproject(
            source=filled,
            destination=destination,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=None,
            dst_transform=grid["transform"],
            dst_crs=grid["crs"],
            dst_nodata=0,
            resampling=Resampling.nearest,
        )
        return destination


def _band_stats(array, out_nodata):
    valid = array[array != out_nodata]
    if valid.size == 0:
        return {"min": None, "max": None, "mean": None}
    return {
        "min": float(valid.min()),
        "max": float(valid.max()),
        "mean": round(float(valid.mean()), 6),
    }


def preprocess_scene(
    scene,
    output_dir,
    bands=None,
    scl_band="SCL",
    cloud_classes=None,
    target_crs=None,
    target_resolution=None,
    apply_scale=False,
    output_nodata=-9999.0,
    resampling=None,
):
    """Apply cloud masking and grid alignment to one downloaded scene.

    Outputs:
      - ``preprocessed.tif``: selected bands, float32, cloud/invalid pixels set to output_nodata;
      - ``cloud_mask.tif``: uint8, 1=masked (cloud/shadow/snow/nodata), 0=clear;
      - ``preprocess_report.json``: grid, mask and band statistics.
    """
    bands = list(bands or DEFAULT_BANDS)
    if not bands:
        raise DataPipelineError("preprocess", "bands 不能为空")
    if not isinstance(scene, dict) or not isinstance(scene.get("assets"), dict):
        raise DataPipelineError("preprocess", "场景或 assets 字段格式无效")
    scene_id = str(scene.get("scene_id") or scene.get("id") or "scene")
    output_nodata = float(output_nodata)
    mask_classes = set(int(value) for value in (cloud_classes or DEFAULT_SCL_MASKED_CLASSES))
    mask_classes.add(0)
    resampling = resampling or Resampling.bilinear

    band_paths = {
        band: _asset_path(scene["assets"].get(band), band)
        for band in bands
    }
    scl_path = None
    if scl_band:
        scl_path = _asset_path(scene["assets"].get(scl_band), scl_band)

    grid = _build_target_grid(
        band_paths[bands[0]],
        target_crs=target_crs,
        target_resolution=target_resolution,
    )
    band_arrays = [
        _read_spectral_band(
            band_paths[band],
            grid,
            out_nodata=output_nodata,
            apply_scale=bool(apply_scale),
            resampling=resampling,
        )
        for band in bands
    ]

    if scl_path is not None:
        scl_array = _read_scl_band(scl_path, grid)
        masked = np.isin(scl_array, sorted(mask_classes))
    else:
        scl_array = None
        masked = np.zeros((grid["height"], grid["width"]), dtype=bool)

    for array in band_arrays:
        masked = masked | (array == output_nodata)
    for array in band_arrays:
        array[masked] = output_nodata

    scene_dir = Path(output_dir) / sanitize_name(scene_id, "scene")
    scene_dir.mkdir(parents=True, exist_ok=True)
    preprocessed_path = scene_dir / "preprocessed.tif"
    cloud_mask_path = scene_dir / "cloud_mask.tif"
    report_path = scene_dir / "preprocess_report.json"

    profile = {
        "driver": "GTiff",
        "height": grid["height"],
        "width": grid["width"],
        "count": len(bands),
        "dtype": "float32",
        "crs": grid["crs"],
        "transform": grid["transform"],
        "nodata": output_nodata,
        "compress": "deflate",
    }
    with rasterio.open(preprocessed_path, "w", **profile) as dst:
        dst.write(np.stack(band_arrays, axis=0))
        for index, band in enumerate(bands, start=1):
            dst.set_band_description(index, band)

    mask_profile = {
        "driver": "GTiff",
        "height": grid["height"],
        "width": grid["width"],
        "count": 1,
        "dtype": "uint8",
        "crs": grid["crs"],
        "transform": grid["transform"],
        "compress": "deflate",
    }
    with rasterio.open(cloud_mask_path, "w", **mask_profile) as dst:
        dst.write(masked.astype(np.uint8), 1)
        dst.set_band_description(1, "masked_cloud_or_invalid (1=masked, 0=clear)")

    total_pixels = int(grid["width"] * grid["height"])
    masked_pixels = int(masked.sum())
    clear_pixels = total_pixels - masked_pixels
    report = {
        "status": "success",
        "scene_id": scene_id,
        "datetime": scene.get("datetime"),
        "bands": bands,
        "scl_band": scl_band,
        "masked_scl_classes": sorted(mask_classes),
        "apply_scale": bool(apply_scale),
        "output_nodata": output_nodata,
        "grid": {
            "width": grid["width"],
            "height": grid["height"],
            "crs": str(grid["crs"]),
            "transform": list(grid["transform"])[:6],
            "resolution": [abs(float(grid["transform"].a)), abs(float(grid["transform"].e))],
        },
        "total_pixels": total_pixels,
        "masked_pixels": masked_pixels,
        "clear_pixels": clear_pixels,
        "masked_ratio": round(masked_pixels / total_pixels, 6) if total_pixels else 0.0,
        "band_stats": {
            band: _band_stats(array, output_nodata)
            for band, array in zip(bands, band_arrays)
        },
        "outputs": {
            "preprocessed": file_record(preprocessed_path, base_dir=output_dir),
            "cloud_mask": file_record(cloud_mask_path, base_dir=output_dir),
        },
        "warnings": (
            ["云掩膜后没有剩余有效像元"] if clear_pixels == 0 else []
        ),
    }
    write_json(report_path, report)

    return {
        "status": "success",
        "scene_id": scene_id,
        "preprocessed_path": str(preprocessed_path.resolve()),
        "cloud_mask_path": str(cloud_mask_path.resolve()),
        "report_path": str(report_path.resolve()),
        "report": report,
    }