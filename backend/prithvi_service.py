
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from tools.crop_segmentation_tool import crop_segmenter, run_crop_segmentation


@asynccontextmanager
async def lifespan(app: FastAPI):
    """服务启动时加载模型，后续请求复用。"""
    print("正在初始化 Prithvi 模型服务...")

    crop_segmenter.load_model()

    print("Prithvi 模型服务已就绪。")

    yield

    print("Prithvi 模型服务正在关闭。")


app = FastAPI(
    title="Prithvi Crop Classification Service",
    description="基于 Prithvi-EO-1.0-100M 的农作物分类服务",
    version="1.0.0",
    lifespan=lifespan,
)


class PredictionRequest(BaseModel):
    image_path: str = Field(
        ...,
        description="输入的18波段GeoTIFF绝对路径",
    )

    output_path: str = Field(
        ...,
        description="分类结果GeoTIFF保存路径",
    )


@app.get("/health")
def health():
    """检查模型服务状态。"""
    return {
        "status": "ok",
        "model_loaded": crop_segmenter.model is not None,
    }


@app.post("/predict")
def predict(request: PredictionRequest):
    """执行农作物分类。"""

    image_path = Path(request.image_path)
    output_path = Path(request.output_path)

    if not image_path.is_absolute():
        raise HTTPException(
            status_code=400,
            detail="image_path 必须使用绝对路径",
        )

    if not output_path.is_absolute():
        raise HTTPException(
            status_code=400,
            detail="output_path 必须使用绝对路径",
        )

    if not image_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"输入影像不存在：{image_path}",
        )

    try:
        result = run_crop_segmentation(
            image_path=str(image_path),
            output_path=str(output_path),
        )

        return result

    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"模型推理失败：{str(e)}",
        )
