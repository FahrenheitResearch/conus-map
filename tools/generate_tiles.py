#!/usr/bin/env python3
"""Generate XYZ tiles from MRMS radar data."""

import os
import sys
import json
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor
import warnings

import numpy as np
import xarray as xr
import rasterio
from rasterio.warp import reproject, Resampling
from rasterio.crs import CRS
from PIL import Image
import mercantile
import cfgrib

from palette import colorize_array
from util import (
    get_latest_grib_url, download_and_decompress,
    get_conus_bounds, clean_old_timestamps,
    format_timestamp, parse_timestamp
)

warnings.filterwarnings('ignore', category=rasterio.errors.NotGeoreferencedWarning)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

PRODUCTS = [
    "MergedReflectivityQCComposite",
    "ReflectivityAtLowestAltitude"
]

MIN_ZOOM = 4
MAX_ZOOM = 6
TILE_SIZE = 256
MAX_FRAMES = 12

def load_grib_data(grib_path: Path) -> Optional[xr.Dataset]:
    """Load GRIB2 file using cfgrib."""
    try:
        ds = xr.open_dataset(grib_path, engine='cfgrib')
        return ds
    except Exception as e:
        logger.error(f"Failed to load GRIB: {e}")
        return None

def reproject_to_webmercator(data: np.ndarray, src_crs: CRS, src_transform, 
                            dst_bounds: Tuple[float, float, float, float]) -> Tuple[np.ndarray, rasterio.Affine]:
    """Reproject data to Web Mercator (EPSG:3857)."""
    dst_crs = CRS.from_epsg(3857)
    
    dst_width = 4096
    dst_height = 2048
    
    dst_transform = rasterio.transform.from_bounds(
        dst_bounds[0], dst_bounds[1], dst_bounds[2], dst_bounds[3],
        dst_width, dst_height
    )
    
    dst_data = np.empty((dst_height, dst_width), dtype=np.float32)
    dst_data.fill(np.nan)
    
    reproject(
        source=data,
        destination=dst_data,
        src_transform=src_transform,
        src_crs=src_crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=Resampling.bilinear
    )
    
    return dst_data, dst_transform

def generate_tile(data: np.ndarray, transform: rasterio.Affine, 
                 tile: mercantile.Tile, output_path: Path) -> bool:
    """Generate a single tile from reprojected data."""
    bounds = mercantile.bounds(tile)
    
    col_min = int((bounds.west - transform.c) / transform.a)
    col_max = int((bounds.east - transform.c) / transform.a)
    row_min = int((bounds.north - transform.f) / transform.e)
    row_max = int((bounds.south - transform.f) / transform.e)
    
    col_min = max(0, col_min)
    col_max = min(data.shape[1], col_max)
    row_min = max(0, row_min)
    row_max = min(data.shape[0], row_max)
    
    if col_max <= col_min or row_max <= row_min:
        return False
    
    tile_data = data[row_min:row_max, col_min:col_max]
    
    if np.all(np.isnan(tile_data)):
        return False
    
    tile_rgba = colorize_array(tile_data)
    
    if np.all(tile_rgba[:, :, 3] == 0):
        return False
    
    tile_img = Image.fromarray(tile_rgba, mode='RGBA')
    tile_img = tile_img.resize((TILE_SIZE, TILE_SIZE), Image.Resampling.BILINEAR)
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tile_img.save(output_path, 'PNG', optimize=True)
    
    return True

def process_product(product: str, timestamp: str, base_path: Path) -> bool:
    """Process a single product to generate tiles."""
    logger.info(f"Processing {product} at {timestamp}")
    
    temp_dir = Path("/tmp") / f"mrms_{product}_{timestamp}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        result = get_latest_grib_url(product)
        if not result:
            logger.error(f"Could not find latest file for {product}")
            return False
        
        url, file_timestamp = result
        
        grib_path = temp_dir / f"{product}.grib2"
        if not download_and_decompress(url, grib_path):
            logger.error(f"Failed to download {product}")
            return False
        
        ds = load_grib_data(grib_path)
        if ds is None:
            return False
        
        var_name = None
        for var in ds.data_vars:
            if 'reflectivity' in var.lower() or var in ['unknown', 'paramId_0']:
                var_name = var
                break
        
        if not var_name:
            logger.error(f"Could not find reflectivity variable in {product}")
            return False
        
        data = ds[var_name].values
        if len(data.shape) == 3:
            data = data[0]
        
        lats = ds.latitude.values
        lons = ds.longitude.values
        
        src_crs = CRS.from_epsg(4326)
        src_transform = rasterio.transform.from_bounds(
            lons.min(), lats.min(), lons.max(), lats.max(),
            data.shape[1], data.shape[0]
        )
        
        min_lat, min_lon, max_lat, max_lon = get_conus_bounds()
        dst_bounds = rasterio.warp.transform_bounds(
            src_crs, CRS.from_epsg(3857),
            min_lon, min_lat, max_lon, max_lat
        )
        
        reprojected_data, dst_transform = reproject_to_webmercator(
            data, src_crs, src_transform, dst_bounds
        )
        
        tiles_to_generate = []
        for z in range(MIN_ZOOM, MAX_ZOOM + 1):
            for tile in mercantile.tiles(min_lon, min_lat, max_lon, max_lat, [z]):
                tiles_to_generate.append(tile)
        
        output_base = base_path / product / file_timestamp
        
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = []
            for tile in tiles_to_generate:
                output_path = output_base / str(tile.z) / str(tile.x) / f"{tile.y}.png"
                futures.append(
                    executor.submit(generate_tile, reprojected_data, dst_transform, tile, output_path)
                )
            
            success_count = sum(1 for f in futures if f.result())
        
        logger.info(f"Generated {success_count} tiles for {product}")
        
        ds.close()
        return True
        
    except Exception as e:
        logger.error(f"Error processing {product}: {e}")
        return False
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)

def update_manifest(base_path: Path, products: List[str]):
    """Update the latest.json manifest file."""
    manifest_path = base_path / "latest.json"
    
    existing_manifest = {}
    if manifest_path.exists():
        try:
            with open(manifest_path) as f:
                existing_manifest = json.load(f)
        except:
            pass
    
    all_timestamps = set()
    valid_timestamps = []
    
    for product in products:
        product_path = base_path / product
        if product_path.exists():
            for timestamp_dir in product_path.iterdir():
                if timestamp_dir.is_dir():
                    all_timestamps.add(timestamp_dir.name)
    
    for timestamp in sorted(all_timestamps, reverse=True)[:MAX_FRAMES]:
        has_all_products = all(
            (base_path / product / timestamp).exists() 
            for product in products
        )
        if has_all_products:
            valid_timestamps.append(timestamp)
    
    manifest = {
        "tileUrlTemplate": "/mrms/{product}/{timestamp}/{z}/{x}/{y}.png",
        "products": products,
        "frames": valid_timestamps[:MAX_FRAMES],
        "issued": format_timestamp(datetime.utcnow()),
        "updateIntervalSec": 120
    }
    
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=2)
    
    logger.info(f"Updated manifest with {len(valid_timestamps)} frames")
    
    for product in products:
        clean_old_timestamps(base_path, product, valid_timestamps)

def main():
    """Main pipeline execution."""
    base_path = Path(__file__).parent.parent / "public" / "mrms"
    base_path.mkdir(parents=True, exist_ok=True)
    
    timestamp = format_timestamp(datetime.utcnow())
    
    success_products = []
    for product in PRODUCTS:
        if process_product(product, timestamp, base_path):
            success_products.append(product)
    
    if success_products:
        update_manifest(base_path, PRODUCTS)
        logger.info("Pipeline completed successfully")
    else:
        logger.error("No products processed successfully")
        sys.exit(1)

if __name__ == "__main__":
    main()