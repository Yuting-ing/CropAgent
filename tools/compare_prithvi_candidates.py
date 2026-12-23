
from pathlib import Path
import json
import time
import sys

import numpy as np
import rasterio

# 将项目根目录加入Python模块搜索路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from tools.crop_segmentation_tool import (
    PrithviCropSegmenter,
    CLASS_NAMES,
)
ROOT = Path(
    r"D:\CropAgent\data\raw\hls_china\prithvi_candidates"
)

OUTPUT_DIR = ROOT / "prediction_comparison"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

FILES = {
    "time_major": ROOT / "time_major_18band.tif",
    "band_major": ROOT / "band_major_18band.tif",
}


def main():
    # 创建一个模型实例，两种输入共用同一个模型
    segmenter = PrithviCropSegmenter()

    print("=" * 60)
    print("加载 Prithvi 模型")
    print("=" * 60)

    segmenter.load_model()

    print("模型加载成功，开始双候选推理")

    results = {}
    predictions = {}

    for name, image_path in FILES.items():

        if not image_path.exists():
            raise FileNotFoundError(image_path)

        print("\n" + "=" * 60)
        print(f"正在推理：{name}")
        print("=" * 60)

        start_time = time.time()

        # 复用原有预处理
        model_input, profile = segmenter._read_image(
            image_path
        )

        print("输入张量形状：", tuple(model_input.shape))

        # 复用原有模型推理
        prediction = segmenter._predict(model_input)

        elapsed = time.time() - start_time

        if prediction.shape != (224, 224):
            raise ValueError(
                f"预测尺寸异常：{prediction.shape}"
            )

        if not np.isfinite(prediction).all():
            raise ValueError("预测结果包含异常值")

        output_path = (
            OUTPUT_DIR / f"{name}_prediction.tif"
        )

        output_profile = profile.copy()
        output_profile.update(
            driver="GTiff",
            count=1,
            dtype="uint8",
            nodata=255,
            compress="lzw",
        )

        with rasterio.open(
            output_path,
            "w",
            **output_profile,
        ) as dst:
            dst.write(prediction, 1)

        predictions[name] = prediction

        unique, counts = np.unique(
            prediction,
            return_counts=True,
        )

        statistics = {}

        print(f"推理耗时：{elapsed:.2f} 秒")
        print("分类结果：")

        for class_id, count in zip(unique, counts):

            class_id = int(class_id)
            count = int(count)

            percentage = count / prediction.size * 100

            area_km2 = count * 30 * 30 / 1_000_000

            statistics[class_id] = {
                "class_name": CLASS_NAMES[class_id],
                "pixel_count": count,
                "percentage": round(percentage, 4),
                "area_km2": round(area_km2, 6),
            }

            print(
                f"{class_id:2d} "
                f"{CLASS_NAMES[class_id]:22s} "
                f"{count:6d} 像元 "
                f"{percentage:7.2f}% "
                f"{area_km2:.4f} km²"
            )

        results[name] = {
            "input_path": str(image_path),
            "output_path": str(output_path),
            "prediction_shape": list(prediction.shape),
            "elapsed_seconds": round(elapsed, 3),
            "statistics": statistics,
        }

    # 比较两种输入排列的预测结果
    pred_time = predictions["time_major"]
    pred_band = predictions["band_major"]

    different = pred_time != pred_band

    different_pixels = int(different.sum())
    total_pixels = int(different.size)

    difference_percentage = (
        different_pixels / total_pixels * 100
    )

    results["comparison"] = {
        "different_pixels": different_pixels,
        "total_pixels": total_pixels,
        "difference_percentage": round(
            difference_percentage, 4
        ),
    }

    report_path = OUTPUT_DIR / "comparison_report.json"

    with open(
        report_path,
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            results,
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("\n" + "=" * 60)
    print("双候选推理完成")
    print("=" * 60)

    print("不同预测像元：", different_pixels)
    print(
        f"预测差异比例：{difference_percentage:.2f}%"
    )

    print("预测结果目录：", OUTPUT_DIR)
    print("自动统计报告：", report_path)

    print("\n注意：预测差异不能证明哪种波段排列正确。")


if __name__ == "__main__":
    main()
