# CropAgent 数据准备管线（第一块技能）

本目录实现农科院反馈中的第一块基础能力：

```text
STAC 检索 → 资产下载 → SCL 云掩膜/预处理 → 多景拼接/合成 → 县域裁剪 → 数据清单
```

当前版本面向 **Sentinel-2 L2A**，可独立通过 Python API 或 CLI 运行，并已注册为 Agent 工具。

## 1. 模块

| 文件 | 职责 |
|---|---|
| `pipeline.py` | 六步编排器 `run_data_pipeline`、STAC 检索 `search_stac_scenes`、数据清单 |
| `download.py` | 下载/复制 STAC 资产，支持本地路径、`file://`、HTTP(S) 和重试，计算 SHA256 |
| `preprocess.py` | 读取 SCL 云掩膜，统一网格与分辨率，输出多波段 GeoTIFF 和云掩膜 |
| `mosaic.py` | 将多景预处理影像对齐到公共网格并按 median/mean/first/max/min 合成 |
| `clip.py` | 将拼接结果按行政区/县域 GeoJSON 裁剪，支持边界 CRS 转换 |
| `manifest.py` | 时间、文件校验和、JSON 清单辅助函数 |
| `errors.py` | 带阶段信息的 `DataPipelineError` |

命令行入口：`tools/run_data_pipeline.py`。

## 2. 依赖

在 CropAgent 根目录创建主项目虚拟环境并安装依赖：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install pytest
```

数据管线直接依赖：`rasterio`、`shapely`、`requests`、`numpy`（已包含在 `requirements.txt`）。

## 3. CLI 使用

### 3.1 在线 STAC 检索并跑完整管线

```powershell
.\.venv\Scripts\Activate.ps1
python -X utf8 tools/run_data_pipeline.py `
  --region 喀什地区 `
  --start-date 2026-04-01 `
  --end-date 2026-09-30 `
  --cloud-cover 20 `
  --max-scenes 3 `
  --mosaic-method median `
  --output-dir outputs/data_pipeline/kashgar_demo
```

> **CDSE 下载认证提示**：Copernicus Data Space STAC 检索公开，但资产通常是 `s3://eodata/...`。管线会自动改用资产的 `alternate.https` 地址；下载通常仍需要 OIDC Token，请在本机设置环境变量 `CDSE_ACCESS_TOKEN`（或 `CDSE_TOKEN`）。没有 Token 时 `download` 阶段会返回 401/403 认证提示，不能声称下载成功；离线验证可使用 `--scenes-json` 指向本地、`file://` 或公开 HTTP(S) 资产。

`--region` 会读取仓库内置的 `data/boundaries/新疆维吾尔自治区_市.geojson` 获取行政区边界（EPSG:4490），并在最后一步用作县域裁剪范围。

也可以使用 `--bbox MIN_LON MIN_LAT MAX_LON MAX_LAT` 检索，但县域裁剪仍需额外提供 `--region` 或 `--boundary-geojson`。

### 3.2 离线/可复现运行

准备一个 STAC-like 场景 JSON（或 `--scenes-json` 指向已有搜索结果）。资产可以是本地路径、`file://` URI 或 HTTP(S) URL：

```json
[
  {
    "id": "S2_TEST_A",
    "datetime": "2026-07-11T05:16:21Z",
    "cloud_cover": 10.0,
    "assets": {
      "B02_10m": "C:/data/scene_a/B02.tif",
      "B03_10m": "C:/data/scene_a/B03.tif",
      "B04_10m": "C:/data/scene_a/B04.tif",
      "B08_10m": "C:/data/scene_a/B08.tif",
      "SCL_20m": "C:/data/scene_a/SCL.tif"
    }
  }
]
```

运行：

```powershell
python -X utf8 tools/run_data_pipeline.py `
  --scenes-json path\to\scenes.json `
  --boundary-geojson path\to\county.geojson `
  --boundary-crs EPSG:4326 `
  --output-dir outputs/data_pipeline/offline_demo
```

`--scenes-json` 支持场景数组，或包含 `products`/`scenes`/`items`/`features` 数组的对象。

### 3.3 常用参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--region` | 无 | 新疆行政区名称，用于 STAC 检索与县域裁剪 |
| `--bbox` | 无 | `[min_lon, min_lat, max_lon, max_lat]` |
| `--start-date` / `--end-date` | 无 | 日期范围 `YYYY-MM-DD` |
| `--cloud-cover` | `30` | 最大云量百分比 |
| `--max-scenes` | `3` | 使用场景数量 |
| `--bands` | `B02 B03 B04 B08` | 输出光谱波段 |
| `--scl-band` | `SCL` | 云掩膜波段；传 `none` 可跳过云掩膜 |
| `--cloud-classes` | `0 1 3 8 9 10 11` | 需要掩膜的 SCL 类别 |
| `--mosaic-method` | `median` | `median`/`mean`/`first`/`max`/`min` |
| `--mosaic-resolution` | 第一景分辨率 | 拼接目标分辨率（米） |
| `--boundary-geojson` | 无 | 自定义县域 GeoJSON |
| `--boundary-crs` | GeoJSON crs 或 `EPSG:4326` | 边界坐标系 |
| `--apply-scale` | 关闭 | 是否应用源影像 scale/offset |
| `--all-touched` | 关闭 | 裁剪时包含接触边界的全部像元 |

## 4. Python API

```python
from tools.data_pipeline import run_data_pipeline, search_stac_scenes

# 仅检索 Sentinel-2 L2A 场景
search = search_stac_scenes(
    region="喀什地区",
    start_date="2026-04-01",
    end_date="2026-09-30",
    cloud_cover=20,
    max_results=3,
)

# 完整六步管线
result = run_data_pipeline(
    region="喀什地区",
    start_date="2026-04-01",
    end_date="2026-09-30",
    cloud_cover=20,
    max_scenes=3,
    mosaic_method="median",
    output_dir="outputs/data_pipeline/kashgar_demo",
)
```

`run_data_pipeline` 返回结构化字典：

- 成功：`status="success"`，包含 `output_dir`、`manifest_path` 和 `search`/`download`/`preprocess`/`mosaic`/`clip` 阶段摘要；
- 失败：`status="error"`，包含 `stage`、`message`、`details` 和已写入的 `manifest_path`；设置 `raise_on_error=True` 可让异常继续抛出。

## 5. 各阶段说明

### 5.1 STAC 检索

`search_stac_scenes` 复用 `tools/search_services/stac_service.py` 的 Copernicus Data Space STAC 检索，返回按时间和云量排序的 Sentinel-2 L2A 场景。当前 v1 只支持 Sentinel-2 L2A（HLS 可后续接入）。

### 5.2 下载

- 自动将 `B02/B03/B04/B08` 解析为 `B02_10m` 等 STAC asset key，`SCL` 解析为 `SCL_20m`；
- 支持本地路径、`file://`、HTTP(S)；
- CDSE STAC 返回的 `s3://eodata/...` 会优先使用资产 `asset_metadata.alternate_https` 地址；CDSE 下载通常需要环境变量 `CDSE_ACCESS_TOKEN` 或 `CDSE_TOKEN`，缺少认证时返回明确的 401/403 错误；
- 可配置单次超时和重试次数；
- 每个资产记录绝对路径、大小和 SHA256。

### 5.3 云掩膜与预处理

- 以第一光谱波段（默认 B02，10m）为参考网格；
- 将其他光谱波段按双线性重采样到目标网格，将 SCL 按最近邻重采样；
- 默认掩膜 SCL 类别 `0=无数据`、`1=饱和/缺陷`、`3=云影`、`8=中概率云`、`9=高概率云`、`10=薄卷云`、`11=雪/冰`；
- 输出 `preprocessed.tif` 为 float32，默认 NoData `-9999`；`cloud_mask.tif` 为 uint8，`1=被掩膜`、`0=清晰`；
- 默认保留原始像元值，`apply_scale=True` 时按源 GeoTIFF 的 scale/offset 缩放；
- 当前只做 SCL 掩膜和网格对齐，不做正式大气校正、BRDF 校正或辐射一致性归一化。

### 5.4 拼接/合成

- 所有预处理场景重投影/对齐到同一 CRS 和公共范围；
- 云掩膜像素作为 NoData 不参与合成；
- `median` 适合多景云去除合成，`first` 适合按提供顺序取首个有效像元；
- 输出 `mosaic.tif`（float32，默认 NoData `-9999`）和 `mosaic_report.json`。

### 5.5 县域裁剪

- `boundary_source` 可以是行政区名称、GeoJSON 文件路径或 GeoJSON 字典；
- 内置新疆地市 GeoJSON 使用 `EPSG:4490`，自动转换到拼接影像 CRS（通常是 UTM）；
- 使用 `rasterio.mask.mask` 裁剪并输出 `county_clip.tif` 与 `clip_report.json`；
- 支持 `all_touched` 控制边界像元处理；裁剪后可能因几何边界取整产生 1 像素差异。

### 5.6 数据清单

```text
outputs/data_pipeline/<run_id>/
├── data_manifest.json
├── search_results.json
├── raw/
│   ├── download_report.json
│   └── <scene_id>/{B02,B03,B04,B08,SCL}.tif
├── preprocessed/
│   ├── preprocess_report.json
│   └── <scene_id>/
│       ├── preprocessed.tif
│       ├── cloud_mask.tif
│       └── preprocess_report.json
├── mosaic/
│   ├── mosaic.tif
│   └── mosaic_report.json
└── clip/
    ├── county_clip.tif
    └── clip_report.json
```

`data_manifest.json` 包含：管线版本、参数、各阶段状态/错误、场景清单、输入输出路径、文件大小和 SHA256、云掩膜/有效像元统计、网格和限制说明。

## 6. 测试

```powershell
python -X utf8 -m pytest tests/test_data_pipeline.py -q
```

当前测试使用合成 Sentinel-2-like 场景，覆盖：

- `search_stac_scenes` 的排序和数量限制（通过 monkeypatch 模拟 STAC 返回）；
- 本地路径、`file://` 和本地 HTTP 服务的资产下载；
- SCL 20m 云掩膜重采样到 10m 网格；
- 多景 median 拼接忽略云掩膜 NoData；
- 县域裁剪的 CRS 转换（WGS84 边界 → UTM 栅格）；
- 完整六步管线的 `data_manifest.json` 和失败阶段记录；
- CDSE `s3://` 资产自动选择 HTTPS alternate 以及 401/403 认证错误提示；
- Agent 工具注册（需要安装 `langchain-tavily` 等 Agent 依赖时执行）。

## 7. 当前限制与后续

当前 v1 完成了第一块的**可运行基础管线**，但仍需注意：

1. 只支持 Sentinel-2 L2A，HLS Fmask 与多传感器统一接入尚未实现；
2. 云掩膜只基于 SCL，未做云边缘膨胀、时间插值或正式大气/BRDF 校正；
3. 大范围县域可能需要分块/窗口化处理，当前实现以单机内存处理为主；
4. 拼接结果是数据准备产品，不是作物分类图或正式面积统计；
5. 后续第二块“大类 → 植被细分 → 农作物精细分类”和第三块“棉花叶片氮/生物量/叶片水分表型反演”将在本数据管线输出基础上继续建设。