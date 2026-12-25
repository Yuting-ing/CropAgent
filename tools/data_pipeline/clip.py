"""County/administrative boundary clipping for a mosaic GeoTIFF."""

import json
import re
from pathlib import Path

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.mask import mask as raster_mask
from rasterio.warp import transform_geom
from shapely.geometry import mapping, shape
from shapely.ops import unary_union

from tools.boundary_service import get_region_geometry

from .errors import DataPipelineError
from .manifest import file_record, write_json


REGION_BOUNDARY_CRS = "EPSG:4490"


def _extract_crs(obj):
    crs_info = obj.get("crs") if isinstance(obj, dict) else None
    if isinstance(crs_info, dict):
        name = (crs_info.get("properties") or {}).get("name")
        if isinstance(name, str):
            match = re.search(r"EPSG(?::|::)(\d+)", name, re.IGNORECASE)
            if match:
                return "EPSG:%s" % match.group(1)
            if "CRS84" in name.upper():
                return "EPSG:4326"
            return name
    return None


def _geometry_from_geojson(obj):
    if not isinstance(obj, dict):
        raise DataPipelineError("clip", "边界必须是 GeoJSON 对象")
    geom_type = obj.get("type")
    if geom_type == "Feature":
        geometry = obj.get("geometry")
        if not isinstance(geometry, dict):
            raise DataPipelineError("clip", "GeoJSON Feature 缺少 geometry")
        return geometry
    if geom_type == "FeatureCollection":
        geometries = []
        for feature in obj.get("features") or []:
            geometry = feature.get("geometry") if isinstance(feature, dict) else None
            if isinstance(geometry, dict):
                geometries.append(shape(geometry))
        if not geometries:
            raise DataPipelineError("clip", "GeoJSON FeatureCollection 中没有可用几何")
        if len(geometries) == 1:
            return mapping(geometries[0])
        return mapping(unary_union(geometries))
    if geom_type in ("Polygon", "MultiPolygon"):
        return obj
    raise DataPipelineError(
        "clip", "不支持的边界几何类型：%s" % geom_type
    )


def load_boundary(boundary_source, boundary_crs=None):
    """Resolve a region name, GeoJSON dict or GeoJSON file to geometry+CRS."""
    if isinstance(boundary_source, dict):
        geometry = _geometry_from_geojson(boundary_source)
        crs = boundary_crs or _extract_crs(boundary_source) or "EPSG:4326"
        info = {"type": "geojson_object"}
        return geometry, crs, info

    if isinstance(boundary_source, (str, Path)):
        source_text = str(boundary_source)
        path = Path(source_text)
        if path.exists() and path.is_file():
            try:
                with path.open("r", encoding="utf-8") as handle:
                    obj = json.load(handle)
            except Exception as exc:
                raise DataPipelineError(
                    "clip", "无法读取边界 GeoJSON：%s" % path, {"error": str(exc)}
                )
            geometry = _geometry_from_geojson(obj)
            crs = boundary_crs or _extract_crs(obj) or "EPSG:4326"
            info = {"type": "geojson_file", "path": str(path.resolve())}
            return geometry, crs, info

        # Otherwise interpret the string as an administrative region name.
        try:
            geometry = get_region_geometry(source_text)
        except Exception as exc:
            raise DataPipelineError(
                "clip",
                "无法解析边界或行政区：%s" % source_text,
                {"error": str(exc)},
            )
        crs = boundary_crs or REGION_BOUNDARY_CRS
        info = {"type": "region", "name": source_text}
        return geometry, crs, info

    raise DataPipelineError("clip", "boundary_source 必须是行政区名称、GeoJSON 路径或 GeoJSON 对象")


def clip_raster_to_boundary(
    input_path,
    output_path,
    boundary_source,
    boundary_crs=None,
    output_nodata=None,
    crop=True,
    all_touched=False,
):
    """Clip a GeoTIFF to a county/administrative boundary and crop to it."""
    input_path = Path(input_path)
    output_path = Path(output_path)
    if not input_path.exists():
        raise DataPipelineError("clip", "输入影像不存在：%s" % input_path)

    geometry, boundary_crs, boundary_info = load_boundary(
        boundary_source, boundary_crs=boundary_crs
    )

    with rasterio.open(input_path) as src:
        if src.crs is None:
            raise DataPipelineError("clip", "输入影像缺少 CRS，无法执行县域裁剪")
        if boundary_crs:
            source_crs = CRS.from_user_input(boundary_crs)
            if source_crs != src.crs:
                geometry = transform_geom(
                    source_crs, src.crs, geometry
                )

        if output_nodata is None:
            if src.nodata is not None:
                output_nodata = src.nodata
            elif str(src.dtypes[0]).startswith("float"):
                output_nodata = -9999.0
            else:
                output_nodata = 0
        if str(src.dtypes[0]).startswith("float"):
            output_nodata = float(output_nodata)
        else:
            output_nodata = int(output_nodata)

        try:
            clipped, clipped_transform = raster_mask(
                src,
                [geometry],
                crop=bool(crop),
                all_touched=bool(all_touched),
                filled=True,
                nodata=output_nodata,
                indexes=None,
            )
        except Exception as exc:
            raise DataPipelineError(
                "clip",
                "县域裁剪失败：%s" % exc,
                {"boundary": boundary_info, "raster_crs": str(src.crs)},
            )

        profile = src.meta.copy()
        profile.update({
            "driver": "GTiff",
            "height": int(clipped.shape[1]),
            "width": int(clipped.shape[2]),
            "transform": clipped_transform,
            "nodata": output_nodata,
            "compress": "deflate",
            "dtype": str(clipped.dtype),
        })
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with rasterio.open(output_path, "w", **profile) as dst:
            dst.write(clipped)

        total_pixels = int(clipped.shape[1] * clipped.shape[2])
        if clipped.ndim == 3:
            valid_mask = np.all(clipped != output_nodata, axis=0)
        else:
            valid_mask = clipped != output_nodata
        valid_pixels = int(valid_mask.sum())
        report = {
            "status": "success",
            "boundary": boundary_info,
            "boundary_crs": str(boundary_crs) if boundary_crs else None,
            "raster_crs": str(src.crs),
            "all_touched": bool(all_touched),
            "crop": bool(crop),
            "output_nodata": output_nodata,
            "grid": {
                "width": int(clipped.shape[2]),
                "height": int(clipped.shape[1]),
                "crs": str(src.crs),
                "transform": list(clipped_transform)[:6],
                "resolution": [abs(float(clipped_transform.a)), abs(float(clipped_transform.e))],
            },
            "total_pixels": total_pixels,
            "valid_pixels": valid_pixels,
            "valid_ratio": round(valid_pixels / total_pixels, 6) if total_pixels else 0.0,
            "outputs": {
                "clipped": file_record(output_path, base_dir=output_path.parent),
            },
            "warnings": (
                ["裁剪结果不含有效像元"] if valid_pixels == 0 else []
            ),
        }
        report_path = output_path.parent / "clip_report.json"
        write_json(report_path, report)

    return {
        "status": "success",
        "output_path": str(output_path.resolve()),
        "report_path": str(report_path.resolve()),
        "report": report,
    }