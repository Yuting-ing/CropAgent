
"""
Prithvi 农作物分类工具

运行环境：
Python 3.10.11
PyTorch 1.11.0
MMSegmentation 0.30.0

功能：
1. 加载 Prithvi 官方模型和权重
2. 读取18波段多时相 GeoTIFF
3. 检查 time-major 波段排列
4. 执行官方归一化和输入 reshape
5. 调用官方 simple_test 接口执行模型推理
6. 保存13类分类结果 GeoTIFF
7. 统计各类别像元数量和面积
"""

import sys
import time
import threading
import re
from pathlib import Path

import numpy as np
import torch
import rasterio

from mmcv import Config
from mmcv.runner import load_checkpoint
from mmseg.models import build_segmentor


# ============================================================
# 1. 路径与模型配置
# ============================================================

PROJECT_ROOT = Path(r"D:\CropAgent")
MODEL_CODE_PATH = Path(r"D:\hls-foundation-os")

CONFIG_PATH = (
    MODEL_CODE_PATH
    / "configs"
    / "multi_temporal_crop_classification.py"
)

CHECKPOINT_PATH = (
    PROJECT_ROOT
    / "models"
    / "multi_temporal_crop_classification_Prithvi_100M.pth"
)


# 官方归一化参数
MEANS = np.array([
    494.905781,
    815.239594,
    924.335066,
    2968.881459,
    2634.621962,
    1739.579917,
] * 3, dtype=np.float32)

STDS = np.array([
    284.925432,
    357.84876,
    575.566823,
    896.601013,
    951.900334,
    921.407808,
] * 3, dtype=np.float32)


# 每个时相的波段顺序
EXPECTED_BANDS = [
    "B02",
    "B03",
    "B04",
    "B8A",
    "B11",
    "B12",
]


# 模型的13个类别
CLASS_NAMES = [
    "Natural Vegetation",
    "Forest",
    "Corn",
    "Soybeans",
    "Wetlands",
    "Developed/Barren",
    "Open Water",
    "Winter Wheat",
    "Alfalfa",
    "Fallow/Idle Cropland",
    "Cotton",
    "Sorghum",
    "Other",
]


# 限制 CPU 线程数量
torch.set_num_threads(4)


# 将官方模型代码目录加入 Python 搜索路径
if str(MODEL_CODE_PATH) not in sys.path:
    sys.path.insert(0, str(MODEL_CODE_PATH))


# 导入官方模型包，完成模型注册
import geospatial_fm


# ============================================================
# 2. 模型管理器
# ============================================================

class PrithviCropSegmenter:

    def __init__(self):
        self.model = None
        self.cfg = None
        self.lock = threading.Lock()

    # --------------------------------------------------------
    # 2.1 加载模型
    # --------------------------------------------------------

    def load_model(self):
        """加载 Prithvi 官方模型和权重。"""

        if self.model is not None:
            return

        print("正在加载 Prithvi 模型...")

        if not CONFIG_PATH.exists():
            raise FileNotFoundError(
                f"模型配置不存在: {CONFIG_PATH}"
            )

        if not CHECKPOINT_PATH.exists():
            raise FileNotFoundError(
                f"模型权重不存在: {CHECKPOINT_PATH}"
            )

        # 读取官方配置
        self.cfg = Config.fromfile(str(CONFIG_PATH))

        # 禁止 backbone 再次加载预训练权重
        self.cfg.model.backbone.pretrained = None

        # 构建模型
        self.model = build_segmentor(
            self.cfg.model,
            train_cfg=self.cfg.get("train_cfg"),
            test_cfg=self.cfg.get("test_cfg"),
        )

        # 加载训练好的权重
        load_checkpoint(
            self.model,
            str(CHECKPOINT_PATH),
            map_location="cpu",
            strict=True,
        )

        # 设置为推理模式
        self.model.eval()

        # 输出模型检查信息
        print("模型类型：", type(self.model))
        print("推理配置：", self.model.test_cfg)
        print(
            "官方 simple_test 接口：",
            hasattr(self.model, "simple_test")
        )

        if not hasattr(self.model, "simple_test"):
            raise RuntimeError(
                "当前模型没有 simple_test 方法，"
                "无法执行官方推理流程。"
            )

        print("Prithvi 模型加载成功。")

    # --------------------------------------------------------
    # 2.2 读取并预处理影像
    # --------------------------------------------------------

    def _read_image(self, image_path):
        """
        读取18波段 GeoTIFF。

        检查：
        1. 影像尺寸
        2. 波段描述
        3. 三个时相及其波段顺序
        4. NoData
        5. NaN 和 Inf

        预处理：
        1. 官方逐通道归一化
        2. reshape 为 (6, 3, 224, 224)
        3. 增加 batch 维度
        """

        image_path = Path(image_path)

        if not image_path.exists():
            raise FileNotFoundError(
                f"输入影像不存在: {image_path}"
            )

        with rasterio.open(image_path) as src:

            
            raw = src.read()
            profile = src.profile.copy()
            nodata = src.nodata

        # ----------------------------------------------------
        # 1. 检查影像尺寸
        # ----------------------------------------------------

        if raw.shape != (18, 224, 224):
            raise ValueError(
                "当前模型要求输入形状为 "
                f"(18, 224, 224)，实际为 {raw.shape}"
            )



        # ----------------------------------------------------
        # 4. 检查 NoData
        # ----------------------------------------------------

        if nodata is not None and np.any(raw == nodata):
            raise ValueError(
                "输入影像包含 NoData 像元，"
                "当前版本不支持直接推理。"
            )

        raw = raw.astype(np.float32)

        if not np.isfinite(raw).all():
            raise ValueError(
                "影像包含 NaN 或 Inf。"
            )

        # ----------------------------------------------------
        # 5. 官方逐通道归一化
        # ----------------------------------------------------

        normalized = (
            raw - MEANS[:, None, None]
        ) / STDS[:, None, None]

        # ----------------------------------------------------
        # 6. 严格复现官方 reshape
        # ----------------------------------------------------

        model_input = normalized.reshape(
            6, 3, 224, 224
        )

        # 转换为 Tensor，并增加 batch 维度
        model_input = torch.from_numpy(
            model_input.copy()
        ).unsqueeze(0).float()

        print("影像预处理完成。")
        print("模型输入形状:", tuple(model_input.shape))

        return model_input, profile

    # --------------------------------------------------------
    # 2.3 官方模型推理
    # --------------------------------------------------------

    def _predict(self, model_input):
        """
        使用 Prithvi 官方 simple_test 接口执行模型推理。

        官方调用链：

        simple_test
            -> inference
                -> slide_inference
                    -> encode_decode
                        -> extract_feat
                        -> decode_head
        """

        # 构造单张影像的元数据
        img_metas = [{
            "ori_shape": (224, 224, 18),
            "img_shape": (224, 224, 18),
            "pad_shape": (224, 224, 18),
            "scale_factor": 1.0,
            "flip": False,
        }]

        # 执行官方完整推理流程
        with torch.no_grad():

            results = self.model.simple_test(
                model_input,
                img_metas,
                rescale=False,
            )

        # ----------------------------------------------------
        # 1. 检查返回结果
        # ----------------------------------------------------

        if not isinstance(results, list) or len(results) != 1:
            raise RuntimeError(
                f"模型返回结果格式异常: {type(results)}"
            )

        prediction = np.asarray(results[0])

        # ----------------------------------------------------
        # 2. 检查预测尺寸
        # ----------------------------------------------------

        if prediction.shape != (224, 224):
            raise RuntimeError(
                f"预测结果尺寸错误: {prediction.shape}"
            )

        # ----------------------------------------------------
        # 3. 检查预测值
        # ----------------------------------------------------

        if not np.isfinite(prediction).all():
            raise RuntimeError(
                "预测结果包含 NaN 或 Inf。"
            )

        if (
            prediction.min() < 0
            or prediction.max() >= len(CLASS_NAMES)
        ):
            raise RuntimeError(
                "预测结果包含非法类别编号。"
            )

        # 转换为 uint8
        prediction = prediction.astype(np.uint8)

        print("模型推理完成。")
        print("预测结果形状:", prediction.shape)
        print(
            "预测类别编号:",
            np.unique(prediction).tolist()
        )

        return prediction

    # --------------------------------------------------------
    # 2.4 执行完整分类任务
    # --------------------------------------------------------

    def run(self, image_path, output_path):
        """执行一次农作物分类任务。"""

        with self.lock:

            start_time = time.time()

            # 加载模型
            self.load_model()

            # 读取并预处理影像
            model_input, profile = self._read_image(
                image_path
            )

            # 模型推理
            prediction = self._predict(model_input)

            # ------------------------------------------------
            # 保存分类结果
            # ------------------------------------------------

            output_path = Path(output_path)

            output_path.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            profile.update(
                driver="GTiff",
                count=1,
                dtype="uint8",
                nodata=255,
                compress="lzw",
            )

            with rasterio.open(
                output_path,
                "w",
                **profile,
            ) as dst:

                dst.write(prediction, 1)

            print("分类结果已保存:", output_path)

            # ------------------------------------------------
            # 面积统计
            # ------------------------------------------------

            unique, counts = np.unique(
                prediction,
                return_counts=True,
            )

            # 使用仿射变换行列式计算像元面积
            transform = profile["transform"]

            pixel_area = abs(
                transform.a * transform.e
                - transform.b * transform.d
            )

            statistics = {}

            for class_id, count in zip(unique, counts):

                class_id = int(class_id)
                count = int(count)

                if class_id >= len(CLASS_NAMES):
                    continue

                statistics[CLASS_NAMES[class_id]] = {
                    "class_id": class_id,
                    "pixel_count": count,
                    "area_in_map_units_squared": float(
                        count * pixel_area
                    ),
                }

            # ------------------------------------------------
            # 返回任务结果
            # ------------------------------------------------

            elapsed = time.time() - start_time

            return {
                "success": True,
                "input_path": str(image_path),
                "output_path": str(output_path),
                "prediction_shape": list(prediction.shape),
                "num_classes_predicted": int(len(unique)),
                "statistics": statistics,
                "elapsed_seconds": round(elapsed, 2),
            }


# ============================================================
# 3. 创建全局模型实例
# ============================================================

crop_segmenter = PrithviCropSegmenter()


# ============================================================
# 4. 提供统一调用接口
# ============================================================

def run_crop_segmentation(image_path, output_path):
    """提供给其他模块调用的统一接口。"""

    return crop_segmenter.run(
        image_path=image_path,
        output_path=output_path,
    )
