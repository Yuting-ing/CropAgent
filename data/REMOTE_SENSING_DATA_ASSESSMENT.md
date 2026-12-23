# 遥感数据与标注数据源调研（2.1）

| 项目 | 内容 |
|---|---|
| 调研日期 | 2026-12-16 |
| 负责人 | @Yuting-ing |
| 状态 | 调研完成初版，等待范围冻结与团队确认 |
| 关联任务 | T-002（Issue #30）、Q-001（#2）、Q-002（#3）、Q-003（#4）、Q-006（#7） |
| 候选区域 | 新疆石河子—玛纳斯绿洲农业区（暂定，不是最终演示区域） |
| 候选时间窗 | 2026-06-01 ～ 2026-08-31（作物生长季） |

## 1. 结论摘要

1. 老师目前没有提供现成数据，项目需要自行检索；已实际验证 **Copernicus Data Space、AWS Earth Search、Microsoft Planetary Computer** 三个 Sentinel-2 L2A STAC 服务，均能按区域、时间和云量检索。
2. 在候选区域 `[85.95, 44.15, 86.30, 44.45]`、2026 年 6～8 月、云量 `<20%` 条件下，三个服务均返回 **42 景** Sentinel-2 L2A，其中 **22 景云量 ≤5%**。
3. 快速原型推荐以 **AWS Earth Search 的 COG GeoTIFF + HTTP Range 读取**为主：无需登录、可直接读取小块数据；正式数据核对和长期归档使用 **CDSE 官方 STAC**；Planetary Computer 作为备用和辅助数据集入口。
4. 已实际下载、解码并处理一景小样例：`S2B_45TVK_20260711_0_L2A`（2026-07-11，10m，EPSG:32645），成功计算 NDVI，农田地块清晰可见。
5. 当前项目没有老师或已有项目提供的像素级标签、地块标签或历史分类成果；目前仅 @Yuting-ing 一人，采用单人自标自核，先做 10 个 256×256 瓦片试标，再根据实际耗时估算产能和工期。

## 2. 候选区域与检索条件

- 候选区域范围：`bbox = [85.95, 44.15, 86.30, 44.45]`
- 验证点：经度 `86.10°E`，纬度 `44.35°N`
- 验证点 UTM 45N 坐标：约 `E 428268.76, N 4911141.60`（EPSG:32645）
- 时间范围：`2026-06-01T00:00:00Z/2026-08-31T23:59:59Z`
- 云量过滤：`eo:cloud_cover < 20`
- 说明：该区域和时间窗仅用于数据源可行性验证，最终演示区域、作物类别、时相和样本数量仍由阶段一评审冻结。

## 3. STAC 服务检索验证结果

### 3.1 结果汇总

| 数据入口 | STAC 地址 | 区域/时间/云量检索 | 返回景数 | 云量 ≤5% | 结果日期范围 | 获取方式 |
|---|---|---|---:|---:|---|---|
| Copernicus Data Space（官方） | `https://stac.dataspace.copernicus.eu/v1` | 支持，CDSE 使用 CQL2 `filter` | 42 | 22 | 2026-06-06 ～ 2026-08-30 | STAC 查询可匿名；OData 下载需要 CDSE Token；S3 资产需要凭据 |
| AWS Earth Search（Element 84） | `https://earth-search.aws.element84.com/v1` | 支持，使用 STAC Query 扩展 `query.eo:cloud_cover` | 42 | 22 | 2026-06-06 ～ 2026-08-30 | COG GeoTIFF 可通过 HTTPS 直接访问；无需登录 |
| Microsoft Planetary Computer | `https://planetarycomputer.microsoft.com/api/stac/v1` | 支持，使用 STAC Query 扩展 `query.eo:cloud_cover` | 42 | 22 | 2026-06-06 ～ 2026-08-30 | COG GeoTIFF；资产需通过 SAS token 签名，无需用户登录 |

### 3.2 CDSE 官方入口

- STAC 入口：`https://stac.dataspace.copernicus.eu/v1`
- 支持 `bbox`、`datetime`、`collections=sentinel-2-l2a` 和 CQL2 云量过滤。
- 资产类型：`image/jp2`（SAFE 产品内 JPEG 2000），并提供 `SCL`、`TCI`、`thumbnail` 等资产。
- 实测未登录访问 OData 产品下载返回 `401 Token not found`；直接访问 S3 资产路径返回 `403`。因此 CDSE 查询可以匿名，但实际下载完整产品需要 Copernicus 账号/OAuth Token 或对应访问凭据。
- 适合用途：官方数据核对、最终数据归档、保留标准产品 ID 和元数据。

CDSE 云量过滤示例：

```json
{
  "collections": ["sentinel-2-l2a"],
  "bbox": [85.95, 44.15, 86.30, 44.45],
  "datetime": "2026-06-01T00:00:00Z/2026-08-31T23:59:59Z",
  "limit": 100,
  "filter-lang": "cql2-json",
  "filter": {
    "op": "<",
    "args": [{"property": "eo:cloud_cover"}, 20]
  }
}
```

### 3.3 AWS Earth Search

- STAC 入口：`https://earth-search.aws.element84.com/v1`
- 实测 `POST /search` 返回 `numberMatched = 42`。
- 云量过滤示例：`"query": {"eo:cloud_cover": {"lt": 20}}`。
- 资产为可直接读取的 Cloud Optimized GeoTIFF（COG）；对 2026-07-11 样例的 `B04.tif` 发起 HTTP Range 请求返回 `206 Partial Content`，并成功解码单个 1024×1024 瓦片。
- 适合用途：快速检索、在线预览、按需读取小块影像、阶段二算法基线原型。

Earth Search / Planetary Computer 查询示例：

```json
{
  "collections": ["sentinel-2-l2a"],
  "bbox": [85.95, 44.15, 86.30, 44.45],
  "datetime": "2026-06-01T00:00:00Z/2026-08-31T23:59:59Z",
  "limit": 100,
  "query": {"eo:cloud_cover": {"lt": 20}}
}
```

### 3.4 Microsoft Planetary Computer

- STAC 入口：`https://planetarycomputer.microsoft.com/api/stac/v1`
- 同样支持区域、时间、云量条件；实测返回 42 景、22 景云量 ≤5%。
- 资产是 Azure Blob 上的 COG GeoTIFF；`https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-2-l2a` 可匿名获取 SAS Token（实测 200），脚本需要先签名资产 URL 再下载。
- 该入口同时提供 HLS、Sentinel-1 RTC、ESA WorldCover、Impact Observatory LULC 等辅助数据集，适合作为备用和对照。

## 4. Sentinel-2 L2A 产品属性核验

以实际处理的样例 `S2B_45TVK_20260711_0_L2A` 为准：

| 属性 | 核验值 |
|---|---|
| 产品 ID | `S2B_45TVK_20260711_0_L2A` |
| 获取时间 | `2026-07-11T05:16:21.480000Z` |
| 平台/仪器 | Sentinel-2B / MSI |
| 整景云量 | `0.003119%` |
| 整景无数据像元比例 | `0%` |
| MGRS 方块 | `45TVK` |
| 坐标系 | `EPSG:32645`（WGS 84 / UTM zone 45N） |
| 像元大小 | `10m`（B04/B08 等 10m 资产） |
| 影像尺寸 | `10980 × 10980` 像元（10m 产品） |
| COG 金字塔 | 5 级：`10980 / 5490 / 2745 / 1373 / 687` |
| COG 瓦片 | `1024 × 1024`，DEFLATE 压缩，`uint16`，Nodata=0 |
| 角点/像素比例 | Tiepoint `(399960, 5000040)`，PixelScale `(10, 10)` |
| 处理基线 | `05.12`；Earth Search 标注 `boa_offset_applied = true` |
| 真彩色资产 | `TCI.tif`（10m COG GeoTIFF） |
| 授权线索 | [Sentinel Data Legal Notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice)（Earth Search 元数据中的旧 `sentinel.esa.int` 链接当前无法解析，已按 CDSE 官方条款页更正） |

### 波段与分辨率

根据 Earth Search / Planetary Computer 的 L2A 资产清单：

| 分辨率 | 主要波段/资产 |
|---|---|
| 10m | B02（蓝）、B03（绿）、B04（红）、B08（近红外）；TCI 真彩色 |
| 20m | B05/B06/B07（红边）、B8A（窄近红外）、B11/B12（短波红外）、SCL（场景分类） |
| 60m | B01（海岸气溶胶）、B09（水汽）及部分大气校正辅助产品 |
| 其他 | AOT、WVP、SCL、thumbnail、metadata；具体资产以所选 STAC Item 为准 |

注意：

- Sentinel-2 L2A 在不同镜像中的文件封装不同：CDSE 为 SAFE + JPEG 2000；Earth Search / Planetary Computer 为 COG GeoTIFF。本项目算法入口应统一使用 COG 或显式做格式转换。
- 不同 MGRS 方块可能使用不同 UTM 带；本样例位于 `EPSG:32645`，不能假设所有新疆影像都在同一投影。
- 整景 `eo:cloud_cover` 不能代替候选区域检查。实测同区域 2026-08-30 某景整景云量为 `0%`，但整景无数据像元比例约 `55.67%`；最终选景必须同时检查 AOI 的 SCL、云/阴影和 Nodata。
- 示例使用 `boa_offset_applied = true` 的 Earth Search 资产；若切换到其他镜像，必须核对处理基线和 `BOA_ADD_OFFSET` 是否已应用，避免反射率量纲不一致。

## 5. 实际下载与处理样例

### 5.1 样例结果

- 选用产品：`S2B_45TVK_20260711_0_L2A`
- AOI 点：`86.10°E, 44.35°N` → 10m 影像像素约 `(col=2830, row=8889)` → COG 瓦片 `(tile_row=8, tile_col=2)`，段索引 90。
- `B04.tif` 整文件约 `234,192,117` 字节；`B08.tif` 整文件约 `240,490,953` 字节；未下载整文件，仅通过 HTTP Range 读取文件头和目标瓦片。
- 实测下载 `B04` 瓦片 `1,568,213` 字节、`B08` 瓦片 `1,633,875` 字节并成功解码。
- `B04` 瓦片统计：最小值 `0`、最大值 `9575`、均值 `1098.98`，非零像元 `1,048,575 / 1,048,576`。
- `B08` 瓦片统计：最小值 `1`、最大值 `9531`、均值 `3760.98`。
- 计算 NDVI：有效像元 `1,048,575`，均值 `0.4939`，P10/P50/P90 分别为 `0.0246 / 0.5105 / 0.9083`。
- 已保存本地验证产物（`data/samples/` 被 `.gitignore` 排除，不提交原始大文件）：
  - `S2B_45TVK_20260711_0_L2A_shihezi_r8c2_10m.npz`（7,163,982 字节）
  - `S2B_45TVK_20260711_0_L2A_shihezi_ndvi.png`（1,169,458 字节）

### 5.2 文档预览

![2026-07-11 真彩色预览](./assets/S2B_45TVK_20260711_0_L2A_truecolor_preview.jpg)

*图 1：Sentinel-2 L2A 真彩色预览（整景缩略图，343×343）。*

![2026-07-11 石河子—玛纳斯候选区 NDVI](./assets/S2B_45TVK_20260711_0_L2A_shihezi_ndvi_preview.jpg)

*图 2：AOI 所在 1024×1024 像元 COG 瓦片的 NDVI 可视化，可见规则农田地块、道路/居民区和低植被地表。部分红色/低 NDVI 区域为裸地、建成区或低植被；具体作物类别尚需标注确认。*

数据来源说明：Sentinel-2 L2A 来自 Copernicus Sentinel 数据，经 AWS Earth Search 获取并本地处理；仅用于项目内部调研与可行性验证，引用时请遵守 Sentinel Data Legal Notice。

## 6. 其他可靠影像与辅助数据源

| 数据源 | 类型 | 本项目用途 | 当前验证/接入说明 |
|---|---|---|---|
| Copernicus Browser | CDSE 官方网页浏览与下载 | 人工目视检查、挑选候选日期 | 当前环境可访问；与 CDSE 官方目录使用同一套 Sentinel 数据 |
| NASA Earthdata / LP DAAC HLS v2 | Landsat + Sentinel-2 协调地表反射率，30m，2～3 天重访 | 补云、延长时间序列、跨传感器对照 | Planetary Computer 中 `hls2-s30` 对候选区返回 2026-08-30 等影像；NASA Earthdata Search 可访问，直接下载需 Earthdata 账号 |
| Sentinel-1 RTC | C 波段 SAR，全天候 | 多云季节补充观测、结构/物候辅助 | Planetary Computer `sentinel-1-rtc` 对候选区返回 2026-08-23、2026-08-30 等影像；不单独承担作物类型识别 |
| Google Earth Engine | 云端遥感计算平台（Sentinel-2 SR Harmonized、Landsat、Dynamic World 等） | 大范围/长时间序列分析、云掩膜和指数计算 | 需要 Google 账号和 Cloud Project；当前环境访问超时，作为备选，不作为当前自动化主链路 |
| USGS EarthExplorer / M2M | Landsat 8/9 Collection 2 L2 等 | Landsat 对照、历史数据 | 当前环境访问超时；需先确认网络与账号，再决定是否纳入 |
| Sentinel Hub | 商业/限额 Process API 与 Catalog API | 按需裁剪、快速出图和可视化服务 | 有免费额度/教育方案时可用；不适合作为无约束科研下载主入口 |
| 中国资源卫星应用中心、ChinaGEOSS、国家/自治区数据中心 | 高分系列（GF/ZY 等）及国内专题产品 | 10m 分辨率不足时的补充、本地高分辨率数据 | 通常需要注册、申请和授权；具体可用数据集与授权需后续核实 |
| PlanetScope、SPOT/Pleiades、吉林一号等 | 商业高分辨率光学影像 | 小田块精细标注、演示增强 | 需预算和许可；不作为首版默认数据源 |

### 辅助土地覆盖/耕地产品

已在 Planetary Computer 对候选区域验证可检索：

- **ESA WorldCover 10m**：2020/2021 年全球产品，CC-BY-4.0；候选区可检索到 `ESA_WorldCover_10m_2020/2021_v..._N42E084`。可提供耕地/非耕地掩膜，但不是作物类型标签。
- **Impact Observatory 10m Annual LULC v2**：2017～2023 年全球 9 类土地覆盖，CC-BY-4.0；候选区可检索到 `45T-2021/2022/2023`。可辅助划分耕地范围，不是像素级作物类型标注。
- **CLMS Crop Types（欧洲）** 和 **USDA CDL（美国）** 是区域性作物类型产品，不能直接覆盖新疆；仅可作为分类体系、标注流程和模型方法参考。
- 本轮在当前可访问的公开目录中**尚未找到可直接用于新疆的现成像素级作物类型标签产品**。如果后续通过论文配套数据、国家数据中心或合作单位找到候选标签，应单独核验区域、年份、类别体系和授权后再使用。

## 7. 标注现状与初步方案

### 7.1 现状确认

- 老师目前未提供数据，也未提供像素级标签、地块标签或历史分类成果。
- 项目仓库当前没有可用标注数据；阶段一不能假设已有训练标签。
- 现有可行路线：自行组织小规模标注，或后续寻找可授权的合作数据；公开土地覆盖产品只能作为弱监督/辅助掩膜，不能直接当作物类型真值。

### 7.2 当前单人标注方案

截至 2026-12-17，本项目实际只有 `@Yuting-ing` 一人参与，因此采用“单人自标自核、小样本优先、先跑通简易网页版”的缩减方案：

1. **标注与复核**：当前由 `@Yuting-ing` 同时承担标注和自检，暂无独立第二复核人；演示报告中需明确该限制。
2. **首版类别（暂定）**：`0=背景/其他`、`1=棉花`、`2=玉米`、`255=忽略/不确定`。开始标注前需确认当地主栽作物，必要时调整类别。
3. **试标规模**：先选 10 个 `256×256` 像元（10m 下约 2.56km×2.56km）的瓦片，标注并记录每块耗时。
4. **产能和工期**：完成试标后按“平均每块耗时 × 计划瓦片数 ÷ 每日可投入时间”估算，不在试标前编造工期。
5. **详细方案**：见 [单人最小标注方案](../05-annotation/SOLO_MINIMAL_ANNOTATION_PLAN.md)。

## 8. 推荐方案与下一步

### 8.1 推荐数据链路

1. **快速检索与原型**：优先使用 AWS Earth Search STAC + COG HTTP Range；当前已验证无登录可读取 Sentinel-2 L2A 10m 数据。
2. **官方核对与最终归档**：使用 CDSE 官方 STAC 核对产品 ID、处理基线、元数据和许可；下载完整产品前准备 CDSE 账号/OAuth Token。
3. **备用与辅助**：使用 Microsoft Planetary Computer 作为第二数据入口，并用于 HLS、Sentinel-1 RTC、WorldCover、LULC 等辅助数据。
4. **先做 AOI 级质检**：每景必须检查 AOI 内 SCL、云/阴影、Nodata 和时间序列，不能只按整景云量筛选。

### 8.2 仍需确认或冻结的事项

- [ ] 最终演示区域和备用区域（当前仅验证石河子—玛纳斯候选区）
- [ ] 首版作物类别（单人阶段建议先做 2 类作物 + 背景/忽略；候选：棉花、玉米，需确认）
- [ ] 单时相还是多时相，以及首版时间窗
- [ ] 首版样本数量、瓦片尺寸和训练/验证/测试划分
- [ ] 是否申请 CDSE 账号用于官方完整产品下载
- [ ] 公开标注数据或合作数据的进一步核查
- [x] 当前标注与复核临时负责人已确定：@Yuting-ing（单人自标自核）
- [ ] 10 个瓦片试标后的实际产能与工期
- [ ] 是否将 Sentinel-1 RTC / HLS 纳入首版辅助数据（当前建议先不作为主输入）

## 9. 参考入口

- Copernicus Data Space STAC：<https://stac.dataspace.copernicus.eu/v1>
- Copernicus Browser：<https://browser.dataspace.copernicus.eu/>
- AWS Earth Search：<https://earth-search.aws.element84.com/v1>
- Microsoft Planetary Computer STAC：<https://planetarycomputer.microsoft.com/api/stac/v1>
- NASA Earthdata Search：<https://search.earthdata.nasa.gov/>
- Sentinel Data Legal Notice：<https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice>
### 9.1 国内网络访问提示（2026-12-17 实测）

从中国大陆当前网络环境实测，以下入口均能正常返回：

| 入口 | 实测结果 | 浏览器打开后的形式 |
|---|---|---|
| CDSE STAC | HTTP 200，约 1.3 秒 | JSON（API 根地址，不是可视化搜索页面） |
| Copernicus Browser | HTTP 200，约 2.9 秒 | 网页界面，可人工浏览和筛选 |
| AWS Earth Search | HTTP 200，约 2.1 秒 | JSON（API 根地址） |
| Microsoft Planetary Computer STAC | HTTP 200，约 1.4 秒 | JSON（API 根地址） |
| NASA Earthdata Search | HTTP 200，约 5.4 秒 | 网页界面，可能较慢且下载需账号 |
| Sentinel Data Legal Notice（更正后） | HTTP 200，PDF | PDF 文件 |

说明：

- 浏览器品牌本身不影响访问，主要取决于当前网络的 DNS、跨境线路和学校/单位网络策略；不同宽带、校园网或手机热点下速度可能不同。
- 三个 STAC 根地址在浏览器里显示 JSON 是正常现象，它们是给程序或 Postman/STAC 客户端调用的 API 入口；人工看图优先打开 Copernicus Browser。
- Earth Search 元数据中的旧 `sentinel.esa.int` 法律声明链接当前无法解析，因此本文已改用 CDSE 官方条款页引用的 `sentinels.copernicus.eu` 地址。
- 如果某个入口打不开，优先切换 Earth Search / Planetary Computer 作为镜像入口，或更换网络环境后重试。
