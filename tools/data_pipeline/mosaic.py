"""Align and mosaic/prepare cloud-free composites from preprocessed scenes."""

import math
import warnings
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform_bounds

from .errors import DataPipelineError
from .manifest import file_record, write_json


def _scene_path(scene):
    if isinstance(scene, (str, Path)):
        value = scene
    elif isinstance(scene, dict):
        value = (
            scene.get("preprocessed_path")
            or scene.get("path")
            or scene.get("absolute_path")
        )
    else:
        value = None
    if not value:
        raise DataPipelineError("mosaic", "场景记录缺少 preprocessed_path")
    path = Path(str(value))
    if not path.exists() or not path.is_file():
        raise DataPipelineError("mosaic", "找不到预处理影像：%s" % path)
    return path


def _same_grid(src, grid):
    return (
        src.crs == grid["crs"]
        and src.transform == grid["transform"]
        and src.width == grid["width"]
        and src.height == grid["height"]
    )


def _target_grid(paths, target_crs=None, target_resolution=None):
    with rasterio.open(paths[0]) as first:
        if first.crs is None:
            raise DataPipelineError("mosaic", "输入影像缺少 CRS：%s" % paths[0])
        dst_crs = CRS.from_user_input(target_crs) if target_crs else first.crs
        if target_resolution is None:
            resolution = (abs(float(first.transform.a)), abs(float(first.transform.e)))
        elif isinstance(target_resolution, (list, tuple)):
            resolution = (float(target_resolution[0]), float(target_resolution[1]))
        else:
            resolution = (float(target_resolution), float(target_resolution))

    bounds = []
    for path in paths:
        with rasterio.open(path) as src:
            if src.crs is None:
                raise DataPipelineError("mosaic", "输入影像缺少 CRS：%s" % path)
            if src.crs == dst_crs:
                src_bounds = src.bounds
            else:
                src_bounds = transform_bounds(
                    src.crs, dst_crs, *src.bounds, densify_pts=21
                )
            bounds.append(src_bounds)

    min_x = min(item.left for item in bounds)
    min_y = min(item.bottom for item in bounds)
    max_x = max(item.right for item in bounds)
    max_y = max(item.top for item in bounds)
    if max_x <= min_x or max_y <= min_y:
        raise DataPipelineError("mosaic", "输入影像范围无效")
    transform = from_origin(min_x, max_y, resolution[0], resolution[1])
    width = max(1, int(math.ceil((max_x - min_x) / resolution[0] - 1e-9)))
    height = max(1, int(math.ceil((max_y - min_y) / resolution[1] - 1e-9)))
    return {
        "crs": dst_crs,
        "transform": transform,
        "width": width,
        "height": height,
    }


def _read_to_grid(path, band_index, grid, output_nodata, resampling):
    with rasterio.open(path) as src:
        if src.crs is None:
            raise DataPipelineError("mosaic", "输入影像缺少 CRS：%s" % path)
        if band_index >= src.count:
            raise DataPipelineError(
                "mosaic",
                "影像波段数不足：%s（需要索引 %d，共 %d 个波段）"
                % (path, band_index + 1, src.count),
            )
        values = np.ma.filled(
            src.read(band_index + 1, masked=True).astype(np.float32),
            output_nodata,
        )
        if _same_grid(src, grid):
            return values.copy()
        destination = np.full(
            (grid["height"], grid["width"]), output_nodata, dtype=np.float32
        )
        reproject(
            source=values,
            destination=destination,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=output_nodata,
            dst_transform=grid["transform"],
            dst_crs=grid["crs"],
            dst_nodata=output_nodata,
            resampling=resampling,
        )
        return destination


def _combine(layers, method, output_nodata):
    method = method.lower()
    stack = np.stack(layers, axis=0)
    if method == "first":
        combined = np.full(stack.shape[1:], output_nodata, dtype=np.float32)
        for layer in layers:
            take = (combined == output_nodata) & (layer != output_nodata)
            combined[take] = layer[take]
        return combined

    masked = np.ma.masked_equal(stack, output_nodata)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        if method == "median":
            result = np.ma.median(masked, axis=0)
        elif method == "mean":
            result = np.ma.mean(masked, axis=0)
        elif method == "max":
            result = np.ma.max(masked, axis=0)
        elif method == "min":
            result = np.ma.min(masked, axis=0)
        else:
            raise DataPipelineError(
                "mosaic",
                "不支持的拼接方式：%s" % method,
                {"supported": ["median", "mean", "first", "max", "min"]},
            )
    return np.ma.filled(result, output_nodata).astype(np.float32)


def _band_stats(array, output_nodata):
    valid = array[array != output_nodata]
    if valid.size == 0:
        return {"min": None, "max": None, "mean": None}
    return {
        "min": float(valid.min()),
        "max": float(valid.max()),
        "mean": round(float(valid.mean()), 6),
    }


def mosaic_scenes(
    scenes,
    output_path,
    method="median",
    target_resolution=None,
    target_crs=None,
    output_nodata=-9999.0,
    band_names=None,
    resampling=None,
):
    """Align scenes to a common grid and create a mosaic/composite GeoTIFF.

    ``method`` supports median, mean, first, max and min; pixels equal to
    ``output_nodata`` in any input are ignored (cloud-masked pixels remain
    transparent to the composite).
    """
    if not scenes:
        raise DataPipelineError("mosaic", "至少需要一景预处理影像")
    if method.lower() not in ("median", "mean", "first", "max", "min"):
        raise DataPipelineError(
            "mosaic",
            "不支持的拼接方式：%s" % method,
            {"supported": ["median", "mean", "first", "max", "min"]},
        )

    paths = [_scene_path(scene) for scene in scenes]
    output_nodata = float(output_nodata)
    resampling = resampling or Resampling.bilinear
    grid = _target_grid(
        paths, target_crs=target_crs, target_resolution=target_resolution
    )

    with rasterio.open(paths[0]) as first:
        first_count = int(first.count)
        default_descriptions = list(first.descriptions)
    for path in paths[1:]:
        with rasterio.open(path) as src:
            if int(src.count) != first_count:
                raise DataPipelineError(
                    "mosaic",
                    "输入影像波段数不一致：%s" % path,
                    {"expected": first_count, "actual": int(src.count)},
                )
    if band_names is None:
        if all(default_descriptions):
            band_names = [str(item) for item in default_descriptions]
        else:
            band_names = ["band_%d" % (index + 1) for index in range(first_count)]
    band_names = list(band_names)
    if len(band_names) != first_count:
        raise DataPipelineError(
            "mosaic",
            "band_names 数量与影像波段数不一致",
            {"expected": first_count, "actual": len(band_names)},
        )

    band_outputs = []
    for band_index in range(first_count):
        layers = [
            _read_to_grid(path, band_index, grid, output_nodata, resampling)
            for path in paths
        ]
        band_outputs.append(_combine(layers, method, output_nodata))

    output = np.stack(band_outputs, axis=0)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "height": grid["height"],
        "width": grid["width"],
        "count": len(band_names),
        "dtype": "float32",
        "crs": grid["crs"],
        "transform": grid["transform"],
        "nodata": output_nodata,
        "compress": "deflate",
    }
    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(output)
        for index, name in enumerate(band_names, start=1):
            dst.set_band_description(index, name)

    total_pixels = int(grid["width"] * grid["height"])
    valid_mask = np.all(output != output_nodata, axis=0)
    report = {
        "status": "success",
        "method": method.lower(),
        "input_scenes": [
            {
                "scene_id": scene.get("scene_id") if isinstance(scene, dict) else None,
                "datetime": scene.get("datetime") if isinstance(scene, dict) else None,
                "path": str(path),
            }
            for scene, path in zip(scenes, paths)
        ],
        "band_names": band_names,
        "grid": {
            "width": grid["width"],
            "height": grid["height"],
            "crs": str(grid["crs"]),
            "transform": list(grid["transform"])[:6],
            "resolution": [abs(float(grid["transform"].a)), abs(float(grid["transform"].e))],
        },
        "output_nodata": output_nodata,
        "total_pixels": total_pixels,
        "valid_pixels": int(valid_mask.sum()),
        "valid_ratio": round(float(valid_mask.sum()) / total_pixels, 6) if total_pixels else 0.0,
        "band_stats": {
            name: _band_stats(array, output_nodata)
            for name, array in zip(band_names, band_outputs)
        },
        "outputs": {
            "mosaic": file_record(output_path, base_dir=output_path.parent),
        },
        "warnings": (
            ["拼接结果不含有效像元"] if int(valid_mask.sum()) == 0 else []
        ),
    }
    report_path = output_path.parent / "mosaic_report.json"
    write_json(report_path, report)

    return {
        "status": "success",
        "output_path": str(output_path.resolve()),
        "report_path": str(report_path.resolve()),
        "report": report,
    }