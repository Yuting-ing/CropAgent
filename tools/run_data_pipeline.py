#!/usr/bin/env python3
"""CLI for the CropAgent Block-1 data preparation pipeline.

Example:
  python -X utf8 tools/run_data_pipeline.py \
    --region 喀什地区 --start-date 2026-04-01 --end-date 2026-09-30 \
    --max-scenes 3 --mosaic-method median \
    --output-dir outputs/data_pipeline/kashgar_demo
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.data_pipeline import run_data_pipeline  # noqa: E402
from tools.data_pipeline.preprocess import DEFAULT_BANDS, DEFAULT_SCL_MASKED_CLASSES  # noqa: E402


def _load_scenes(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("products", "scenes", "items", "features"):
            if isinstance(data.get(key), list):
                return data[key]
    raise SystemExit("scenes JSON 必须是场景数组，或包含 products/scenes/items/features 数组")


def _load_json_argument(value, label):
    if not value:
        return None
    path = Path(value)
    if path.exists() and path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    try:
        return json.loads(value)
    except Exception as exc:
        raise SystemExit("%s 必须是 JSON 文件路径或 JSON 字符串：%s" % (label, exc))


def build_parser():
    parser = argparse.ArgumentParser(
        description="CropAgent data preparation pipeline: STAC search -> download -> cloud mask/preprocess -> mosaic -> county clip -> data manifest"
    )
    parser.add_argument("--region", default=None, help="行政区名称，例如：喀什地区（使用内置新疆地市 GeoJSON）")
    parser.add_argument("--bbox", nargs=4, type=float, metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"), default=None)
    parser.add_argument("--start-date", default=None, help="检索开始日期 YYYY-MM-DD")
    parser.add_argument("--end-date", default=None, help="检索结束日期 YYYY-MM-DD")
    parser.add_argument("--cloud-cover", type=float, default=30.0, help="最大云量百分比（默认 30）")
    parser.add_argument("--max-scenes", type=int, default=3, help="最多使用的场景数量（默认 3）")
    parser.add_argument("--data-source", default="sentinel2-l2a", help="数据源（v1 支持 sentinel2-l2a）")
    parser.add_argument("--output-dir", default=None, help="输出目录（默认 outputs/data_pipeline/<时间>_<区域>）")
    parser.add_argument("--scenes-json", default=None, help="已准备好的 STAC-like 场景 JSON（离线/可复现运行）")
    parser.add_argument("--bands", nargs="+", default=list(DEFAULT_BANDS), help="输出光谱波段，默认 B02 B03 B04 B08")
    parser.add_argument("--scl-band", default="SCL", help="云掩膜波段名，默认 SCL；传 none 可跳过云掩膜")
    parser.add_argument("--cloud-classes", nargs="+", type=int, default=list(DEFAULT_SCL_MASKED_CLASSES), help="需要掩膜的 SCL 类别")
    parser.add_argument("--mosaic-method", choices=["median", "mean", "first", "max", "min"], default="median")
    parser.add_argument("--mosaic-resolution", type=float, default=None, help="拼接目标分辨率（米）；默认使用第一景分辨率")
    parser.add_argument("--boundary-geojson", default=None, help="县域 GeoJSON 文件；不提供时使用 --region 内置边界")
    parser.add_argument("--boundary-crs", default=None, help="边界 GeoJSON 坐标系；默认读取文件 crs 或 EPSG:4326")
    parser.add_argument("--asset-map-json", default=None, help="波段到 STAC asset key 的 JSON 映射文件/字符串")
    parser.add_argument("--timeout", type=float, default=60.0, help="单个下载请求超时秒数")
    parser.add_argument("--max-retries", type=int, default=2, help="下载失败后的重试次数")
    parser.add_argument("--apply-scale", action="store_true", help="对光谱波段应用源影像 scale/offset（默认保留原始值）")
    parser.add_argument("--all-touched", action="store_true", help="县域裁剪时包含与边界接触的所有像元")
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.scenes_json is None and args.region is None and args.bbox is None:
        parser.error("必须提供 --region、--bbox 或 --scenes-json 之一")
    if not args.region and not args.boundary_geojson:
        parser.error("县域裁剪需要 --region 或 --boundary-geojson；当前管线按完整六步流程执行")

    scenes = _load_scenes(args.scenes_json) if args.scenes_json else None
    asset_map = _load_json_argument(args.asset_map_json, "--asset-map-json")
    scl_band = None if str(args.scl_band).lower() in ("none", "null", "off", "false") else args.scl_band
    boundary_source = args.boundary_geojson or args.region

    result = run_data_pipeline(
        region=args.region,
        bbox=args.bbox,
        start_date=args.start_date,
        end_date=args.end_date,
        cloud_cover=args.cloud_cover,
        max_scenes=args.max_scenes,
        output_dir=args.output_dir,
        data_source=args.data_source,
        bands=args.bands,
        scl_band=scl_band,
        cloud_classes=args.cloud_classes,
        mosaic_method=args.mosaic_method,
        mosaic_resolution=args.mosaic_resolution,
        boundary_source=boundary_source,
        boundary_crs=args.boundary_crs,
        asset_map=asset_map,
        scenes=scenes,
        timeout=args.timeout,
        max_retries=args.max_retries,
        apply_scale=args.apply_scale,
        all_touched=args.all_touched,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())