
from langchain_tavily import TavilySearch


def search_web(query: str, max_results: int = 5) -> dict:
    """
    使用 Tavily 搜索网页资料。

    参数：
        query: 搜索关键词或自然语言问题。
        max_results: 最大返回结果数量。

    返回：
        Tavily 返回的网页搜索结果。
    """

    if not query or not query.strip():
        return {
            "status": "error",
            "message": "搜索内容不能为空",
            "results": []
        }

    try:
        search_tool = TavilySearch(
            max_results=max_results
        )

        result = search_tool.invoke({
            "query": query.strip()
        })

        return {
            "status": "success",
            "query": query,
            "results": result.get("results", []),
            "answer": result.get("answer")
        }

    except Exception as e:
        return {
            "status": "error",
            "message": str(e),
            "results": []
        }
