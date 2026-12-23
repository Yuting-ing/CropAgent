
from pathlib import Path

import numpy as np
import rasterio


def preprocess_raster(
    input_path: str,
    output_path: str
) -> dict:
    """
    对多波段遥感影像进行基础预处理。

    处理内容：
    1. 读取影像
    2. 识别无效像元
    3. 将无效像元统一设置为 -9999
    4. 保存处理后的 GeoTIFF

    参数：
        input_path: 输入影像路径
        output_path: 输出影像路径

    返回：
        处理结果信息
    """

    input_file = Path(input_path)
    output_file = Path(output_path)

    # 1. 检查输入文件
    if not input_file.exists():
        raise FileNotFoundError(
            f"找不到输入影像：{input_file}"
        )

    if not input_file.is_file():
        raise ValueError(
            f"输入路径不是文件：{input_file}"
        )

    # 2. 创建输出目录
    output_file.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # 防止覆盖原始影像
    if input_file.resolve() == output_file.resolve():
        raise ValueError("输出路径不能与输入路径相同")

    # 3. 打开原始影像
    try:
        with rasterio.open(input_file) as src:

            # 读取所有波段，并保留原始无效值掩膜
            data = src.read(masked=True).astype(np.float32)

            # 4. 识别无效像元
            invalid_mask = np.ma.getmaskarray(data).any(axis=0)

            # 同时识别 NaN 和无穷大
            invalid_mask |= ~np.isfinite(
                data.filled(np.nan)
            ).all(axis=0)

            # 5. 将数据转换为普通 NumPy 数组
            clean_data = data.filled(-9999).astype(np.float32)

            # 只要一个波段无效，就将该位置所有波段标记为无效
            clean_data[:, invalid_mask] = -9999

            # 6. 复制原始影像的空间信息
            profile = src.profile.copy()

            profile.update(
                dtype="float32",
                nodata=-9999,
                compress="deflate"
            )

            # 7. 保存预处理结果
            with rasterio.open(
                output_file,
                "w",
                **profile
            ) as dst:
                dst.write(clean_data)

            # 8. 统计处理结果
            total_pixels = src.width * src.height
            invalid_pixels = int(invalid_mask.sum())
            valid_pixels = total_pixels - invalid_pixels

            result = {
                "status": "success",
                "input_path": str(input_file.resolve()),
                "output_path": str(output_file.resolve()),
                "width": src.width,
                "height": src.height,
                "band_count": src.count,
                "total_pixels": total_pixels,
                "valid_pixels": valid_pixels,
                "invalid_pixels": invalid_pixels,
                "invalid_ratio": round(
                    invalid_pixels / total_pixels,
                    4
                ),
                "output_dtype": "float32",
                "output_nodata": -9999
            }

            return result

    except rasterio.errors.RasterioError as exc:
        raise ValueError(
            f"遥感影像预处理失败：{exc}"
        ) from exc
