
from pathlib import Path

import numpy as np
import rasterio

# 两种候选输入
ROOT = Path(r"D:\CropAgent\data\raw\hls_china\prithvi_candidates")

FILES = {
    "time_major": ROOT / "time_major_18band.tif",
    "band_major": ROOT / "band_major_18band.tif",
}

# 与 crop_segmentation_tool.py 保持一致
MEANS = np.array([
    494.905781, 815.239594, 924.335066,
    2968.881459, 2634.621962, 1739.579917
] * 3, dtype=np.float32)

STDS = np.array([
    284.925432, 357.848760, 575.566823,
    896.601013, 951.900334, 921.407808
] * 3, dtype=np.float32)


def check_input(name, path):
    print("\n" + "=" * 55)
    print(f"检查候选排列：{name}")
    print("=" * 55)

    with rasterio.open(path) as src:
        raw = src.read().astype(np.float32)

        print("原始数据形状：", raw.shape)
        print("原始数据类型：", raw.dtype)
        print("原始最小值：", float(raw.min()))
        print("原始最大值：", float(raw.max()))
        print("原始均值：", float(raw.mean()))
        print("NoData数量：", int(np.sum(raw == -9999)))

        if raw.shape != (18, 224, 224):
            raise ValueError("输入尺寸不符合要求")

        if not np.isfinite(raw).all():
            raise ValueError("原始数据包含NaN或Inf")

        if np.any(raw == -9999):
            raise ValueError("原始数据包含NoData")

    # 与当前工具保持一致的归一化
    normalized = (
        raw - MEANS[:, None, None]
    ) / STDS[:, None, None]

    # 与当前工具保持一致的reshape
    model_input = normalized.reshape(6, 3, 224, 224)

    # 增加batch维度
    model_input = model_input[None, ...]

    print("\n模型输入形状：", model_input.shape)
    print("模型输入类型：", model_input.dtype)
    print("归一化最小值：", float(model_input.min()))
    print("归一化最大值：", float(model_input.max()))
    print("归一化均值：", float(model_input.mean()))
    print("归一化标准差：", float(model_input.std()))
    print("是否存在NaN：", bool(np.isnan(model_input).any()))
    print("是否存在Inf：", bool(np.isinf(model_input).any()))

    # 检查每个模型通道的统计信息
    print("\n6个模型通道统计：")
    for i in range(6):
        channel = model_input[0, i]
        print(
            f"通道{i + 1}: "
            f"mean={channel.mean():.4f}, "
            f"std={channel.std():.4f}, "
            f"min={channel.min():.4f}, "
            f"max={channel.max():.4f}"
        )

    print("\n检查完成")


if __name__ == "__main__":
    for name, path in FILES.items():
        if not path.exists():
            raise FileNotFoundError(path)

        check_input(name, path)

    print("\n两个候选输入均已完成预处理检查。")
