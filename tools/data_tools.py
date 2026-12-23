
from pathlib import Path
import re

import rasterio


def inspect_multitemporal_scenes(input_dir: str) -> dict:
    """
    检查文件夹中的多时相遥感影像。

    支持 GeoTIFF 文件（.tif、.tiff）。
    检查影像数量、日期、尺寸、波段数、坐标系和空间一致性。
    """

    folder = Path(input_dir)

    if not folder.exists():
        return {
            "status": "error",
            "message": f"文件夹不存在：{input_dir}"
        }

    if not folder.is_dir():
        return {
            "status": "error",
            "message": f"输入路径不是文件夹：{input_dir}"
        }

    files = sorted(
        list(folder.glob("*.tif")) +
        list(folder.glob("*.tiff"))
    )

    if not files:
        return {
            "status": "error",
            "message": "文件夹中没有找到 GeoTIFF 影像。"
        }

    scenes = []
    errors = []

    for file in files:
        try:
            with rasterio.open(file) as src:
                # 从文件名中提取 YYYYMMDD 日期
                match = re.search(r"(20\d{6})", file.stem)
                date = match.group(1) if match else None

                scenes.append({
                    "filename": file.name,
                    "date": date,
                    "width": src.width,
                    "height": src.height,
                    "band_count": src.count,
                    "crs": str(src.crs) if src.crs else None,
                    "transform": list(src.transform)[:6],
                    "resolution": list(src.res),
                    "dtype": list(src.dtypes)
                })

        except Exception as e:
            errors.append({
                "filename": file.name,
                "error": str(e)
            })

    if not scenes:
        return {
            "status": "error",
            "message": "没有成功读取任何影像。",
            "errors": errors
        }

    # 以第一景影像作为空间参考
    reference = scenes[0]

    # 检查所有影像的空间网格是否一致
    same_grid = all(
        scene["width"] == reference["width"]
        and scene["height"] == reference["height"]
        and scene["crs"] == reference["crs"]
        and scene["transform"] == reference["transform"]
        for scene in scenes
    )

    # 检查所有影像的波段数量是否一致
    same_band_count = all(
        scene["band_count"] == reference["band_count"]
        for scene in scenes
    )

    dates = [scene["date"] for scene in scenes if scene["date"]]

    return {
        "status": "success",
        "input_dir": str(folder.resolve()),
        "scene_count": len(scenes),
        "is_multitemporal": len(scenes) >= 2,
        "same_grid": same_grid,
        "same_band_count": same_band_count,
        "ready_for_stacking": (
            len(scenes) >= 2
            and same_grid
            and same_band_count
            and not errors
        ),
        "dates": dates,
        "scenes": scenes,
        "errors": errors,
        "message": (
            "影像数量和空间信息检查完成。"
            "注意：通过检查不代表已经完成云掩膜、"
            "辐射一致性处理或时间序列质量控制。"
        )
    }
