
import requests
from shapely.geometry import shape, box

# Copernicus STAC 专用直连 Session，不读取系统代理配置
CDSE_SESSION = requests.Session()
CDSE_SESSION.trust_env = False

STAC_SEARCH_URL = "https://stac.dataspace.copernicus.eu/v1/search"
SENTINEL2_SELECTED_ASSETS = (
    "B02_10m", "B03_10m", "B04_10m", "B08_10m",
    "B11_20m", "B12_20m", "SCL_20m", "TCI_10m",
)


def search_satellite_images(
    bbox: list = None,
    aoi_geojson: dict = None,
    start_date: str = None,
    end_date: str = None,
    cloud_cover: int = 30,
    max_results: int = 5
) -> dict:
    """
    检索 Copernicus Data Space 中的 Sentinel-2 L2A 影像。

    bbox: [min_lon, min_lat, max_lon, max_lat]
    aoi_geojson: GeoJSON 几何对象
    start_date/end_date: 日期，格式 YYYY-MM-DD
    cloud_cover: 最大云量百分比
    max_results: 最终最大返回数量

    当提供 aoi_geojson 时：
    1. 计算 AOI 外接矩形并检索候选影像。
    2. 使用原始 AOI 几何进行空间相交筛选。
    """

    if bbox is None and aoi_geojson is None:
        return {
            "status": "skipped",
            "message": "缺少研究区域的 bbox 或 GeoJSON。",
            "products": []
        }

    if bbox is not None and len(bbox) != 4:
        return {
            "status": "error",
            "message": "bbox 必须包含四个数值。",
            "products": []
        }

    if max_results <= 0:
        return {
            "status": "error",
            "message": "max_results 必须大于 0。",
            "products": []
        }

    # 是否需要使用行政区真实边界进行二次筛选
    use_aoi_filter = bbox is None and aoi_geojson is not None

    try:
        aoi_shape = None

        if use_aoi_filter:
            aoi_shape = shape(aoi_geojson)

            if aoi_shape.is_empty or not aoi_shape.is_valid:
                return {
                    "status": "error",
                    "message": "输入的行政区 GeoJSON 为空或几何无效。",
                    "products": []
                }

            # 使用行政区外接矩形作为 STAC 检索范围
            search_bbox = list(aoi_shape.bounds)

        else:
            search_bbox = bbox

        # AOI 检索时适当扩大候选数量，
        # 避免矩形外的影像占据前几条结果。
        candidate_limit = (
            max(max_results * 5, 20)
            if use_aoi_filter
            else max_results
        )

        payload = {
            "collections": ["sentinel-2-l2a"],
            "bbox": search_bbox,
            "limit": candidate_limit,
            "query": {
                "eo:cloud_cover": {
                    "lte": cloud_cover
                }
            }
        }

        if start_date and end_date:
            payload["datetime"] = (
                f"{start_date}T00:00:00Z/"
                f"{end_date}T23:59:59Z"
            )

        products = []
        seen_ids = set()
        request_url = STAC_SEARCH_URL
        request_method = "POST"
        request_payload = payload
        pages_fetched = 0
        has_more = False

        # 分页检索，直到获得足够的有效影像或没有下一页
        for _ in range(10):

            if request_method == "POST":
                response = CDSE_SESSION.post(
                    request_url,
                    json=request_payload,
                    timeout=60
                )
            elif request_method == "GET":
                response = CDSE_SESSION.get(
                    request_url,
                    timeout=60
                )
            else:
                raise ValueError(
                    f"不支持的分页请求方式：{request_method}"
                )

            response.raise_for_status()

            # 检查响应类型，避免 HTML 拒绝页面被当作 JSON 解析
            content_type = response.headers.get(
                "Content-Type", ""
            ).lower()

            if "json" not in content_type:
                raise ValueError(
                    f"STAC 返回了非 JSON 响应："
                    f"Content-Type={content_type}；"
                    f"响应内容={response.text[:500]}"
                )

            data = response.json()
            pages_fetched += 1

            for item in data.get("features", []):
                item_id = item.get("id")

                if not item_id or item_id in seen_ids:
                    continue

                seen_ids.add(item_id)

                # 行政区模式下，使用原始 AOI 边界筛选
                item_geometry = item.get("geometry")

                if use_aoi_filter:
                    if not item_geometry:
                        continue

                    image_shape = shape(item_geometry)

                    if not aoi_shape.intersects(image_shape):
                        continue

                    # 计算影像覆盖范围落在 AOI 内的面积比例
                    intersection = aoi_shape.intersection(
                        image_shape
                    )

                    intersection_ratio = (
                        intersection.area / image_shape.area * 100
                        if image_shape.area > 0
                        else 0
                    )

                else:
                    intersection_ratio = None

                properties = item.get("properties", {})
                assets = item.get("assets", {})

                selected_assets = {
                    name: asset
                    for name, asset in assets.items()
                    if name in SENTINEL2_SELECTED_ASSETS
                }
                product = {
                    "id": item_id,
                    "datetime": properties.get("datetime"),
                    "cloud_cover": properties.get(
                        "eo:cloud_cover"
                    ),
                    "geometry": item_geometry,
                    "assets": {
                        name: asset.get("href")
                        for name, asset in selected_assets.items()
                    },
                    "asset_metadata": {
                        name: {
                            "href": asset.get("href"),
                            "alternate_https": (
                                (asset.get("alternate") or {}).get("https") or {}
                            ).get("href"),
                            "type": asset.get("type"),
                            "title": asset.get("title"),
                            "file_size": asset.get("file:size"),
                            "file_checksum": asset.get("file:checksum"),
                            "auth_refs": asset.get("auth:refs") or [],
                        }
                        for name, asset in selected_assets.items()
                    }
                }

                if use_aoi_filter:
                    product["aoi_intersection_ratio"] = round(
                        intersection_ratio, 2
                    )

                products.append(product)

                if len(products) >= max_results:
                    break

            if len(products) >= max_results:
                has_more = True
                break

            # 获取下一页
            next_link = next(
                (
                    link for link in data.get("links", [])
                    if link.get("rel") == "next"
                ),
                None
            )

            if next_link is None:
                has_more = False
                break

            has_more = True
            request_url = next_link.get(
                "href", STAC_SEARCH_URL
            )
            request_method = next_link.get(
                "method", "GET"
            ).upper()

            request_payload = (
                next_link.get("body", {})
                if request_method == "POST"
                else None
            )

        return {
            "status": "success",
            "count": len(products),
            "pages_fetched": pages_fetched,
            "has_more": has_more,
            "spatial_filter": (
                "行政区真实边界相交筛选"
                if use_aoi_filter
                else "bbox"
            ),
            "products": products
        }

    except requests.RequestException as e:
        return {
            "status": "error",
            "message": f"Sentinel-2 网络请求失败：{str(e)}",
            "products": []
        }

    except Exception as e:
        return {
            "status": "error",
            "message": f"Sentinel-2 检索或空间筛选失败：{str(e)}",
            "products": []
        }


HLS_STAC_SEARCH_URL = (
    "https://cmr.earthdata.nasa.gov/stac/LPCLOUD/search"
)


def search_hls_images(
    bbox: list = None,
    start_date: str = None,
    end_date: str = None,
    max_results: int = 100,
    max_pages: int = 10
) -> dict:
    """
    Search NASA HLS S30 v2.0 imagery with pagination.
    """

    if bbox is None or len(bbox) != 4:
        return {
            "status": "error",
            "message": "A valid bbox is required.",
            "products": []
        }

    if not (
        -180 <= bbox[0] <= 180
        and -180 <= bbox[2] <= 180
        and -90 <= bbox[1] <= 90
        and -90 <= bbox[3] <= 90
        and bbox[0] < bbox[2]
        and bbox[1] < bbox[3]
    ):
        return {
            "status": "error",
            "message": "Invalid bbox coordinates.",
            "products": []
        }

    payload = {
        "collections": ["HLSS30_2.0"],
        "bbox": bbox,
        "limit": max_results
    }

    if start_date and end_date:
        payload["datetime"] = (
            f"{start_date}T00:00:00Z/"
            f"{end_date}T23:59:59Z"
        )

    required_assets = [
        "B02", "B03", "B04",
        "B8A", "B11", "B12", "Fmask"
    ]

    products = []
    seen_ids = set()

    try:
        request_method = "POST"
        request_url = HLS_STAC_SEARCH_URL
        request_payload = payload
        next_link = None
        pages_fetched = 0

        for page in range(max_pages):

            if request_method == "POST":
                response = requests.post(
                    request_url,
                    json=request_payload,
                    timeout=60
                )
            elif request_method == "GET":
                response = requests.get(
                    request_url,
                    timeout=60
                )
            else:
                raise ValueError(
                    f"Unsupported pagination method: {request_method}"
                )

            response.raise_for_status()
            data = response.json()
            pages_fetched += 1

            for item in data.get("features", []):
                item_id = item.get("id")

                if not item_id or item_id in seen_ids:
                    continue

                seen_ids.add(item_id)

                properties = item.get("properties", {})
                assets = item.get("assets", {})

                products.append({
                    "id": item_id,
                    "collection": item.get("collection"),
                    "datetime": properties.get("datetime"),
                    "cloud_cover": properties.get("eo:cloud_cover"),
                    "geometry": item.get("geometry"),
                    "assets": {
                        name: assets[name].get("href")
                        for name in required_assets
                        if name in assets
                    },
                    "missing_assets": [
                        name for name in required_assets
                        if name not in assets
                    ]
                })

            next_link = next(
                (
                    link for link in data.get("links", [])
                    if link.get("rel") == "next"
                ),
                None
            )

            if next_link is None:
                break

            request_url = next_link.get("href")
            request_method = next_link.get(
                "method", "GET"
            ).upper()

            if request_method == "POST":
                request_payload = next_link.get("body", {})
            else:
                request_payload = None

        return {
            "status": "success",
            "count": len(products),
            "pages_fetched": pages_fetched,
            "has_more": next_link is not None,
            "products": products
        }

    except requests.RequestException as e:
        return {
            "status": "error",
            "message": str(e),
            "products": products
        }

    except (ValueError, KeyError, TypeError) as e:
        return {
            "status": "error",
            "message": f"Invalid STAC response: {e}",
            "products": products
        }
