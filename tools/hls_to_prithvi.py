
from pathlib import Path
import json

import numpy as np
import rasterio
from rasterio.windows import Window, transform as window_transform


# ==================================================
# 1. 配置
# ==================================================

ROOT = Path(r"D:\CropAgent\data\raw\hls_china")

OUTPUT_DIR = ROOT / "prithvi_candidates"

DATES = ["20250619", "20250719", "20250820"]

BANDS = ["B02", "B03", "B04", "B8A", "B11", "B12"]

ROW = 3248
COL = 1344
SIZE = 224

NODATA = -9999


# ==================================================
# 2. 读取单个日期的6个光谱波段
# ==================================================

def read_scene(date):
    scene_dir = ROOT / date
    arrays = []
    reference_profile = None

    for band in BANDS:
        path = scene_dir / f"{band}.tif"

        if not path.exists():
            raise FileNotFoundError(f"文件不存在：{path}")

        with rasterio.open(path) as src:
            window = Window(COL, ROW, SIZE, SIZE)

            data = src.read(1, window=window)

            if data.shape != (SIZE, SIZE):
                raise ValueError(
                    f"{date}/{band}窗口尺寸错误：{data.shape}"
                )

            if src.nodata is not None:
                if np.any(data == src.nodata):
                    raise ValueError(
                        f"{date}/{band}窗口包含NoData"
                    )

            if not np.isfinite(data).all():
                raise ValueError(
                    f"{date}/{band}存在NaN或Inf"
                )

            if reference_profile is None:
                reference_profile = src.profile.copy()
    
            else:
                if src.crs != reference_profile["crs"]:
                    raise ValueError(
                        f"{date}/{band} CRS不一致"
                    )

                if src.transform != reference_profile["transform"]:
                    raise ValueError(
                        f"{date}/{band}空间变换不一致"
                    )

            arrays.append(data.astype(np.int16))

    return arrays, reference_profile


# ==================================================
# 3. 构建两种候选排列
# ==================================================

def build_candidates():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    scenes = {}
    reference_profile = None

    for date in DATES:
        arrays, profile = read_scene(date)
        scenes[date] = arrays

        if reference_profile is None:
            reference_profile = profile

    # 方案A：日期优先
    # date1: B02 B03 B04 B8A B11 B12
    # date2: B02 B03 B04 B8A B11 B12
    # date3: B02 B03 B04 B8A B11 B12

    time_major = []

    for date in DATES:
        time_major.extend(scenes[date])

    # 方案B：波段优先
    # B02: date1 date2 date3
    # B03: date1 date2 date3
    # ...

    band_major = []

    for band_index in range(len(BANDS)):
        for date in DATES:
            band_major.append(scenes[date][band_index])

    candidates = {
        "time_major": time_major,
        "band_major": band_major,
    }

    manifest = {
        "source": str(ROOT),
        "dates": DATES,
        "bands": BANDS,
        "window": {
            "row": ROW,
            "col": COL,
            "height": SIZE,
            "width": SIZE,
        },
        "source_scale": 0.0001,
        "scale_applied": False,
        "candidate_order_status": "unverified",
        "candidates": {},
    }

    for candidate_name, arrays in candidates.items():
        output_path = (
            OUTPUT_DIR / f"{candidate_name}_18band.tif"
        )

        profile = reference_profile.copy()

# 根据原始影像空间变换和窗口偏移，计算正确的输出地理坐标
        with rasterio.open(ROOT / DATES[0] / "B02.tif") as src:
           output_transform = rasterio.windows.transform(
        Window(COL, ROW, SIZE, SIZE),
        src.transform
    )

        profile.update({
        "driver": "GTiff",
        "height": SIZE,
        "width": SIZE,
        "count": 18,
        "dtype": "int16",
        "nodata": NODATA,
        "compress": "deflate",
        "transform": output_transform,
})

        with rasterio.open(output_path, "w", **profile) as dst:
            for index, data in enumerate(arrays, start=1):
                dst.write(data, index)

                if candidate_name == "time_major":
                    date_index = (index - 1) // 6
                    band_index = (index - 1) % 6
                else:
                    band_index = (index - 1) // 3
                    date_index = (index - 1) % 3

                description = (
                    f"{DATES[date_index]}_{BANDS[band_index]}"
                )

                dst.set_band_description(index, description)

                dst.update_tags(
                    index,
                    date=DATES[date_index],
                    spectral_band=BANDS[band_index],
                    scale_applied="false",
                )

        # 写入候选文件的基本验收信息
        with rasterio.open(output_path) as src:
            check = {
                "path": str(output_path),
                "shape": [
                    src.count,
                    src.height,
                    src.width,
                ],
                "dtype": src.dtypes[0],
                "crs": str(src.crs),
                "descriptions": list(src.descriptions),
                "all_finite": True,
                "has_nodata": False,
            }

            for index in range(1, src.count + 1):
                data = src.read(index)

                if not np.isfinite(data).all():
                    check["all_finite"] = False

                if np.any(data == NODATA):
                    check["has_nodata"] = True

            if not check["all_finite"]:
                raise ValueError(
                    f"{candidate_name}出现非有限数值"
                )

            if check["has_nodata"]:
                raise ValueError(
                    f"{candidate_name}包含NoData"
                )

            if src.count != 18:
                raise ValueError(
                    f"{candidate_name}波段数不是18"
                )

        manifest["candidates"][candidate_name] = check

        print(f"\n生成成功：{candidate_name}")
        print(f"文件：{output_path}")
        print(f"尺寸：{check['shape']}")
        print(f"数据类型：{check['dtype']}")

    manifest_path = OUTPUT_DIR / "manifest.json"

    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(
            manifest,
            f,
            ensure_ascii=False,
            indent=4,
        )

    print("\n" + "=" * 55)
    print("HLS候选输入生成完成")
    print("=" * 55)
    print(f"输出目录：{OUTPUT_DIR}")
    print(f"处理记录：{manifest_path}")
    print("排列状态：unverified")
    print("尚未执行Prithvi模型推理")


if __name__ == "__main__":
    build_candidates()
