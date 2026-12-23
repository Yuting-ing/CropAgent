
import sys
import torch
import joblib
from pathlib import Path

# 项目路径
PROJECT_DIR = Path(__file__).resolve().parents[1]
MODEL_DIR = PROJECT_DIR / "models" / "s2-phenocnn"
SRC_DIR = MODEL_DIR / "src"
WEIGHT_DIR = MODEL_DIR / "models" / "cnn1d"

# 导入原项目的模型结构
sys.path.insert(0, str(SRC_DIR))
from inference import CropCNN1D

def main():
    print("========== S2-PhenoCNN 前向传播测试 ==========")

    # 1. 加载类别编码器
    encoders = joblib.load(WEIGHT_DIR / "cnn1d_encoders.pkl")
    le_crop = encoders["crop"]
    le_pheno = encoders["pheno"]

    # 2. 加载模型权重
    state = torch.load(
        WEIGHT_DIR / "cnn1d_best.pt",
        map_location="cpu"
    )

    # 3. 从权重恢复网络结构
    c1 = state["conv1.weight"].shape[0]
    in_channels = state["conv1.weight"].shape[1]
    width_mult = c1 / 64.0

    c3 = state["conv3.weight"].shape[0]
    fc_in = state["fc.weight"].shape[1]
    n_pheno_scalars = fc_in - c3 - 1

    # 4. 创建模型
    model = CropCNN1D(
        n_channels=in_channels,
        n_crop=len(le_crop.classes_),
        n_pheno=len(le_pheno.classes_),
        dropout=0.0,
        width_mult=width_mult,
        n_pheno_scalars=n_pheno_scalars
    )

    # 5. 加载权重并切换到推理模式
    model.load_state_dict(state)
    model.eval()

    print("模型结构创建成功")
    print("模型权重加载成功")
    print("作物类别：", list(le_crop.classes_))
    print("物候类别：", list(le_pheno.classes_))

    # 6. 构造随机输入
    batch_size = 2
    x = torch.randn(batch_size, 365, in_channels)
    pdoy = torch.tensor([180.0, 200.0])
    pheno_scalars = torch.randn(batch_size, n_pheno_scalars)

    # 7. 前向传播
    with torch.no_grad():
        crop_output, pheno_output = model(
            x, pdoy, pheno_scalars
        )

    print("\n前向传播成功！")
    print("作物输出形状：", crop_output.shape)
    print("物候输出形状：", pheno_output.shape)

    # 8. 输出随机样本的预测类别
    crop_pred = crop_output.argmax(dim=1)
    pheno_pred = pheno_output.argmax(dim=1)

    print("\n随机样本预测结果（仅验证程序，不代表真实分类）：")
    for i in range(batch_size):
        crop_name = le_crop.inverse_transform(
            [crop_pred[i].item()]
        )[0]
        pheno_name = le_pheno.inverse_transform(
            [pheno_pred[i].item()]
        )[0]

        print(f"样本{i + 1}：{crop_name}，{pheno_name}")

    print("\n========== 测试结束 ==========")


if __name__ == "__main__":
    main()
