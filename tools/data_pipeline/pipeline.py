"""End-to-end CropAgent data preparation pipeline (Block 1).

STAC search -> asset download -> cloud mask/preprocess -> mosaic/composite
-> county boundary clip -> data manifest.
"""

from datetime import datetime, timezone
from pathlib import Path

from tools.boundary_service import get_region_geometry
from tools.search_services.stac_service import search_satellite_images

from .clip import clip_raster_to_boundary
from .download import download_scene_assets
from .errors import DataPipelineError
from .manifest import file_record, sanitize_name, utc_now, write_json
from .mosaic import mosaic_scenes
from .preprocess import (
    DEFAULT_BANDS,
    DEFAULT_SCL_MASKED_CLASSES,
    preprocess_scene,
)


def _normalize_products(products, max_results=None, sort=True):
    normalized = []
    seen = set()
    for item in products or []:
        if not isinstance(item, dict):
            continue
        scene_id = item.get("id") or item.get("scene_id")
        if not scene_id:
            continue
        scene_id = str(scene_id)
        if scene_id in seen:
            continue
        seen.add(scene_id)
        product = dict(item)
        product["id"] = scene_id
        normalized.append(product)
    if sort:
        def sort_key(item):
            cloud = item.get("cloud_cover")
            try:
                cloud_value = float(cloud) if cloud is not None else 100.0
            except (TypeError, ValueError):
                cloud_value = 100.0
            return (str(item.get("datetime") or ""), cloud_value, item["id"])
        normalized.sort(key=sort_key)
    if max_results is not None:
        normalized = normalized[:max(0, int(max_results))]
    return normalized


def search_stac_scenes(
    region=None,
    bbox=None,
    start_date=None,
    end_date=None,
    cloud_cover=30,
    max_results=3,
    data_source="sentinel2",
):
    """Search Sentinel-2 L2A scenes from Copernicus Data Space STAC."""
    source = str(data_source or "sentinel2").lower()
    if source not in ("sentinel2", "sentinel2-l2a", "s2"):
        raise DataPipelineError(
            "search",
            "数据管线 v1 当前只支持 Sentinel-2 L2A STAC 检索",
            {"data_source": data_source, "supported": ["sentinel2-l2a"]},
        )
    aoi_geojson = None
    if region:
        try:
            aoi_geojson = get_region_geometry(str(region))
        except Exception as exc:
            raise DataPipelineError(
                "search",
                "无法读取行政区边界：%s" % region,
                {"region": region, "error": str(exc)},
            )
    if bbox is None and aoi_geojson is None:
        raise DataPipelineError("search", "至少需要 region 或 bbox")

    # If bbox is explicitly provided, use it for STAC search; region remains
    # available for the later county clipping stage.
    result = search_satellite_images(
        bbox=bbox if bbox is not None else None,
        aoi_geojson=aoi_geojson if bbox is None else None,
        start_date=start_date,
        end_date=end_date,
        cloud_cover=cloud_cover,
        max_results=max_results,
    )
    if result.get("status") != "success":
        raise DataPipelineError(
            "search",
            result.get("message", "STAC 检索失败"),
            {"search_result": result},
        )
    products = _normalize_products(result.get("products") or [], max_results=max_results, sort=True)
    if not products:
        raise DataPipelineError(
            "search",
            "未检索到符合条件的 Sentinel-2 L2A 影像",
            {"region": region, "bbox": bbox, "start_date": start_date, "end_date": end_date},
        )
    meta = {key: value for key, value in result.items() if key != "products"}
    return {
        "status": "success",
        "source": "copernicus-stac",
        "query": {
            "region": region,
            "bbox": bbox,
            "start_date": start_date,
            "end_date": end_date,
            "cloud_cover": cloud_cover,
            "max_results": max_results,
            "data_source": "sentinel2-l2a",
        },
        "count": len(products),
        "products": products,
        "meta": meta,
    }


def _default_output_dir(region=None):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    label = sanitize_name(region or "aoi", "aoi")
    return Path("outputs") / "data_pipeline" / ("%s_%s" % (stamp, label))


def _make_manifest(parameters, output_dir):
    return {
        "pipeline": "cropagent_data_pipeline",
        "version": "1.0.0",
        "status": "running",
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "output_dir": str(Path(output_dir).resolve()),
        "parameters": parameters,
        "stages": {},
        "outputs": {},
        "warnings": [],
        "limitations": [
            "当前 v1 数据管线仅实现 Sentinel-2 L2A；云掩膜基于 SCL 类别，不替代正式大气校正/BRDF 校正。",
            "拼接输出是所选场景在云掩膜后的 median/mean/first/max/min 合成，不是正式农业统计产品。",
            "县域裁剪需要有效的行政区 GeoJSON；当前内置新疆地市边界，其他区域请通过 boundary_source/--boundary-geojson 提供。",
            "数据管线的输出仍需真实地面样本和本地精度评估，不能直接作为正式作物分类精度或面积统计依据。",
        ],
    }


def _stage_products_summary(products):
    summary = []
    for item in products:
        summary.append({
            "id": item.get("id"),
            "datetime": item.get("datetime"),
            "cloud_cover": item.get("cloud_cover"),
            "available_assets": sorted((item.get("assets") or {}).keys()),
        })
    return summary


def run_data_pipeline(
    region=None,
    bbox=None,
    start_date=None,
    end_date=None,
    cloud_cover=30,
    max_scenes=3,
    output_dir=None,
    data_source="sentinel2",
    bands=None,
    scl_band="SCL",
    cloud_classes=None,
    mosaic_method="median",
    mosaic_resolution=None,
    boundary_source=None,
    boundary_crs=None,
    asset_map=None,
    scenes=None,
    search_fn=None,
    timeout=60.0,
    max_retries=2,
    apply_scale=False,
    all_touched=False,
    output_nodata=-9999.0,
    session=None,
    raise_on_error=False,
):
    """Run the complete data-preparation pipeline and write a data manifest.

    ``scenes`` can be supplied for offline/reproducible runs (for example a
    local STAC-like scene list whose assets point to local files or file://
    URIs). Otherwise ``search_fn`` (default ``search_stac_scenes``) is called.
    """
    bands = list(bands or DEFAULT_BANDS)
    cloud_classes = list(cloud_classes or DEFAULT_SCL_MASKED_CLASSES)
    if not bands:
        raise DataPipelineError("init", "bands 不能为空")
    if scl_band is not None and scl_band in bands:
        raise DataPipelineError(
            "init",
            "scl_band 不能出现在光谱输出波段中",
            {"bands": bands, "scl_band": scl_band},
        )

    output_root = Path(output_dir) if output_dir else _default_output_dir(region)
    output_root.mkdir(parents=True, exist_ok=True)
    manifest_path = output_root / "data_manifest.json"
    parameters = {
        "region": region,
        "bbox": list(bbox) if bbox is not None else None,
        "start_date": start_date,
        "end_date": end_date,
        "cloud_cover": cloud_cover,
        "max_scenes": max_scenes,
        "data_source": data_source,
        "bands": bands,
        "scl_band": scl_band,
        "cloud_classes": cloud_classes,
        "mosaic_method": mosaic_method,
        "mosaic_resolution": mosaic_resolution,
        "boundary_source": str(boundary_source) if isinstance(boundary_source, (str, Path)) else ("<dict>" if isinstance(boundary_source, dict) else None),
        "boundary_crs": boundary_crs,
        "apply_scale": bool(apply_scale),
        "all_touched": bool(all_touched),
        "output_nodata": float(output_nodata),
        "asset_map": asset_map,
        "provided_scenes": scenes is not None,
        "search_injected": search_fn is not None,
    }
    manifest = _make_manifest(parameters, output_root)

    def persist():
        manifest["updated_at"] = utc_now()
        write_json(manifest_path, manifest)

    def mark_stage(name, status, data=None, error=None):
        if data is None:
            data = {}
        payload = {"status": status, "updated_at": utc_now()}
        payload.update(data)
        if error is not None:
            payload["error"] = error
        manifest["stages"][name] = payload
        persist()

    persist()
    current_stage = "search"
    search_result = None
    download_result = None
    preprocess_results = []
    mosaic_result = None
    clip_result = None

    try:
        # ------------------------------------------------------------
        # 1. STAC search (or use provided scenes)
        # ------------------------------------------------------------
        mark_stage("search", "running")
        if scenes is not None:
            products = _normalize_products(scenes, max_results=None, sort=False)
            if not products:
                raise DataPipelineError("search", "传入的 scenes 为空")
            search_result = {
                "status": "success",
                "source": "provided_scenes",
                "query": {},
                "count": len(products),
                "products": products,
                "meta": {},
            }
        else:
            searcher = search_fn or search_stac_scenes
            search_result = searcher(
                region=region,
                bbox=bbox,
                start_date=start_date,
                end_date=end_date,
                cloud_cover=cloud_cover,
                max_results=max_scenes,
                data_source=data_source,
            )
        if not isinstance(search_result, dict) or search_result.get("status") != "success":
            raise DataPipelineError(
                "search",
                "STAC 检索未成功",
                {"search_result": search_result},
            )
        products = _normalize_products(search_result.get("products") or [], max_results=None, sort=False)
        if not products:
            raise DataPipelineError("search", "没有可用于后续处理的影像")

        search_results_path = output_root / "search_results.json"
        search_record = dict(search_result)
        search_record["products"] = products
        search_record["count"] = len(products)
        write_json(search_results_path, search_record)
        mark_stage("search", "success", {
            "source": search_record.get("source"),
            "scene_count": len(products),
            "products": _stage_products_summary(products),
            "file": file_record(search_results_path, base_dir=output_root),
        })

        # ------------------------------------------------------------
        # 2. Download selected assets
        # ------------------------------------------------------------
        current_stage = "download"
        mark_stage("download", "running")
        raw_dir = output_root / "raw"
        download_result = download_scene_assets(
            products,
            raw_dir,
            bands=bands,
            scl_band=scl_band,
            asset_map=asset_map,
            timeout=timeout,
            max_retries=max_retries,
            session=session,
        )
        download_report_path = raw_dir / "download_report.json"
        write_json(download_report_path, download_result)
        mark_stage("download", "success", {
            "scene_count": len(download_result.get("scenes", [])),
            "output_dir": download_result.get("output_dir"),
            "report": file_record(download_report_path, base_dir=output_root),
        })

        # ------------------------------------------------------------
        # 3. Cloud mask + preprocessing
        # ------------------------------------------------------------
        current_stage = "preprocess"
        mark_stage("preprocess", "running")
        preprocessed_dir = output_root / "preprocessed"
        for scene in download_result.get("scenes", []):
            preprocess_results.append(
                preprocess_scene(
                    scene,
                    preprocessed_dir,
                    bands=bands,
                    scl_band=scl_band,
                    cloud_classes=cloud_classes,
                    apply_scale=apply_scale,
                    output_nodata=output_nodata,
                )
            )
        if not preprocess_results:
            raise DataPipelineError("preprocess", "没有预处理结果")
        if all(item["report"]["clear_pixels"] == 0 for item in preprocess_results):
            raise DataPipelineError("preprocess", "所有场景经云掩膜后均无有效像元")

        preprocess_report_path = preprocessed_dir / "preprocess_report.json"
        write_json(preprocess_report_path, {
            "status": "success",
            "scenes": [item["report"] for item in preprocess_results],
        })
        mark_stage("preprocess", "success", {
            "scene_count": len(preprocess_results),
            "scenes": [
                {
                    "scene_id": item["scene_id"],
                    "preprocessed_path": item["preprocessed_path"],
                    "cloud_mask_path": item["cloud_mask_path"],
                    "report_path": item["report_path"],
                    "clear_pixels": item["report"]["clear_pixels"],
                    "masked_ratio": item["report"]["masked_ratio"],
                    "warnings": item["report"].get("warnings", []),
                }
                for item in preprocess_results
            ],
            "report": file_record(preprocess_report_path, base_dir=output_root),
        })
        manifest["warnings"].extend(
            "preprocess/%s: %s" % (item["scene_id"], warning)
            for item in preprocess_results
            for warning in item["report"].get("warnings", [])
        )

        # ------------------------------------------------------------
        # 4. Mosaic / temporal composite
        # ------------------------------------------------------------
        current_stage = "mosaic"
        mark_stage("mosaic", "running")
        mosaic_dir = output_root / "mosaic"
        mosaic_path = mosaic_dir / "mosaic.tif"
        mosaic_result = mosaic_scenes(
            preprocess_results,
            mosaic_path,
            method=mosaic_method,
            target_resolution=mosaic_resolution,
            output_nodata=output_nodata,
            band_names=bands,
        )
        mark_stage("mosaic", "success", {
            "output_path": mosaic_result["output_path"],
            "report_path": mosaic_result["report_path"],
            "method": mosaic_result["report"]["method"],
            "band_names": mosaic_result["report"]["band_names"],
            "valid_pixels": mosaic_result["report"]["valid_pixels"],
            "valid_ratio": mosaic_result["report"]["valid_ratio"],
            "warnings": mosaic_result["report"].get("warnings", []),
        })
        manifest["warnings"].extend(
            "mosaic: %s" % warning
            for warning in mosaic_result["report"].get("warnings", [])
        )

        # ------------------------------------------------------------
        # 5. County boundary clip
        # ------------------------------------------------------------
        current_stage = "clip"
        mark_stage("clip", "running")
        clip_source = boundary_source if boundary_source is not None else region
        if not clip_source:
            raise DataPipelineError(
                "clip",
                "县域裁剪需要 region 或 boundary_source / --boundary-geojson",
            )
        clip_dir = output_root / "clip"
        clip_path = clip_dir / "county_clip.tif"
        clip_result = clip_raster_to_boundary(
            mosaic_path,
            clip_path,
            clip_source,
            boundary_crs=boundary_crs,
            output_nodata=output_nodata,
            all_touched=all_touched,
        )
        mark_stage("clip", "success", {
            "output_path": clip_result["output_path"],
            "report_path": clip_result["report_path"],
            "boundary": clip_result["report"].get("boundary"),
            "valid_pixels": clip_result["report"].get("valid_pixels"),
            "valid_ratio": clip_result["report"].get("valid_ratio"),
            "warnings": clip_result["report"].get("warnings", []),
        })
        manifest["warnings"].extend(
            "clip: %s" % warning
            for warning in clip_result["report"].get("warnings", [])
        )

        # ------------------------------------------------------------
        # 6. Manifest and output inventory
        # ------------------------------------------------------------
        manifest["status"] = "success"
        manifest["outputs"] = {
            "search_results": file_record(search_results_path, base_dir=output_root),
            "download_report": file_record(download_report_path, base_dir=output_root),
            "preprocess_report": file_record(preprocess_report_path, base_dir=output_root),
            "preprocessed_scenes": [
                {
                    "scene_id": item["scene_id"],
                    "preprocessed": file_record(item["preprocessed_path"], base_dir=output_root),
                    "cloud_mask": file_record(item["cloud_mask_path"], base_dir=output_root),
                    "report": file_record(item["report_path"], base_dir=output_root),
                }
                for item in preprocess_results
            ],
            "mosaic": file_record(mosaic_path, base_dir=output_root),
            "mosaic_report": file_record(mosaic_result["report_path"], base_dir=output_root),
            "county_clip": file_record(clip_path, base_dir=output_root),
            "clip_report": file_record(clip_result["report_path"], base_dir=output_root),
            "data_manifest": str(manifest_path.resolve()),
        }
        manifest["finished_at"] = utc_now()
        persist()

        return {
            "status": "success",
            "output_dir": str(output_root.resolve()),
            "manifest_path": str(manifest_path.resolve()),
            "search": manifest["stages"].get("search"),
            "download": manifest["stages"].get("download"),
            "preprocess": manifest["stages"].get("preprocess"),
            "mosaic": manifest["stages"].get("mosaic"),
            "clip": manifest["stages"].get("clip"),
            "outputs": manifest["outputs"],
            "warnings": manifest["warnings"],
        }

    except Exception as exc:
        if isinstance(exc, DataPipelineError):
            error_payload = exc.to_dict()
            failure_stage = exc.stage
        else:
            error_payload = {
                "stage": current_stage,
                "message": str(exc),
                "details": {"type": type(exc).__name__},
            }
            failure_stage = current_stage
        manifest["status"] = "error"
        manifest["error"] = error_payload
        manifest["stages"][failure_stage] = {
            "status": "error",
            "updated_at": utc_now(),
            "error": error_payload,
        }
        persist()
        result = {
            "status": "error",
            "stage": failure_stage,
            "message": error_payload.get("message"),
            "details": error_payload.get("details"),
            "output_dir": str(output_root.resolve()),
            "manifest_path": str(manifest_path.resolve()),
        }
        if raise_on_error:
            raise
        return result