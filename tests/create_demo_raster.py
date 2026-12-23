
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin


# 1. 确定测试影像保存位置
output_path = Path("data/raw/demo.tif")

# 2. 确保保存目录存在
output_path.parent.mkdir(parents=True, exist_ok=True)

# 3. 创建模拟的三波段数据
# 每个波段都是 8 行、10 列
data = np.random.randint(
    0,
    10000,
    size=(3, 8, 10),
    dtype=np.uint16
    
)
# 人为设置两个无效像元位置
data[:, 0, 0] = 0
data[:, 3, 4] = 0
# 4. 定义地理空间变换参数
transform = from_origin(
    500000,  # 左上角 X 坐标
    4500000, # 左上角 Y 坐标
    10,      # X 方向像元大小：10 米
    10       # Y 方向像元大小：10 米
)

# 5. 写入 GeoTIFF 文件
with rasterio.open(
    output_path,
    "w",
    driver="GTiff",
    height=8,
    width=10,
    count=3,
    dtype="uint16",
    crs="EPSG:32645",
    transform=transform,
    nodata=0
) as dst:
    dst.write(data)

print(f"模拟遥感影像创建成功：{output_path}")
