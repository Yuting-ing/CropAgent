
import httpx

from langchain_core.tools import tool

from tools.data_tools import inspect_multitemporal_scenes
from tools.raster_tools import inspect_raster as inspect_raster_file
from tools.preprocess_tools import preprocess_raster as preprocess_raster_file
from tools.stack_tools import stack_multitemporal_scenes
from tools.search_tool import remote_sensing_search_tool
from tools.qa_tool import remote_sensing_qa_tool
from tools.crop_dataset_tools import crop_dataset_search_tool
from tools.data_pipeline import run_data_pipeline, search_stac_scenes

# Prithvi 独立模型服务地址
PRITHVI_SERVICE_URL = "http://127.0.0.1:8001"


@tool("inspect_raster")
def inspect_raster_tool(path: str) -> dict:
    """
    检查遥感影像文件。

    输入：
        path：遥感影像文件路径，通常为 GeoTIFF。

    输出：
        影像尺寸、波段数、坐标系、分辨率、NoData 等信息。
    """
    return inspect_raster_file(path)


@tool("preprocess_raster")
def preprocess_raster_tool(
    input_path: str,
    output_path: str
) -> dict:
    """
    对遥感影像进行基础预处理。
    """
    return preprocess_raster_file(input_path, output_path)


@tool("inspect_multitemporal_scenes")
def inspect_multitemporal_scenes_tool(input_dir: str) -> dict:
    """
    检查文件夹中的多时相遥感影像。
    """
    return inspect_multitemporal_scenes(input_dir)


@tool("stack_multitemporal_scenes")
def stack_multitemporal_scenes_tool(
    input_dir: str,
    output_path: str
) -> dict:
    """
    将同一区域的多景遥感影像按日期排序并堆叠。
    """
    return stack_multitemporal_scenes(
        input_dir,
        output_path
    )


@tool("crop_segmentation_tool")
def crop_segmentation_tool(
    image_path: str,
    output_path: str
) -> dict:
    """
    调用 Prithvi 模型进行农作物及其他地物分类。

    输入要求：
        image_path：18 波段、224×224 的多时相 GeoTIFF 绝对路径。
        output_path：分类结果 GeoTIFF 的绝对保存路径。

    输出：
        分类结果路径、类别统计、像元数量、面积统计和推理耗时。

    注意：
        当前模型采用13类语义分类，不是田块实例分割。
        输入影像必须满足模型要求，且不能包含 NoData 像元。
    """

    request_data = {
        "image_path": image_path,
        "output_path": output_path,
    }

    try:
        response = httpx.post(
            f"{PRITHVI_SERVICE_URL}/predict",
            json=request_data,
            timeout=300.0,
        )

        response.raise_for_status()

        return response.json()

    except httpx.TimeoutException:
        return {
            "success": False,
            "error": "Prithvi 模型推理请求超时。",
        }

    except httpx.HTTPStatusError as e:
        return {
            "success": False,
            "error": f"Prithvi 服务返回错误：{e.response.text}",
            "status_code": e.response.status_code,
        }

    except httpx.RequestError as e:
        return {
            "success": False,
            "error": f"无法连接 Prithvi 模型服务：{str(e)}",
        }


@tool("search_stac_scenes")
def search_stac_scenes_tool(
    region: str = "",
    bbox: list = None,
    start_date: str = "",
    end_date: str = "",
    cloud_cover: float = 30,
    max_results: int = 3
) -> dict:
    """
    检索 Copernicus Data Space STAC 中的 Sentinel-2 L2A 影像。

    输入：
        region：新疆行政区名称，例如“喀什地区”；没有 bbox 时自动读取行政区边界。
        bbox：[min_lon, min_lat, max_lon, max_lat]；未提供时使用 region 边界。
        start_date/end_date：YYYY-MM-DD。
        cloud_cover：最大云量百分比。
        max_results：返回场景数量。

    注意：检索结果只说明场景可发现，不代表已经下载或完成预处理。
    """
    try:
        return search_stac_scenes(
            region=region or None,
            bbox=bbox,
            start_date=start_date or None,
            end_date=end_date or None,
            cloud_cover=cloud_cover,
            max_results=max_results,
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


@tool("run_remote_sensing_data_pipeline")
def run_remote_sensing_data_pipeline_tool(
    region: str = "",
    bbox: list = None,
    start_date: str = "",
    end_date: str = "",
    cloud_cover: float = 30,
    max_scenes: int = 3,
    output_dir: str = "",
    mosaic_method: str = "median",
    mosaic_resolution: float = None,
    boundary_geojson: str = "",
    bands: list = None,
    asset_map: dict = None
) -> dict:
    """
    执行完整的 Sentinel-2 L2A 数据准备管线：
    STAC 检索 → 下载 → SCL 云掩膜/预处理 → 多景拼接/合成 → 县域裁剪 → 数据清单。

    输入：
        region：行政区名称，例如“喀什地区”；也用作默认县域裁剪边界。
        bbox：检索范围 [min_lon, min_lat, max_lon, max_lat]；县域裁剪仍需 region 或 boundary_geojson。
        start_date/end_date：YYYY-MM-DD。
        cloud_cover：最大云量百分比。
        max_scenes：使用场景数量。
        output_dir：输出目录；不提供时写入 outputs/data_pipeline/<时间>_<区域>。
        mosaic_method：median/mean/first/max/min。
        mosaic_resolution：拼接目标分辨率（米），默认沿用第一景。
        boundary_geojson：可选县域 GeoJSON 路径；不提供时使用 region。
        bands：光谱波段列表，默认 B02/B03/B04/B08。
        asset_map：可选“波段 -> STAC asset key”映射。

    注意：
        CDSE STAC 的 s3:// 资产会自动改用 alternate HTTPS；下载通常需要
        本机环境变量 CDSE_ACCESS_TOKEN（或 CDSE_TOKEN）。缺少 Token 时
        download 阶段会返回 401/403 认证错误，不要声称已完成下载。

    返回：
        成功时返回 output_dir、manifest_path、mosaic 和 county_clip 输出路径；
        失败时返回 status=error、stage 和 message，不编造输出路径。
    """
    try:
        boundary_source = boundary_geojson or (region or None)
        return run_data_pipeline(
            region=region or None,
            bbox=bbox,
            start_date=start_date or None,
            end_date=end_date or None,
            cloud_cover=cloud_cover,
            max_scenes=max_scenes,
            output_dir=output_dir or None,
            bands=bands,
            mosaic_method=mosaic_method,
            mosaic_resolution=mosaic_resolution,
            boundary_source=boundary_source,
            asset_map=asset_map,
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc)}

# 统一管理 Agent 可以调用的工具
crop_tools = [
    inspect_raster_tool,
    preprocess_raster_tool,
    inspect_multitemporal_scenes_tool,
    stack_multitemporal_scenes_tool,
    remote_sensing_search_tool,
    remote_sensing_qa_tool,
    crop_segmentation_tool,
    crop_dataset_search_tool,
    search_stac_scenes_tool,
    run_remote_sensing_data_pipeline_tool,
]
