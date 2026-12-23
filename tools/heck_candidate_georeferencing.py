
from pathlib import Path
import rasterio
from rasterio.windows import Window, transform as window_transform

ROOT = Path(r"D:\CropAgent\data\raw\hls_china")
OUTPUT = ROOT / "prithvi_candidates"

DATE = "20250619"
ROW, COL, SIZE = 3248, 1344, 224

source_path = ROOT / DATE / "B02.tif"

with rasterio.open(source_path) as src:
    window = Window(COL, ROW, SIZE, SIZE)

    expected_transform = window_transform(
        window, src.transform
    )
    expected_crs = src.crs
    expected_bounds = rasterio.windows.bounds(
        window, src.transform
    )

print("=" * 55)
print("HLS候选影像地理坐标验收")
print("=" * 55)

all_passed = True

for name in ["time_major", "band_major"]:
    path = OUTPUT / f"{name}_18band.tif"

    with rasterio.open(path) as dst:
        transform_ok = (
            dst.transform == expected_transform
        )
        crs_ok = dst.crs == expected_crs
        shape_ok = (
            dst.count == 18
            and dst.width == SIZE
            and dst.height == SIZE
        )

        print(f"\n{name}:")
        print("CRS:", dst.crs)
        print("尺寸:", dst.count, dst.height, dst.width)
        print("分辨率:", dst.res)
        print("左上角:", (dst.bounds.left, dst.bounds.top))
        print("实际范围:", tuple(dst.bounds))
        print("预期范围:", tuple(expected_bounds))
        print("Transform正确:", transform_ok)
        print("CRS正确:", crs_ok)
        print("尺寸正确:", shape_ok)

        passed = transform_ok and crs_ok and shape_ok
        print("结果:", "通过" if passed else "失败")

        all_passed = all_passed and passed

print("\n" + "=" * 55)
print("总体结果:", "通过" if all_passed else "失败")
print("=" * 55)
