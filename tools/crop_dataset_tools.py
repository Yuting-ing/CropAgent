
from typing import Any

import httpx
from langchain_core.tools import tool

HUGGINGFACE_API = "https://huggingface.co/api/datasets"

# 当前项目使用的模型
MODEL_DATASET_KEYWORDS = [
    "multi-temporal-crop-classification",
    "crop classification",
    "agriculture",
    "Prithvi",
]

@tool
def crop_dataset_search_tool(
    task: str = "寻找适用于 Prithvi 多时相作物分类模型的数据集",
    max_results: int = 10,
) -> dict[str, Any]:
    """
    搜索公开的农业遥感分类数据集。

    优先搜索 Hugging Face 数据集平台。

    注意：
    搜索结果只代表发现了候选数据集，
    不代表已经通过模型输入验证。
    """

    results = []

    try:
        with httpx.Client(
            timeout=30,
            trust_env=False,
            follow_redirects=True,
        ) as client:

            # 首先搜索与当前模型直接相关的数据集
            for keyword in MODEL_DATASET_KEYWORDS:
                response = client.get(
                    HUGGINGFACE_API,
                    params={
                        "search": keyword,
                        "limit": max_results,
                        "full": "false",
                    },
                )

                response.raise_for_status()

                datasets = response.json()

                for dataset in datasets:
                    dataset_id = dataset.get("id")

                    if not dataset_id:
                        continue

                    if any(
                        item["dataset_id"] == dataset_id
                        for item in results
                    ):
                        continue

                    results.append({
                        "dataset_id": dataset_id,
                        "name": dataset_id.split("/")[-1],
                        "url": (
                            "https://huggingface.co/datasets/"
                            + dataset_id
                        ),
                        "source": "Hugging Face",
                        "verified_for_model": False,
                        "verification_status": "待验证",
                    })

                    if len(results) >= max_results:
                        break

                if len(results) >= max_results:
                    break

        return {
            "status": "success",
            "task": task,
            "total": len(results),
            "results": results,
            "notice": (
                "检索结果尚未经过文件级验证，"
                "不能直接认定符合 Prithvi 输入要求。"
            ),
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "results": results,
        }
