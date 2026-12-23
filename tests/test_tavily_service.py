
from tools.search_services.tavily_service import search_web
from dotenv import load_dotenv

load_dotenv()
result = search_web(
    query="新疆农业",
    max_results=3
)

print(result)
