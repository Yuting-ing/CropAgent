
from langchain_core.tools import tool

from tools.search_services.tavily_service import search_web


@tool("remote_sensing_qa_tool")
def remote_sensing_qa_tool(
    question: str,
    max_results: int = 5
) -> dict:
    """
    检索遥感领域专业知识，为专业问答提供参考资料。

    适用问题：
    1. 遥感基础理论和专业术语
    2. 卫星数据及传感器参数
    3. 遥感指数与计算方法
    4. 遥感图像预处理
    5. 农业遥感和作物分类
    6. 机器学习与深度学习遥感应用
    7. 遥感论文、算法和技术文档

    question: 用户提出的遥感专业问题。
    max_results: 最大搜索结果数量。
    """

    if not question or not question.strip():
        return {
            "status": "error",
            "message": "问题不能为空",
            "results": []
        }

    result = search_web(
        query=f"遥感专业知识 {question.strip()}",
        max_results=max_results
    )

    if result.get("status") != "success":
        return {
            "status": "error",
            "message": result.get("message", "知识检索失败"),
            "results": []
        }

    # 整理搜索结果，避免向大模型传递过多无关信息
    references = []

    for item in result.get("results", []):
        references.append({
            "title": item.get("title", ""),
            "url": item.get("url", ""),
            "content": item.get("content", "")[:3000]
        })

    return {
        "status": "success",
        "question": question,
        "answer": result.get("answer"),
        "references": references
    }
