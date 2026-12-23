
from pathlib import Path
import re
import json

import numpy as np
import rasterio


def stack_multitemporal_scenes(
    input_dir: str,
    output_path: str
) -> dict:
    """
    将同一空间网格的多景 GeoTIFF 按时间堆叠。

    输出数组维度：
    (时间, 波段, 高度, 宽度)
    """

    folder = Path(input_dir)
    output = Path(output_path)

    if not folder.exists() or not folder.is_dir():
        return {
            "status": "error",
            "message": f"输入文件夹不存在：{input_dir}"
        }

    # 只选择符合 sentinel2_YYYYMMDD.tif 命名规则的影像
    pattern = re.compile(r"sentinel2_(20\d{6})\.tiff?$", re.IGNORECASE)

    scenes = []

    for file in folder.iterdir():
        match = pattern.fullmatch(file.name)
        if match:
            scenes.append((match.group(1), file))

    if len(scenes) < 2:
        return {
            "status": "error",
            "message": "至少需要两景符合命名规则的影像。"
        }

    # 按日期排序
    scenes.sort(key=lambda item: item[0])

    arrays = []
    reference = None
    metadata = []

    try:
        for date, file in scenes:
            with rasterio.open(file) as src:

                current = {
                    "width": src.width,
                    "height": src.height,
                    "count": src.count,
                    "crs": str(src.crs) if src.crs else None,
                    "transform": list(src.transform)[:6],
                    "dtype": list(src.dtypes)
                }

                if reference is None:
                    reference = current
                else:
                    if (
                        current["width"] != reference["width"]
                        or current["height"] != reference["height"]
                        or current["count"] != reference["count"]
                        or current["crs"] != reference["crs"]
                        or current["transform"] != reference["transform"]
                    ):
                        return {
                            "status": "error",
                            "message": f"影像空间网格或波段数不一致：{file.name}"
                        }

                # 读取全部波段
                data = src.read()

                arrays.append(data)

                metadata.append({
                    "filename": file.name,
                    "date": date
                })

    except Exception as e:
        return {
            "status": "error",
            "message": f"读取影像失败：{str(e)}"
        }

    # 形成四维数组：(时间, 波段, 高度, 宽度)
    stacked = np.stack(arrays, axis=0)

    output.parent.mkdir(parents=True, exist_ok=True)

    # 保存 NumPy 数据
    np.save(output, stacked)

    # 保存配套元数据
    metadata_path = output.with_suffix(".json")

    result_metadata = {
        "scene_count": len(scenes),
        "dates": [item[0] for item in scenes],
        "array_shape": list(stacked.shape),
        "dimension_order": [
            "time",
            "band",
            "height",
            "width"
        ],
        "crs": reference["crs"],
        "transform": reference["transform"],
        "resolution": [
            reference["transform"][0],
            abs(reference["transform"][4])
        ],
        "scenes": metadata,
        "data_note": "请确认输入数据的质量、单位和预处理状态。"
    }

    with open(metadata_path, "w", encoding="utf-8") as f:
        json.dump(
            result_metadata,
            f,
            ensure_ascii=False,
            indent=4
        )

    return {
        "status": "success",
        "output_path": str(output.resolve()),
        "metadata_path": str(metadata_path.resolve()),
        "scene_count": len(scenes),
        "dates": [item[0] for item in scenes],
        "array_shape": list(stacked.shape),
        "crs": reference["crs"],
        "message": "多时相影像堆叠成功。"
    }
