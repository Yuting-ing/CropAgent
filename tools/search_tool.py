
from langchain_core.tools import tool

from tools.data_tools import inspect_multitemporal_scenes
from tools.search_services.tavily_service import search_web
from tools.search_services.stac_service import (
    search_satellite_images,
    search_hls_images,
)
from tools.boundary_service import get_region_geometry


@tool("remote_sensing_search_tool")
def remote_sensing_search_tool(
    task: str,
    region: str = "",
    start_date: str = "",
    end_date: str = "",
    bbox: list = None,
    data_source: str = "sentinel2",
    cloud_cover: int = 30,
    max_results: int = 5
) -> dict:
    """
    搜索农业遥感研究资料和卫星影像。

    task: 遥感任务描述。
    region: 研究区域，例如喀什地区。
    start_date/end_date: 日期，格式 YYYY-MM-DD。
    bbox: 空间范围；未提供时自动读取行政区边界。
    data_source: sentinel2 或 hls。
    cloud_cover: Sentinel-2 最大云量百分比。
    max_results: 最大返回数量。
    """

    # 1. 构造网络检索关键词
    query = f"{region} {task} agriculture remote sensing crop"

    web_result = search_web(
        query=query,
        max_results=max_results
    )

    # 2. 自动解析行政区边界
    aoi_geojson = None

    if bbox is None and region:
        try:
            aoi_geojson = get_region_geometry(region)
        except Exception as e:
            return {
                "status": "error",
                "message": f"行政区边界解析失败：{str(e)}",
                "web_search": web_result,
                "satellite_search": {
                    "status": "skipped",
                    "products": []
                }
            }

    # 3. 检索卫星影像
    if data_source.lower() == "sentinel2":
        satellite_result = search_satellite_images(
            bbox=bbox,
            aoi_geojson=aoi_geojson,
            start_date=start_date or None,
            end_date=end_date or None,
            cloud_cover=cloud_cover,
            max_results=max_results
        )

    elif data_source.lower() == "hls":
        if bbox is None and aoi_geojson is not None:
            satellite_result = {
                "status": "error",
                "message": "当前 HLS 检索接口只支持 bbox，暂不支持行政区 GeoJSON。",
                "products": []
            }
        else:
            satellite_result = search_hls_images(
                bbox=bbox,
                start_date=start_date or None,
                end_date=end_date or None,
                max_results=max_results
            )

    else:
        satellite_result = {
            "status": "error",
            "message": "不支持的数据源，请选择 sentinel2 或 hls。",
            "products": []
        }

    return {
        "task": task,
        "region": region,
        "data_source": data_source,
        "boundary_status": (
            "行政区边界解析成功"
            if aoi_geojson is not None
            else "使用用户提供的 bbox"
            if bbox is not None
            else "未提供空间范围"
        ),
        "web_search": web_result,
        "satellite_search": satellite_result
    }
