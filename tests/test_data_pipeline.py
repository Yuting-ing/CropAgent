import functools
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform_geom
from shapely.geometry import box, mapping

from tools.data_pipeline import run_data_pipeline, search_stac_scenes
from tools.data_pipeline.clip import clip_raster_to_boundary
from tools.data_pipeline.download import download_asset, resolve_asset_source
from tools.data_pipeline.errors import DataPipelineError
from tools.data_pipeline.preprocess import DEFAULT_BANDS


CRS = "EPSG:32644"
TRANSFORM_10 = from_origin(500000, 4300300, 10, 10)
TRANSFORM_20 = from_origin(500000, 4300300, 20, 20)


def write_raster(path, data, transform, crs=CRS):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    array = np.asarray(data)
    if array.ndim == 2:
        array = array[np.newaxis, ...]
    count, height, width = array.shape
    profile = {
        "driver": "GTiff",
        "height": height,
        "width": width,
        "count": count,
        "dtype": str(array.dtype),
        "crs": crs,
        "transform": transform,
        "compress": "deflate",
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(array)
    return path


def make_scene_set(tmp_path):
    source_root = Path(tmp_path) / "source_assets"
    scenes = []
    scenes_spec = [
        ("S2_TEST_A", "2026-07-11T05:16:21Z", 10.0, {"B02": 100, "B03": 200, "B04": 300, "B08": 1000}, "cloud_left"),
        ("S2_TEST_B", "2026-07-21T05:16:21Z", 15.0, {"B02": 200, "B03": 400, "B04": 600, "B08": 2000}, "cloud_right"),
    ]

    for index, (scene_id, timestamp, cloud_cover, values, cloud_pattern) in enumerate(scenes_spec):
        scene_dir = source_root / scene_id
        assets = {}
        for band in DEFAULT_BANDS:
            raster_path = write_raster(
                scene_dir / (band + ".tif"),
                np.full((30, 30), values[band], dtype=np.uint16),
                TRANSFORM_10,
            )
            asset_key = band + "_10m"
            assets[asset_key] = raster_path.as_uri() if index == 0 else str(raster_path)

        scl = np.full((15, 15), 4, dtype=np.uint8)
        if cloud_pattern == "cloud_left":
            scl[:, 0:5] = 9
        else:
            scl[:, 10:15] = 8
        scl_path = write_raster(scene_dir / "SCL.tif", scl, TRANSFORM_20)
        assets["SCL_20m"] = scl_path.as_uri() if index == 0 else str(scl_path)

        scenes.append({
            "id": scene_id,
            "datetime": timestamp,
            "cloud_cover": cloud_cover,
            "assets": assets,
        })

    boundary_utm_geometry = mapping(box(500050, 4300050, 500250, 4300250))
    boundary_utm = {
        "type": "Feature",
        "properties": {"name": "test_county"},
        "geometry": boundary_utm_geometry,
    }
    boundary_wgs84 = {
        "type": "Feature",
        "properties": {"name": "test_county"},
        "geometry": transform_geom(CRS, "EPSG:4326", boundary_utm_geometry),
    }
    return scenes, boundary_utm, boundary_wgs84


def read_manifest(output_dir):
    return json.loads((Path(output_dir) / "data_manifest.json").read_text(encoding="utf-8"))


def test_full_pipeline_synthetic_scenes(tmp_path):
    scenes, boundary, _ = make_scene_set(tmp_path)
    output_dir = tmp_path / "pipeline_out"
    result = run_data_pipeline(
        scenes=scenes,
        output_dir=str(output_dir),
        bands=list(DEFAULT_BANDS),
        scl_band="SCL",
        boundary_source=boundary,
        boundary_crs=CRS,
        mosaic_method="median",
    )

    assert result["status"] == "success", result
    manifest = read_manifest(output_dir)
    assert manifest["status"] == "success"
    assert manifest["parameters"]["provided_scenes"] is True
    assert manifest["stages"]["search"]["scene_count"] == 2
    assert manifest["stages"]["download"]["scene_count"] == 2
    assert manifest["stages"]["preprocess"]["scene_count"] == 2
    assert manifest["stages"]["mosaic"]["valid_pixels"] == 900
    assert manifest["stages"]["clip"]["valid_pixels"] == 400

    mosaic_record = manifest["outputs"]["mosaic"]
    mosaic_path = output_dir / mosaic_record["path"]
    with rasterio.open(mosaic_path) as src:
        mosaic = src.read()
        assert src.crs.to_string() == CRS
    assert mosaic.shape == (4, 30, 30)
    assert float(mosaic[0, 0, 0]) == 200.0
    assert float(mosaic[0, 0, 15]) == 150.0
    assert float(mosaic[0, 0, 25]) == 100.0

    clip_record = manifest["outputs"]["county_clip"]
    clip_path = output_dir / clip_record["path"]
    with rasterio.open(clip_path) as src:
        clipped = src.read()
        assert src.crs.to_string() == CRS
    assert clipped.shape == (4, 20, 20)
    assert float(clipped[0, 0, 0]) == 200.0
    assert float(clipped[0, 0, 10]) == 150.0
    assert float(clipped[0, 0, 19]) == 100.0

    preprocessed_a = output_dir / "preprocessed" / "S2_TEST_A" / "preprocessed.tif"
    cloud_mask_a = output_dir / "preprocessed" / "S2_TEST_A" / "cloud_mask.tif"
    with rasterio.open(preprocessed_a) as src:
        pre_a = src.read()
    with rasterio.open(cloud_mask_a) as src:
        mask_a = src.read(1)
    assert mask_a.shape == (30, 30)
    assert int(mask_a[0, 0]) == 1
    assert int(mask_a[0, 20]) == 0
    assert float(pre_a[0, 0, 0]) == -9999.0
    assert float(pre_a[0, 0, 20]) == 100.0

    for key in ("search_results", "download_report", "preprocess_report", "mosaic", "mosaic_report", "county_clip", "clip_report"):
        record = manifest["outputs"][key]
        assert (output_dir / record["path"]).exists(), key


def test_clip_raster_reprojects_wgs84_boundary(tmp_path):
    _, _, boundary_wgs84 = make_scene_set(tmp_path)
    raster_path = write_raster(
        tmp_path / "input.tif",
        np.full((4, 30, 30), 7.0, dtype=np.float32),
        TRANSFORM_10,
    )
    result = clip_raster_to_boundary(
        raster_path,
        tmp_path / "clipped_from_wgs84.tif",
        boundary_wgs84,
        boundary_crs="EPSG:4326",
    )
    assert result["status"] == "success"
    with rasterio.open(result["output_path"]) as src:
        data = src.read()
        assert src.crs.to_string() == CRS
    assert data.shape[1] in (20, 21)
    assert data.shape[2] in (20, 21)
    assert result["report"]["valid_pixels"] > 0


def test_download_asset_http_and_file_uri(tmp_path):
    source_dir = tmp_path / "http_source"
    source_dir.mkdir()
    source_file = source_dir / "B02.tif"
    source_file.write_bytes(b"sentinel-test-bytes" * 100)

    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(source_dir))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        http_destination = tmp_path / "http_download" / "B02.tif"
        download_asset(
            "http://127.0.0.1:%d/B02.tif" % server.server_address[1],
            http_destination,
            max_retries=0,
        )
        assert http_destination.read_bytes() == source_file.read_bytes()

        uri_destination = tmp_path / "uri_download" / "B02.tif"
        download_asset(source_file.as_uri(), uri_destination, max_retries=0)
        assert uri_destination.read_bytes() == source_file.read_bytes()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_search_stac_scenes_sorts_and_limits(monkeypatch):
    def fake_search(**kwargs):
        assert kwargs["bbox"] == [75.0, 37.0, 79.0, 40.5]
        return {
            "status": "success",
            "pages_fetched": 1,
            "products": [
                {"id": "late", "datetime": "2026-08-01T00:00:00Z", "cloud_cover": 5.0, "assets": {}},
                {"id": "early", "datetime": "2026-07-01T00:00:00Z", "cloud_cover": 20.0, "assets": {}},
            ],
        }

    monkeypatch.setattr("tools.data_pipeline.pipeline.search_satellite_images", fake_search)
    result = search_stac_scenes(
        bbox=[75.0, 37.0, 79.0, 40.5],
        start_date="2026-06-01",
        end_date="2026-09-01",
        max_results=1,
    )
    assert result["status"] == "success"
    assert result["count"] == 1
    assert result["products"][0]["id"] == "early"


def test_pipeline_without_boundary_records_error_manifest(tmp_path):
    scenes, _, _ = make_scene_set(tmp_path)
    output_dir = tmp_path / "missing_boundary_out"
    result = run_data_pipeline(
        scenes=scenes,
        output_dir=str(output_dir),
        bands=list(DEFAULT_BANDS),
        boundary_source=None,
        region=None,
    )
    assert result["status"] == "error"
    assert result["stage"] == "clip"
    manifest = read_manifest(output_dir)
    assert manifest["status"] == "error"
    assert manifest["stages"]["clip"]["status"] == "error"
    assert manifest["error"]["stage"] == "clip"


def test_agent_tool_registration_and_import():
    pytest.importorskip("langchain_tavily")
    from agent.tools import crop_tools, run_remote_sensing_data_pipeline_tool, search_stac_scenes_tool

    names = {getattr(item, "name", "") for item in crop_tools}
    assert "search_stac_scenes" in names
    assert "run_remote_sensing_data_pipeline" in names
    assert run_remote_sensing_data_pipeline_tool is not None
    assert search_stac_scenes_tool is not None


def test_cdse_s3_asset_uses_https_alternate_and_auth_hint(tmp_path):
    https_url = "https://download.dataspace.copernicus.eu/odata/v1/Products(1)/Nodes(B02.jp2)/$value"
    source, info = resolve_asset_source(
        "s3://eodata/Sentinel-2/B02.jp2",
        {"alternate_https": https_url},
    )
    assert source == https_url
    assert info["used_alternate"] == "https"

    class FakeResponse:
        status_code = 401

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeSession:
        def get(self, *args, **kwargs):
            return FakeResponse()

    with pytest.raises(DataPipelineError) as exc_info:
        download_asset(
            https_url,
            tmp_path / "denied.jp2",
            session=FakeSession(),
            max_retries=2,
        )
    assert exc_info.value.stage == "download"
    assert "CDSE" in exc_info.value.message
    assert exc_info.value.details["status_code"] == 401
