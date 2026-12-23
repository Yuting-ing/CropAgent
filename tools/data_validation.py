
from pathlib import Path
import json

import numpy as np
import rasterio


# --------------------------------------------------
# 配置
# --------------------------------------------------

DEFAULT_ROOT = Path(r"D:\CropAgent\data\raw\hls_china")

DATES = ["20250619", "20250719", "20250820"]

BANDS = ["B02", "B03", "B04", "B8A", "B11", "B12", "Fmask"]

# 已经筛选出的共同清晰窗口
WINDOW = {
    "row": 3248,
    "col": 1344,
    "size": 224,
}

# Fmask质量位
CLOUD_BIT = 1 << 1
ADJACENT_BIT = 1 << 2
SHADOW_BIT = 1 << 3
SNOW_BIT = 1 << 4

# HLS光谱波段预期缩放系数
EXPECTED_SCALE = 0.0001


def check(condition, message, report):
    report["checks"].append({
        "item": message,
        "passed": bool(condition),
    })


def inspect_hls_data(root=DEFAULT_ROOT):
    report = {
        "status": "running",
        "data_root": str(root),
        "dates": DATES,
        "window": WINDOW,
        "checks": [],
        "scenes": {},
        "warnings": [],
    }

    reference = None
    all_scenes_valid = True

    # --------------------------------------------------
    # 1. 检查21个文件及空间网格
    # --------------------------------------------------

    for date in DATES:
        scene_dir = root / date
        scene_info = {
            "files": {},
            "grid": None,
            "window_quality": {},
        }

        report["scenes"][date] = scene_info

        if not scene_dir.is_dir():
            check(False, f"{date} 文件夹存在", report)
            all_scenes_valid = False
            continue

        check(True, f"{date} 文件夹存在", report)

        for band in BANDS:
            file_path = scene_dir / f"{band}.tif"

            if not file_path.is_file():
                check(False, f"{date}/{band}.tif 存在", report)
                all_scenes_valid = False
                continue

            check(True, f"{date}/{band}.tif 存在", report)

            try:
                with rasterio.open(file_path) as src:
                    info = {
                        "width": src.width,
                        "height": src.height,
                        "count": src.count,
                        "crs": str(src.crs) if src.crs else None,
                        "transform": list(src.transform)[:6],
                        "dtype": src.dtypes[0],
                        "nodata": src.nodata,
                        "scale": src.scales[0],
                        "offset": src.offsets[0],
                    }

                    scene_info["files"][band] = info

                    grid = (
                        src.width,
                        src.height,
                        str(src.crs),
                        tuple(src.transform),
                        src.count,
                    )

                    if reference is None:
                        reference = grid

                    same_grid = grid == reference

                    check(
                        same_grid,
                        f"{date}/{band} 空间网格一致",
                        report,
                    )

                    if not same_grid:
                        all_scenes_valid = False

                    if src.count != 1:
                        check(
                            False,
                            f"{date}/{band} 为单波段",
                            report,
                        )
                        all_scenes_valid = False

                    if band != "Fmask":
                        scale_ok = np.isclose(
                            src.scales[0],
                            EXPECTED_SCALE,
                        )
                        check(
                            scale_ok,
                            f"{date}/{band} Scale={EXPECTED_SCALE}",
                            report,
                        )

                        if not scale_ok:
                            report["warnings"].append(
                                f"{date}/{band} 缩放系数与预期不一致"
                            )

            except Exception as exc:
                check(False, f"{date}/{band} 可读取", report)
                report["warnings"].append(
                    f"{date}/{band} 读取失败：{exc}"
                )
                all_scenes_valid = False

        if len(scene_info["files"]) != len(BANDS):
            all_scenes_valid = False

        if scene_info["files"]:
            first = next(iter(scene_info["files"].values()))
            scene_info["grid"] = {
                "width": first["width"],
                "height": first["height"],
                "crs": first["crs"],
                "transform": first["transform"],
            }

    # --------------------------------------------------
    # 2. 检查选定224×224窗口
    # --------------------------------------------------

    row = WINDOW["row"]
    col = WINDOW["col"]
    size = WINDOW["size"]

    for date in DATES:
        scene_dir = root / date

        if not (scene_dir / "Fmask.tif").exists():
            continue

        try:
            with rasterio.open(scene_dir / "Fmask.tif") as src:
                fmask = src.read(
                    1,
                    window=((row, row + size), (col, col + size)),
                )

                valid = fmask != 255

                bad_bits = (
                    CLOUD_BIT
                    | ADJACENT_BIT
                    | SHADOW_BIT
                    | SNOW_BIT
                )

                clear = valid & ((fmask & bad_bits) == 0)

                total = fmask.size
                valid_count = int(valid.sum())
                clear_count = int(clear.sum())

                clear_ratio = (
                    clear_count / valid_count
                    if valid_count else 0
                )

                scene_info = report["scenes"][date]

                scene_info["window_quality"] = {
                    "total_pixels": total,
                    "valid_pixels": valid_count,
                    "clear_pixels": clear_count,
                    "clear_ratio": round(clear_ratio, 6),
                    "nodata_ratio": round(
                        1 - valid_count / total, 6
                    ),
                }

                check(
                    clear_count == total,
                    f"{date} 窗口全部像元通过Fmask质量筛选",
                    report,
                )

                for band in BANDS[:-1]:
                    with rasterio.open(
                        scene_dir / f"{band}.tif"
                    ) as band_src:
                        data = band_src.read(
                            1,
                            window=(
                                (row, row + size),
                                (col, col + size),
                            ),
                        )

                        no_data = band_src.nodata

                        no_data_count = (
                            int(np.sum(data == no_data))
                            if no_data is not None else 0
                        )

                        finite = bool(np.isfinite(data).all())

                        check(
                            no_data_count == 0,
                            f"{date}/{band} 窗口无NoData",
                            report,
                        )

                        check(
                            finite,
                            f"{date}/{band} 窗口无NaN或Inf",
                            report,
                        )

        except Exception as exc:
            report["warnings"].append(
                f"{date} 窗口检查失败：{exc}"
            )
            all_scenes_valid = False

    # --------------------------------------------------
    # 3. 检查模型输入前置条件
    # --------------------------------------------------

    report["model_input"] = {
        "expected_bands": 18,
        "expected_shape": [6, 3, 224, 224],
        "band_order": "待官方数据排列依据最终确认",
        "normalization": "待统一转换模块执行",
        "ready_for_inference": False,
    }

    report["warnings"].append(
        "本报告只验收HLS原始数据和选定窗口，"
        "尚未证明HLS与Prithvi训练数据的通道排列及归一化完全一致。"
    )
    # 只有全部检查项目通过，才允许判定为通过
    all_checks_passed = all(
        item["passed"] for item in report["checks"]
)
    report["status"] = (
        "passed"
        if all_scenes_valid
        else "failed"
    )

    return report


def main():
    report = inspect_hls_data()

    output_path = (
        DEFAULT_ROOT / "data_validation_report.json"
    )

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(
            report,
            f,
            ensure_ascii=False,
            indent=4,
        )

    passed = sum(
        item["passed"]
        for item in report["checks"]
    )

    failed = len(report["checks"]) - passed

    print("=" * 55)
    print("CropAgent HLS数据自动验收报告")
    print("=" * 55)
    print(f"总体状态：{report['status']}")
    print(f"检查项目：{len(report['checks'])}")
    print(f"通过项目：{passed}")
    print(f"未通过项目：{failed}")
    print(f"报告位置：{output_path}")

    if report["warnings"]:
        print("\n注意事项：")
        for warning in report["warnings"]:
            print("-", warning)

    print("\n模型输入：尚未完成最终兼容性验收")


if __name__ == "__main__":
    main()
