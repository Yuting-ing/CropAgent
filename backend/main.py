
from pathlib import Path
import traceback
import base64
import struct
import zlib

import numpy as np
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from agent.graph import agent
import uuid
import httpx
# ==============================
# 项目路径
# ==============================

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = (PROJECT_DIR / "outputs").resolve()
# 用户上传的遥感影像目录
UPLOAD_DIR = (PROJECT_DIR / "uploads").resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# 单个文件最大限制：100 MB
MAX_UPLOAD_SIZE = 100 * 1024 * 1024

# ==============================
# 作物类别与颜色
# ==============================

CLASS_NAMES = {
    0: "Natural Vegetation",
    1: "Forest",
    2: "Corn",
    3: "Soybeans",
    4: "Wetlands",
    5: "Developed/Barren",
    6: "Open Water",
    7: "Winter Wheat",
    8: "Alfalfa",
    9: "Fallow/Idle Cropland",
    10: "Cotton",
    11: "Sorghum",
    12: "Other",
}

CLASS_COLORS = {
    0: (120, 170, 80),
    1: (25, 110, 55),
    2: (255, 210, 50),
    3: (50, 150, 220),
    4: (70, 190, 170),
    5: (170, 150, 130),
    6: (30, 100, 220),
    7: (230, 180, 80),
    8: (130, 200, 100),
    9: (190, 160, 100),
    10: (220, 80, 80),
    11: (180, 80, 180),
    12: (150, 150, 150),
}


# ==============================
# PNG 编码函数
# 不依赖 Pillow
# ==============================

def encode_png_rgba(image):
    """
    将 RGBA 数组编码为 PNG 字节。
    image shape: (height, width, 4)
    """

    height, width, _ = image.shape

    def make_chunk(chunk_type, data):
        chunk = chunk_type + data
        crc = zlib.crc32(chunk) & 0xffffffff

        return (
            struct.pack(">I", len(data))
            + chunk
            + struct.pack(">I", crc)
        )

    # PNG 每行前面添加一个 filter byte，0表示不使用滤波
    raw_data = b"".join(
        b"\x00" + image[row].tobytes()
        for row in range(height)
    )

    png_data = (
        b"\x89PNG\r\n\x1a\n"
        + make_chunk(
            b"IHDR",
            struct.pack(
                ">2I5B",
                width,
                height,
                8,
                6,  # RGBA
                0,
                0,
                0
            )
        )
        + make_chunk(b"IDAT", zlib.compress(raw_data))
        + make_chunk(b"IEND", b"")
    )

    return png_data


# ==============================
# 创建 FastAPI 应用
# ==============================

app = FastAPI(
    title="CropAgent",
    description="农业遥感智能分析平台",
    version="1.0.0"
)


# ==============================
# 跨域配置
# ==============================

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str
    conversation_id: str = Field(
        min_length=1,
        max_length=128
    )
class SegmentRequest(BaseModel):
    upload_id: str = Field(
        min_length=32,
        max_length=32
    )

# ==============================
# 首页
# ==============================

@app.get("/")
def home():
    return {
        "message": "欢迎使用 CropAgent 农业遥感智能分析平台",
        "status": "running"
    }


# ==============================
# 健康检查
# ==============================

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "CropAgent Backend"
    }

# ==============================
# 上传遥感 GeoTIFF 影像
# ==============================

@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...)):

    # 1. 检查文件扩展名
    if not file.filename or not file.filename.lower().endswith(
        (".tif", ".tiff")
    ):
        raise HTTPException(
            status_code=400,
            detail="目前只支持 .tif 或 .tiff 格式"
        )

    # 2. 使用随机文件名，避免重名和路径穿越
    upload_id = uuid.uuid4().hex
    saved_path = UPLOAD_DIR / f"{upload_id}.tif"
    temp_path = UPLOAD_DIR / f"{upload_id}.part"

    try:
        # 3. 分块保存文件，同时限制上传大小
        total_size = 0

        with open(temp_path, "wb") as output_file:

            while True:
                chunk = await file.read(1024 * 1024)

                if not chunk:
                    break

                total_size += len(chunk)

                if total_size > MAX_UPLOAD_SIZE:
                    raise HTTPException(
                        status_code=413,
                        detail="文件过大，最大支持 100 MB"
                    )

                output_file.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="上传文件不能为空"
            )

        # 4. 检查文件是否为可读取的 GeoTIFF
        try:
            with rasterio.open(temp_path) as src:

                band_count = src.count
                width = src.width
                height = src.height
                crs = str(src.crs) if src.crs else None
                data_type = src.dtypes[0]

        except Exception:
            raise HTTPException(
                status_code=400,
                detail="文件无法作为有效的 GeoTIFF 读取"
            )

        # 5. 检查当前模型的基本输入规格
        if band_count != 18:
            raise HTTPException(
                status_code=400,
                detail=f"波段数量不符合要求：当前为 {band_count}，需要 18 个波段"
            )

        if width != 224 or height != 224:
            raise HTTPException(
                status_code=400,
                detail=f"影像尺寸不符合要求：当前为 {width}×{height}，需要 224×224"
            )

        if crs is None:
            raise HTTPException(
                status_code=400,
                detail="影像缺少坐标参考系统 CRS"
            )

        # 6. 验证通过，正式保存
        temp_path.replace(saved_path)

        return {
            "status": "success",
            "message": "影像上传成功，基本格式检查通过",
            "upload_id": upload_id,
            "filename": file.filename,
            "size": total_size,
            "band_count": band_count,
            "width": width,
            "height": height,
            "crs": crs,
            "data_type": data_type
        }

    except HTTPException:
        raise

    except Exception as e:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"影像上传失败：{str(e)}"
        )

    finally:
        await file.close()

        # 清理未完成的临时文件
        if temp_path.exists():
            temp_path.unlink()

    
# ==============================
# 执行农作物分类
# ==============================

@app.post("/api/segment")
def segment_image(request: SegmentRequest):

    upload_id = request.upload_id

    # 1. 验证 upload_id，防止路径穿越
    if not all(
        char in "0123456789abcdef"
        for char in upload_id.lower()
    ):
        raise HTTPException(
            status_code=400,
            detail="不合法的上传编号"
        )

    # 2. 找到已经上传的影像
    image_path = (UPLOAD_DIR / f"{upload_id}.tif").resolve()

    if image_path.parent != UPLOAD_DIR:
        raise HTTPException(
            status_code=400,
            detail="不合法的影像路径"
        )

    if not image_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="找不到上传影像，请重新上传"
        )

    # 3. 设置分类结果保存路径
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output_path = OUTPUT_DIR / f"{upload_id}_prediction.tif"

    # 4. 调用 Prithvi 独立模型服务
    try:
        response = httpx.post(
            "http://127.0.0.1:8001/predict",
            json={
                "image_path": str(image_path),
                "output_path": str(output_path)
            },
            timeout=300.0
        )

        response.raise_for_status()

        model_result = response.json()

        # 5. 检查分类结果文件是否生成
        if not output_path.is_file():
            raise HTTPException(
                status_code=500,
                detail="模型服务已返回，但没有找到分类结果文件"
            )

        return {
            "status": "success",
            "message": "农作物分类完成",
            "upload_id": upload_id,
            "result_filename": output_path.name,
            "result_url": f"/api/results/{output_path.name}",
            "model_result": model_result
        }

    except HTTPException:
        raise

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="Prithvi 模型推理超时"
        )

    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Prithvi 模型服务执行失败：{e.response.text}"
        )

    except httpx.RequestError as e:
        raise HTTPException(
            status_code=503,
            detail=f"无法连接 Prithvi 模型服务：{str(e)}"
        )

# ==============================
# Agent 聊天接口
# ==============================

@app.post("/api/chat")
def chat(request: ChatRequest):
    user_input = request.message.strip()
    conversation_id = request.conversation_id.strip()

    if not user_input:
        raise HTTPException(
            status_code=400,
            detail="消息内容不能为空"
        )

    if not conversation_id:
        raise HTTPException(
            status_code=400,
            detail="会话 ID 不能为空"
        )

    try:
        config = {
            "configurable": {
                "thread_id": conversation_id
            }
        }

        result = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": user_input
                    }
                ]
            },
            config=config
        )

        answer = result["messages"][-1].content

        return {
            "status": "success",
            "conversation_id": conversation_id,
            "message": user_input,
            "answer": answer
        }

    except Exception as e:
        print("\n========== Agent 执行异常 ==========")
        traceback.print_exc()
        print("====================================\n")

        raise HTTPException(
            status_code=500,
            detail=f"Agent 执行失败：{str(e)}"
        )


# ==============================
# 获取分类结果文件列表
# ==============================

@app.get("/api/results")
def list_results():

    if not OUTPUT_DIR.exists():
        return {"results": []}

    results = []

    for file_path in OUTPUT_DIR.glob("*.tif"):

        if file_path.is_file():
            results.append({
                "filename": file_path.name,
                "size": file_path.stat().st_size,
                "url": f"/api/results/{file_path.name}"
            })

    results.sort(
        key=lambda item: item["filename"],
        reverse=True
    )

    return {"results": results}


# ==============================
# 获取指定 GeoTIFF 文件
# ==============================

@app.get("/api/results/{filename}")
def get_result(filename: str):

    if (
        not filename.lower().endswith((".tif", ".tiff"))
        or Path(filename).name != filename
    ):
        raise HTTPException(
            status_code=400,
            detail="不合法的文件名"
        )

    file_path = (OUTPUT_DIR / filename).resolve()

    if file_path.parent != OUTPUT_DIR:
        raise HTTPException(
            status_code=403,
            detail="禁止访问该路径"
        )

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="分类结果文件不存在"
        )

    return FileResponse(
        path=str(file_path),
        media_type="image/tiff",
        filename=file_path.name
    )


# ==============================
# GeoTIFF 地图预览接口
# ==============================

@app.get("/api/results/{filename}/preview")
def preview_result(filename: str):

    # 文件名安全检查
    if (
        not filename.lower().endswith((".tif", ".tiff"))
        or Path(filename).name != filename
    ):
        raise HTTPException(
            status_code=400,
            detail="不合法的文件名"
        )

    file_path = (OUTPUT_DIR / filename).resolve()

    if file_path.parent != OUTPUT_DIR:
        raise HTTPException(
            status_code=403,
            detail="禁止访问该路径"
        )

    if not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="分类结果文件不存在"
        )

    try:
        with rasterio.open(file_path) as src:
                        # ==============================
            # 原始 GeoTIFF 分类统计
            # ==============================

            # 读取原始分类数据，不使用重投影后的数组
            source_data = src.read(1)

            # 有效类别范围为 0～12
            valid_mask = (
                (source_data >= 0)
                & (source_data <= 12)
            )

            # 排除 NoData
            if src.nodata is not None:
                valid_mask &= (source_data != src.nodata)

            valid_data = source_data[valid_mask]

            # 有效分类像元总数
            total_pixels = int(valid_data.size)

            # 计算单个像元的面积
            # 仿射变换行列式适用于存在旋转项的栅格
            pixel_area = abs(
                src.transform.a * src.transform.e
                - src.transform.b * src.transform.d
            )

            # 当前统计实现要求投影坐标系，且单位为米
            if not src.crs.is_projected:
                raise HTTPException(
                    status_code=400,
                    detail="当前统计接口暂不支持经纬度坐标系的面积计算"
                )

            if src.crs.linear_units != "metre":
                raise HTTPException(
                    status_code=400,
                    detail="当前统计接口暂不支持非米制投影坐标系"
                )

            pixel_area_m2 = float(pixel_area)

            # 逐类别统计
            statistics = []

            for class_id, class_name in CLASS_NAMES.items():

                pixel_count = int(
                    np.count_nonzero(valid_data == class_id)
                )

                area_m2 = pixel_count * pixel_area_m2
                area_hectares = area_m2 / 10000

                percentage = (
                    pixel_count / total_pixels * 100
                    if total_pixels > 0
                    else 0
                )

                statistics.append({
                    "class_id": class_id,
                    "name": class_name,
                    "pixel_count": pixel_count,
                    "area_m2": round(area_m2, 2),
                    "area_hectares": round(area_hectares, 4),
                    "percentage": round(percentage, 2)
                })

            # 主要农作物统计
            crop_class_ids = [2, 3, 7, 8, 10, 11]

            crop_statistics = [
                item
                for item in statistics
                if item["class_id"] in crop_class_ids
            ]

            crop_pixels = sum(
                item["pixel_count"]
                for item in crop_statistics
            )

            crop_area_m2 = sum(
                item["area_m2"]
                for item in crop_statistics
            )
            if src.crs is None:
                raise HTTPException(
                    status_code=400,
                    detail="GeoTIFF 缺少坐标参考系统"
                )

            # 目标坐标系：WGS84 经纬度
            dst_crs = "EPSG:4326"

            # 计算目标影像的空间变换和尺寸
            dst_transform, dst_width, dst_height = (
                calculate_default_transform(
                    src.crs,
                    dst_crs,
                    src.width,
                    src.height,
                    *src.bounds
                )
            )

            # 防止异常大影像导致内存占用过高
            if dst_width * dst_height > 4_000_000:
                raise HTTPException(
                    status_code=400,
                    detail="预览影像尺寸过大"
                )

            # 创建重投影后的分类数组
            dst_data = np.full(
                (dst_height, dst_width),
                255,
                dtype=np.uint8
            )

            # 最近邻重采样，保留分类标签整数值
            reproject(
                source=rasterio.band(src, 1),
                destination=dst_data,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=src.nodata,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                dst_nodata=255,
                resampling=Resampling.nearest
            )

            # 创建 RGBA 图像
            rgba = np.zeros(
                (dst_height, dst_width, 4),
                dtype=np.uint8
            )

            for class_id, color in CLASS_COLORS.items():

                mask = dst_data == class_id

                rgba[mask, 0] = color[0]
                rgba[mask, 1] = color[1]
                rgba[mask, 2] = color[2]
                rgba[mask, 3] = 220

            # NoData 保持透明
            rgba[dst_data == 255, 3] = 0

            # 计算 Leaflet 所需经纬度边界
            west = dst_transform.c
            north = dst_transform.f
            east = west + dst_width * dst_transform.a
            south = north + dst_height * dst_transform.e

            bounds = [
                [south, west],
                [north, east]
            ]

        # 编码 PNG
        png_bytes = encode_png_rgba(rgba)

        # 转为 Base64
        image_base64 = base64.b64encode(
            png_bytes
        ).decode("utf-8")

        # 返回图层、范围和图例
        legend = [
            {
                "class_id": class_id,
                "name": name,
                "color": "#{:02x}{:02x}{:02x}".format(
                    *CLASS_COLORS[class_id]
                )
            }
            for class_id, name in CLASS_NAMES.items()
        ]

        return {
            "status": "success",
            "filename": filename,
            "crs": "EPSG:4326",
            "width": dst_width,
            "height": dst_height,
            "bounds": bounds,
            "image": f"data:image/png;base64,{image_base64}",
            "legend": legend,

            # 分类统计
            "statistics": {
                "total_pixels": total_pixels,
                "pixel_area_m2": round(pixel_area_m2, 4),
                "total_area_m2": round(
                    total_pixels * pixel_area_m2, 2
                ),
                "total_area_hectares": round(
                    total_pixels * pixel_area_m2 / 10000, 4
                ),
                "classes": statistics,

                # 主要农作物汇总
                "crop_summary": {
                    "crop_pixels": crop_pixels,
                    "crop_area_m2": round(crop_area_m2, 2),
                    "crop_area_hectares": round(
                        crop_area_m2 / 10000, 4
                    )
                },
                "crop_classes": crop_statistics
            }
        }

    except HTTPException:
        raise

    except Exception as e:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=f"地图预览生成失败：{str(e)}"
        )
