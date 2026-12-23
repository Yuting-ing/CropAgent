from tools.search_services.stac_service import search_satellite_images

result = search_satellite_images(
    bbox=[75, 37, 79, 40.5]
)

print(result)