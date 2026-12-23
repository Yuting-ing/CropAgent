
from pathlib import Path
import ast
import re
import json

import numpy as np
import rasterio


ROOT = Path(__file__).resolve().parents[1]
MODEL_TOOL = ROOT / "tools" / "crop_segmentation_tool.py"
PIPELINE = Path(r"D:\hls-foundation-os\geospatial_fm\geospatial_pipelines.py")
CONFIG = Path(
    r"D:\hls-foundation-os\configs\multi_temporal_crop_classification.py"
)
SAMPLE = ROOT / "data" / "raw" / "official_sample" / "chip_002_060_merged.tif"


def section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def inspect_imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    print(f"文件：{path}")
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            print(ast.unparse(node))


def inspect_source():
    section("1. 官方数据处理函数来源")
    inspect_imports(PIPELINE)

    source = PIPELINE.read_text(encoding="utf-8")
    for name in ["TorchNormalize", "Reshape", "TorchPermute",
                 "LoadGeospatialImageFromFile"]:
        match = re.search(
            rf"class {name}\b[\s\S]*?(?=\n@PIPELINES|\Z)",
            source
        )
        if match:
            print(f"\n--- {name} ---")
            print(match.group(0))


def inspect_config():
    section("2. 官方模型配置")
    source = CONFIG.read_text(encoding="utf-8")

    for pattern in [
        r"num_frames\s*=.*",
        r"bands\s*=.*",
        r"img_norm_cfg\s*=.*?(?=\n\w+\s*=|\Z)",
        r"test_pipeline\s*=.*?(?=\n\w+\s*=|\Z)",
    ]:
        match = re.search(pattern, source, re.S)
        if match:
            print(match.group(0))


def inspect_model_tool():
    section("3. 当前模型工具的预处理")
    source = MODEL_TOOL.read_text(encoding="utf-8")
    match = re.search(
        r"def _read_image\(.*?(?=\n    def |\nclass |\Z)",
        source,
        re.S
    )
    print(match.group(0) if match else "未找到 _read_image 函数")


def inspect_sample():
    section("4. 官方训练样本波段统计")

    if not SAMPLE.exists():
        print(f"未找到样本：{SAMPLE}")
        return

    with rasterio.open(SAMPLE) as src:
        print("文件：", SAMPLE.name)
        print("尺寸：", src.width, src.height)
        print("波段数：", src.count)
        print("CRS：", src.crs)
        print("数据类型：", src.dtypes)
        print("Scale：", src.scales)
        print("Offset：", src.offsets)

        for i in range(1, src.count + 1):
            band = src.read(i).astype(np.float32)
            valid = band[np.isfinite(band)]

            print(
                f"Band {i:02d}: "
                f"min={valid.min():.2f}, "
                f"max={valid.max():.2f}, "
                f"mean={valid.mean():.2f}, "
                f"std={valid.std():.2f}"
            )


def main():
    inspect_source()
    inspect_config()
    inspect_model_tool()
    inspect_sample()

    section("5. 审计结束")
    print("以上为自动读取的本地源码、配置和官方样本信息。")
    print("本脚本暂不修改数据，也不执行模型推理。")


if __name__ == "__main__":
    main()
