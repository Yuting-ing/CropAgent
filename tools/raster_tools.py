
from pathlib import Path

import rasterio


def inspect_raster(file_path: str) -> dict:
    """
    检查遥感栅格影像的基本信息。

    参数：
        file_path: GeoTIFF 影像文件路径

    返回：
        包含影像尺寸、波段数、坐标系、空间范围等信息的字典
    """

    # 1. 检查文件是否存在
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"找不到影像文件：{path}")

    if not path.is_file():
        raise ValueError(f"指定路径不是文件：{path}")

    # 2. 使用 Rasterio 打开遥感影像
    try:
        with rasterio.open(path) as src:

            # 3. 提取影像元数据
            result = {
                "path": str(path.resolve()),

                # 影像基本信息
                "driver": src.driver,
                "width": src.width,
                "height": src.height,
                "band_count": src.count,

                # 地理空间信息
                "crs": str(src.crs) if src.crs else None,
                "transform": tuple(src.transform),

                # 地理范围
                "bounds": {
                    "left": src.bounds.left,
                    "bottom": src.bounds.bottom,
                    "right": src.bounds.right,
                    "top": src.bounds.top,
                },

                # 像元分辨率
                "resolution": tuple(src.res),

                # 无效像元标记
                "nodata": src.nodata,

                # 每个波段的数据类型
                "dtypes": list(src.dtypes),
            }

            return result

    except rasterio.errors.RasterioError as exc:
        raise ValueError(f"无法读取栅格影像：{exc}") from exc
