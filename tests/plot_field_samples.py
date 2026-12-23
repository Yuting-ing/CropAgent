
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np

# 1. 读取地面调查数据
input_path = Path(
    "data/raw/2024年新疆及毗邻地区农作物种植类型田间调查数据集.xls"
)

df = pd.read_excel(input_path)

# 2. 清理作物类别名称
df["种植种类"] = df["种植种类"].astype(str).str.strip()

# 3. 设置中文字体
plt.rcParams["font.sans-serif"] = [
    "Microsoft YaHei",
    "SimHei"
]
plt.rcParams["axes.unicode_minus"] = False

# 4. 创建画布
fig, ax = plt.subplots(figsize=(12, 8))

# 5. 按作物类别绘制调查点
categories = sorted(df["种植种类"].unique())

for category in categories:
    subset = df[df["种植种类"] == category]

    ax.scatter(
        subset["经度"],
        subset["纬度"],
        label=f"{category} ({len(subset)})",
        s=35,
        alpha=0.8
    )

# 6. 设置标题和坐标轴
ax.set_title(
    "2024年新疆农作物地面调查样本空间分布",
    fontsize=16
)

ax.set_xlabel("经度（°）", fontsize=12)
ax.set_ylabel("纬度（°）", fontsize=12)

# 7. 设置图例和网格
ax.legend(
    title="作物类别（样本数量）",
    bbox_to_anchor=(1.02, 1),
    loc="upper left"
)

ax.grid(alpha=0.3)

# 8. 保存图片
output_dir = Path("outputs/maps")
output_dir.mkdir(parents=True, exist_ok=True)

output_path = output_dir / "field_samples_distribution.png"

plt.tight_layout()
plt.savefig(output_path, dpi=300, bbox_inches="tight")

print("调查点绘制完成！")
print("样本数量：", len(df))
print("作物类别数：", df["种植种类"].nunique())
print("经度范围：", df["经度"].min(), df["经度"].max())
print("纬度范围：", df["纬度"].min(), df["纬度"].max())
print("图片保存位置：", output_path.resolve())

plt.show()
