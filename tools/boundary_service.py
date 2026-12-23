
import json
from pathlib import Path


# 项目根目录
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# 行政区 GeoJSON 文件
BOUNDARY_FILE = (
    PROJECT_ROOT
    / "data"
    / "boundaries"
    / "新疆维吾尔自治区_市.geojson"
)


def get_region_geometry(region: str) -> dict:
    """
    根据行政区名称获取对应的 GeoJSON geometry。

    参数：
        region: 行政区名称，例如“喀什地区”

    返回：
        对应行政区的 GeoJSON geometry。
    """

    if not region or not region.strip():
        raise ValueError("行政区名称不能为空。")

    if not BOUNDARY_FILE.exists():
        raise FileNotFoundError(
            f"行政区边界文件不存在：{BOUNDARY_FILE}"
        )

    with open(BOUNDARY_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    matches = [
        feature
        for feature in data.get("features", [])
        if feature.get("properties", {}).get("name") == region.strip()
        and feature.get("geometry", {}).get("type")
        in ("Polygon", "MultiPolygon")
    ]

    if len(matches) == 0:
        raise ValueError(f"未找到行政区：{region}")

    if len(matches) > 1:
        raise ValueError(f"行政区名称不唯一：{region}")

    return matches[0]["geometry"]
