
from pathlib import Path
import pandas as pd

# 输入文件
input_path = Path(
    "data/raw/2024年新疆及毗邻地区农作物种植类型田间调查数据集.xls"
)

# 输出文件
output_path = Path(
    "data/processed/field_samples_2024.csv"
)

# 读取数据
df = pd.read_excel(input_path)

# 规范化作物名称
df["种植种类"] = (
    df["种植种类"]
    .astype(str)
    .str.strip()
)

# 转换调查时间
df["时间"] = pd.to_datetime(
    df["时间"],
    errors="coerce"
)

# 转换经纬度
df["纬度"] = pd.to_numeric(
    df["纬度"],
    errors="coerce"
)

df["经度"] = pd.to_numeric(
    df["经度"],
    errors="coerce"
)

# 检查坐标有效性
valid_coordinates = (
    df["纬度"].between(-90, 90)
    & df["经度"].between(-180, 180)
)

if not valid_coordinates.all():
    raise ValueError("发现无效经纬度，请检查原始数据。")

# 保存标准化数据
output_path.parent.mkdir(
    parents=True,
    exist_ok=True
)

df.to_csv(
    output_path,
    index=False,
    encoding="utf-8-sig"
)

print("地面调查样本整理完成！")
print("样本数量：", len(df))
print("作物类别数：", df["种植种类"].nunique())
print("输出路径：", output_path.resolve())
print("\n类别分布：")
print(df["种植种类"].value_counts())
