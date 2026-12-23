
import httpx

from langchain_core.tools import tool

from tools.data_tools import inspect_multitemporal_scenes
from tools.raster_tools import inspect_raster as inspect_raster_file
from tools.preprocess_tools import preprocess_raster as preprocess_raster_file
from tools.stack_tools import stack_multitemporal_scenes
from tools.search_tool import remote_sensing_search_tool
from tools.qa_tool import remote_sensing_qa_tool
from tools.crop_dataset_tools import crop_dataset_search_tool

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
]
