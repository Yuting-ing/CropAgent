
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin


def create_demo_scene(output_path, date, seed):
    """
    创建一景模拟多波段遥感影像。
    所有影像使用相同的空间网格。
    """

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 固定随机种子，保证测试数据可复现
    rng = np.random.default_rng(seed)

    # 模拟 100 × 100 像元、4 波段影像
    height = 100
    width = 100
    band_count = 4

    # 创建模拟反射率数据
    data = rng.integers(
        low=100,
        high=10000,
        size=(band_count, height, width),
        dtype=np.uint16
    )

    # 模拟三个日期下的不同观测
    if date == "20260415":
        data = np.clip(data.astype(np.int32) + 200, 0, 65535).astype(np.uint16)
    elif date == "20260615":
        data = np.clip(data.astype(np.int32) + 500, 0, 65535).astype(np.uint16)
    elif date == "20260815":
        data = np.clip(data.astype(np.int32) + 800, 0, 65535).astype(np.uint16)

    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": band_count,
        "dtype": "uint16",
        "crs": "EPSG:32645",
        "transform": from_origin(
            500000,
            4500000,
            10,
            10
        ),
        "nodata": 0,
        "compress": "deflate"
    }

    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(data)

    print(f"创建成功：{output_path}")


def main():
    output_dir = Path("data/raw")

    scenes = [
        ("20260415", 42),
        ("20260615", 43),
        ("20260815", 44)
    ]

    for date, seed in scenes:
        output_path = output_dir / f"sentinel2_{date}.tif"

        create_demo_scene(
            output_path,
            date,
            seed
        )

    print("\n模拟多时相影像生成完成！")


if __name__ == "__main__":
    main()
