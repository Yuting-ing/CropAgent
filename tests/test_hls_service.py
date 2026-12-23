
from tools.search_services.stac_service import search_hls_images

result = search_hls_images(
    bbox=[75, 37, 79, 40.5],
    start_date="2024-05-01",
    end_date="2024-09-30",
    max_results=100
)

print("检索状态：", result["status"])
print("检索数量：", result.get("count", 0))

for product in result.get("products", []):
    print(
        product["id"],
        "| 日期：", product["datetime"],
        "| 云量：", product["cloud_cover"]
    )

if result["status"] == "error":
    print("错误信息：", result["message"])
