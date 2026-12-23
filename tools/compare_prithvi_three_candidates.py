
from pathlib import Path
import json
import time
import sys

import numpy as np
import rasterio
import torch

# 加入项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.crop_segmentation_tool import (
    PrithviCropSegmenter,
    CLASS_NAMES,
    MEANS,
    STDS,
)

ROOT = Path(
    r"D:\CropAgent\data\raw\hls_china\prithvi_candidates"
)

OUTPUT_DIR = ROOT / "prediction_comparison_3ways"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FILES = {
    "time_major": ROOT / "time_major_18band.tif",
    "band_major": ROOT / "band_major_18band.tif",
}


def build_third_candidate(image_path):
    """
    日期优先输入：
    先按 (3, 6, H, W) 重塑，
    再转换为模型要求的 (6, 3, H, W)。
    """
    with rasterio.open(image_path) as src:
        raw = src.read().astype(np.float32)
        profile = src.profile.copy()

    if raw.shape != (18, 224, 224):
        raise ValueError(f"输入形状错误：{raw.shape}")

    if not np.isfinite(raw).all():
        raise ValueError("输入包含 NaN 或 Inf")

    if np.any(raw == -9999):
        raise ValueError("输入包含 NoData")

    normalized = (
        raw - MEANS[:, None, None]
    ) / STDS[:, None, None]

    model_input = normalized.reshape(
        3, 6, 224, 224
    ).transpose(1, 0, 2, 3)

    model_input = np.ascontiguousarray(model_input)

    tensor = torch.from_numpy(
    model_input.copy()
).unsqueeze(0).float()

    return tensor, profile


def save_prediction(name, prediction, profile):
    output_path = OUTPUT_DIR / f"{name}_prediction.tif"

    output_profile = profile.copy()
    output_profile.update(
        driver="GTiff",
        count=1,
        dtype="uint8",
        nodata=255,
        compress="lzw",
    )

    with rasterio.open(output_path, "w", **output_profile) as dst:
        dst.write(prediction.astype(np.uint8), 1)

    unique, counts = np.unique(
        prediction, return_counts=True
    )

    statistics = {}

    for class_id, count in zip(unique, counts):
        class_id = int(class_id)
        count = int(count)

        statistics[str(class_id)] = {
            "class_name": CLASS_NAMES[class_id],
            "pixel_count": count,
            "percentage": round(
                count / prediction.size * 100, 4
            ),
            "area_km2": round(
                count * 30 * 30 / 1_000_000, 6
            ),
        }

    return output_path, statistics


def main():
    print("=" * 60)
    print("Prithvi 三候选输入排列对比")
    print("=" * 60)

    segmenter = PrithviCropSegmenter()
    segmenter.load_model()

    predictions = {}
    report = {
        "candidates": {},
        "pairwise_comparison": {},
        "warning": "预测差异不能证明哪种输入排列正确。",
    }

    for name in [
        "time_major",
        "band_major",
        "time_major_transposed",
    ]:
        print(f"\n正在推理：{name}")

        start = time.time()

        if name == "time_major_transposed":
            tensor, profile = build_third_candidate(
                FILES["time_major"]
            )
        else:
            tensor, profile = segmenter._read_image(
            FILES[name]
    )

        print("输入张量形状：", tuple(tensor.shape))

        prediction = segmenter._predict(tensor)

        elapsed = time.time() - start

        print(f"推理耗时：{elapsed:.2f} 秒")

        predictions[name] = prediction

        output_path, statistics = save_prediction(
            name, prediction, profile
        )

        report["candidates"][name] = {
            "inference_seconds": round(elapsed, 3),
            "prediction_file": str(output_path),
            "statistics": statistics,
        }

        for item in statistics.values():
            print(
                f"{item['class_name']:<24}"
                f"{item['pixel_count']:>8} 像元"
                f"{item['percentage']:>9.2f}%"
                f"{item['area_km2']:>10.4f} km²"
            )

    names = list(predictions.keys())

    print("\n" + "=" * 60)
    print("两两预测差异")
    print("=" * 60)

    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a = names[i]
            b = names[j]

            diff_count = int(
                np.count_nonzero(
                    predictions[a] != predictions[b]
                )
            )

            diff_ratio = (
                diff_count / predictions[a].size * 100
            )

            key = f"{a}_vs_{b}"

            report["pairwise_comparison"][key] = {
                "different_pixels": diff_count,
                "difference_percentage": round(
                    diff_ratio, 4
                ),
            }

            print(
                f"{key}: {diff_count} 像元，"
                f"{diff_ratio:.2f}%"
            )

    report_path = OUTPUT_DIR / "comparison_report.json"

    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print("\n三候选推理完成。")
    print("结果目录：", OUTPUT_DIR)
    print("统计报告：", report_path)


if __name__ == "__main__":
    main()
