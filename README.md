# CropAgent

**An AI Agent for Remote Sensing Crop Classification**

CropAgent 是一个面向农业遥感场景的智能体系统，集成大语言模型、LangGraph Agent 工作流与 Prithvi 多时相遥感分类模型，支持遥感知识问答、遥感数据检索、影像上传及农作物语义分类。

项目采用前后端分离架构，旨在探索大语言模型与专业遥感算法工具的结合方式，为农业遥感数据分析提供交互式应用入口。

## 1. 项目功能

### 已实现功能

- **遥感知识问答**：调用专业知识问答工具，辅助回答遥感领域问题。
- **遥感数据检索**：支持网络资料检索及卫星遥感数据检索。
- **智能体工具调度**：基于 LangGraph 和 DeepSeek，支持 Agent 自主选择工具、连续调用工具并整合结果。
- **遥感影像上传**：支持 GeoTIFF 影像上传及基础格式检查。
- **多时相影像处理**：支持多时相遥感数据检查和模型输入数据组织。
- **农作物语义分类**：集成 Prithvi 多时相作物分类模型，生成分类 GeoTIFF。
- **分类结果可视化**：前端展示分类地图、类别图例及像元统计信息。
- **会话记忆**：使用 SQLite 保存 Agent 会话状态。

## 2. 系统架构

```text
                 User
                  |
                  v
          React Frontend
                  |
                  v
           FastAPI Backend
                  |
          +-------+-------+
          |               |
          v               v
      LangGraph       Upload / Result
        Agent           APIs
          |
          v
      DeepSeek LLM
          |
          v
     Tool Selection
          |
    +-----+------------------+
    |            |           |
    v            v           v
 Remote       Remote      Crop
 Sensing      Sensing     Dataset
 Search       QA          Search
    |            |           |
    +------------+-----------+
                 |
                 v
         Crop Classification
                 |
                 v
          Prithvi Service
                 |
                 v
       Classification GeoTIFF
                 |
                 v
          Result Visualization
```

系统主要由以下部分组成：

| 模块 | 技术 | 主要职责 |
|---|---|---|
| 前端 | React、Vite、Leaflet | 用户交互、影像上传、地图展示 |
| 主后端 | FastAPI | API 接口、文件管理、请求转发 |
| Agent | LangGraph、LangChain | 工具注册、任务调度、结果整合 |
| 大语言模型 | DeepSeek | 自然语言理解与工具调用 |
| 遥感算法服务 | PyTorch、MMSegmentation | Prithvi 模型推理 |
| 地理数据处理 | Rasterio、NumPy | GeoTIFF 读取、处理和统计 |
| 会话管理 | SQLite | 会话状态持久化 |

## 3. 技术栈

- Python
- PyTorch
- LangChain
- LangGraph
- FastAPI
- React
- Vite
- Leaflet
- Rasterio
- NumPy
- SQLite
- DeepSeek API
- Prithvi-EO-1.0-100M

## 4. 项目目录

```text
CropAgent/
├── agent/                  # Agent及工具调度
│   ├── graph.py
│   └── tools.py
├── backend/                # FastAPI服务
│   ├── main.py
│   └── prithvi_service.py
├── tools/                  # 遥感算法与专业工具
│   ├── crop_segmentation_tool.py
│   ├── crop_dataset_tools.py
│   ├── raster_tools.py
│   ├── data_tools.py
│   ├── stack_tools.py
│   └── search_services/
├── frontend/               # React前端
│   ├── src/
│   ├── package.json
│   └── package-lock.json
├── tests/                  # 测试脚本
├── data/                   # 本地数据目录（不上传原始数据）
├── models/                 # 模型权重目录（不上传权重）
├── uploads/                # 用户上传文件
├── outputs/                # 模型输出结果
├── main.py
├── requirements.txt
└── README.md
```

## 5. 环境要求

建议使用 Windows 10/11 或 Linux。

- Python 3.10：Prithvi 模型服务环境
- Python 3.11：主项目及 Agent 环境
- Node.js 和 npm：前端运行环境
- DeepSeek API Key
- Prithvi 模型权重文件

注意：模型服务与主项目使用独立 Python 环境，以避免旧版 PyTorch、MMCV 等依赖与主项目依赖发生冲突。

## 6. 安装与配置

### 6.1 获取项目

```bash
git clone https://github.com/YOUR_USERNAME/CropAgent.git
cd CropAgent
```

将 `YOUR_USERNAME` 替换为实际 GitHub 用户名。

### 6.2 创建主项目环境

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

如果系统无法通过 `py -3.11` 找到 Python 3.11，请使用本机 Python 3.11 的实际安装路径创建环境。

### 6.3 创建模型服务环境

```powershell
py -3.10 -m venv .venv_prithvi
.\.venv_prithvi\Scripts\Activate.ps1
```

模型环境需要安装与 Prithvi 官方代码兼容的依赖，包括：

- PyTorch 1.11.0
- MMCV 1.6.2
- MMSegmentation 0.30.0
- timm 0.4.12
- Rasterio
- NumPy 1.23.5
- einops

具体安装命令应根据本机 Python 版本、CPU/GPU 环境及官方依赖要求确定。

### 6.4 获取模型权重

本项目使用：

**Prithvi-EO-1.0-100M-multi-temporal-crop-classification**

模型及公开数据集：

- [Prithvi 模型页面](https://huggingface.co/ibm-nasa-geospatial/Prithvi-EO-1.0-100M-multi-temporal-crop-classification)
- [多时相作物分类数据集](https://huggingface.co/datasets/ibm-nasa-geospatial/multi-temporal-crop-classification)

下载模型权重后，将文件放置于：

```text
models/
└── multi_temporal_crop_classification_Prithvi_100M.pth
```

模型权重不包含在 Git 仓库中，需要用户自行获取。

### 6.5 配置环境变量

在项目根目录创建 `.env` 文件：

```env
DEEPSEEK_API_KEY=your_api_key
DEEPSEEK_MODEL=deepseek-chat
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

将 `your_api_key` 替换为自己的 API Key。

**注意：`.env` 文件包含敏感信息，不要上传到 GitHub。**

## 7. 启动项目

项目需要分别启动模型服务、主后端和前端。

### 终端一：启动 Prithvi 模型服务

```powershell
cd D:\CropAgent
.\.venv_prithvi\Scripts\Activate.ps1

python -m uvicorn backend.prithvi_service:app --host 127.0.0.1 --port 8001
```

模型服务默认端口为 `8001`。

### 终端二：启动主后端

```powershell
cd D:\CropAgent
.\.venv\Scripts\Activate.ps1

python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

主后端默认端口为 `8000`。

### 终端三：启动前端

```powershell
cd D:\CropAgent\frontend

npm ci
npm run dev
```

根据 Vite 输出的地址访问前端页面，默认通常为：

```text
http://localhost:5173
```

## 8. 核心 API

| 接口 | 方法 | 功能 |
|---|---|---|
| `/api/chat` | POST | Agent 对话及工具调度 |
| `/api/upload` | POST | 上传遥感影像 |
| `/api/segment` | POST | 执行作物分类 |
| `/api/results` | GET | 获取分类结果列表 |
| `/api/results/{filename}` | GET | 下载分类 GeoTIFF |
| `/api/results/{filename}/preview` | GET | 获取分类预览及统计信息 |
| `/health` | GET | 模型服务健康检查 |
| `/predict` | POST | 调用 Prithvi 模型推理 |

主后端接口文档可通过以下地址访问：

```text
http://127.0.0.1:8000/docs
```

模型服务接口文档：

```text
http://127.0.0.1:8001/docs
```

## 9. 模型能力与当前限制

本项目采用 Prithvi 多时相作物分类模型。模型输出 13 类地物语义分类结果，类别包括：

- Natural Vegetation
- Forest
- Corn
- Soybeans
- Wetlands
- Developed/Barren
- Open Water
- Winter Wheat
- Alfalfa
- Fallow/Idle Cropland
- Cotton
- Sorghum
- Other

需要明确以下限制：

1. 模型执行的是像元级语义分类，不是田块实例分割，也不直接提取独立田块边界。
2. 分类结果依赖输入影像的波段顺序、时间维度、空间分辨率和归一化方式。
3. 当前系统已经完成特定 HLS 多时相影像的推理测试，但模型在新疆区域的分类精度尚未通过独立地面样本验证。
4. 模型官方验证集指标不能直接代表新疆区域的实际分类精度。
5. 当前 Agent 已验证工具选择、并行调用和连续调用能力，但完整的遥感业务任务自主调度仍需进一步测试。
6. 数据集搜索工具目前提供候选数据集检索，检索结果不能直接视为已经通过模型输入兼容性验证。

## 10. 后续开发计划

- 完善公开农业遥感数据集检索与自动验证能力。
- 优化多时相遥感影像预处理流程。
- 完善 Agent 对复杂遥感任务的自主规划和工具调度。
- 增强分类结果的可视化与统计分析能力。
- 引入地面样本，开展区域分类精度评估。
- 探索作物分类结果与农业统计分析的结合。

## 11. License

本项目代码的许可证及第三方模型、数据集、行政区边界数据的使用和再分发条件需要分别确认。

在确认相关许可之前，不应将第三方模型权重或受限制的数据文件重新分发。

---

**CropAgent — AI Agent for Remote Sensing Applications**