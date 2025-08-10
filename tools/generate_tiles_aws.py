#!/usr/bin/env python3
"""Generate XYZ tiles from MRMS radar data using NOAA Big Data Program on AWS."""

import os
import sys
import json
import shutil
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor
import warnings

import numpy as np
import requests
import xarray as xr
import rasterio
from rasterio.warp import reproject, Resampling
from rasterio.crs import CRS
from PIL import Image
import mercantile
import cfgrib

from palette import colorize_array
from util import (
    download_and_decompress, get_conus_bounds, 
    clean_old_timestamps, format_timestamp, 
    parse_timestamp, fetch_with_retry
)

warnings.filterwarnings('ignore', category=rasterio.errors.NotGeoreferencedWarning)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# NOAA Big Data Program on AWS S3 (public, no auth needed)
AWS_MRMS_BASE = "https://noaa-mrms-pds.s3.amazonaws.com"

PRODUCTS = [
    "MergedReflectivityQCComposite",
    "ReflectivityAtLowestAltitude"
]

MIN_ZOOM = 4
MAX_ZOOM = 6
TILE_SIZE = 256
MAX_FRAMES = 12

def get_latest_aws_mrms_url(product: str) -> Optional[Tuple[str, str]]:
    """Find the latest MRMS file on AWS S3."""
    current_time = datetime.utcnow()
    
    # AWS MRMS structure: /CONUS/[Product]/[Product]_00.50_YYYYMMDD-HHMMSS.grib2.gz
    # Files are typically 2-5 minutes delayed
    for time_offset in range(2, 30, 2):
        check_time = current_time - timedelta(minutes=time_offset)
        
        # Round to nearest 2 minutes (MRMS updates every 2 min)
        check_time = check_time.replace(second=0, microsecond=0)
        if check_time.minute % 2 != 0:
            check_time = check_time - timedelta(minutes=1)
        
        date_path = check_time.strftime("%Y%m%d")
        timestamp = check_time.strftime("%Y%m%d-%H%M%S")
        
        # Try different height levels
        for level in ["00.50", "00.00", "02.00"]:
            url = f"{AWS_MRMS_BASE}/CONUS/{product}/{product}_{level}_{timestamp}.grib2.gz"
            
            try:
                # Use HEAD request to check if file exists
                response = requests.head(url, timeout=5)
                if response.status_code == 200:
                    logger.info(f"Found {product} on AWS: {timestamp}")
                    return url, check_time.strftime("%Y%m%dT%H%M%SZ")
            except:
                continue
    
    logger.warning(f"No recent files found for {product} on AWS")
    return None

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
    
    # Higher resolution for better quality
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
    
    # Convert tile bounds to pixel coordinates in the reprojected data
    col_min = int((bounds.west - transform.c) / transform.a)
    col_max = int((bounds.east - transform.c) / transform.a)
    row_min = int((bounds.north - transform.f) / transform.e)
    row_max = int((bounds.south - transform.f) / transform.e)
    
    # Clip to data bounds
    col_min = max(0, col_min)
    col_max = min(data.shape[1], col_max)
    row_min = max(0, row_min)
    row_max = min(data.shape[0], row_max)
    
    if col_max <= col_min or row_max <= row_min:
        return False
    
    # Extract tile data
    tile_data = data[row_min:row_max, col_min:col_max]
    
    if np.all(np.isnan(tile_data)):
        return False
    
    # Colorize the data
    tile_rgba = colorize_array(tile_data)
    
    # Skip fully transparent tiles
    if np.all(tile_rgba[:, :, 3] == 0):
        return False
    
    # Resize to standard tile size
    tile_img = Image.fromarray(tile_rgba, mode='RGBA')
    tile_img = tile_img.resize((TILE_SIZE, TILE_SIZE), Image.Resampling.BILINEAR)
    
    # Save tile
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tile_img.save(output_path, 'PNG', optimize=True)
    
    return True

def process_product(product: str, base_path: Path) -> Optional[str]:
    """Process a single product to generate tiles."""
    logger.info(f"Processing {product}")
    
    # Get latest file URL from AWS
    result = get_latest_aws_mrms_url(product)
    if not result:
        logger.error(f"Could not find latest file for {product}")
        return None
    
    url, timestamp = result
    
    # Check if we already have this timestamp
    output_dir = base_path / product / timestamp
    if output_dir.exists():
        logger.info(f"Already have tiles for {product} at {timestamp}")
        return timestamp
    
    temp_dir = Path("/tmp") / f"mrms_{product}_{timestamp}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Download GRIB file
        grib_path = temp_dir / f"{product}.grib2"
        if not download_and_decompress(url, grib_path):
            logger.error(f"Failed to download {product}")
            return None
        
        # Load GRIB data
        ds = load_grib_data(grib_path)
        if ds is None:
            return None
        
        # Find the reflectivity variable
        var_name = None
        for var in ds.data_vars:
            if 'reflectivity' in var.lower() or var in ['unknown', 'paramId_0', 'MergedReflectivityQCComposite']:
                var_name = var
                break
        
        if not var_name:
            # Try to use the first variable
            var_name = list(ds.data_vars)[0] if ds.data_vars else None
            if not var_name:
                logger.error(f"Could not find data variable in {product}")
                return None
        
        # Extract data
        data = ds[var_name].values
        if len(data.shape) == 3:
            data = data[0]
        
        # Get coordinate info
        lats = ds.latitude.values if 'latitude' in ds else ds.y.values
        lons = ds.longitude.values if 'longitude' in ds else ds.x.values
        
        # Setup projection
        src_crs = CRS.from_epsg(4326)
        src_transform = rasterio.transform.from_bounds(
            lons.min(), lats.min(), lons.max(), lats.max(),
            data.shape[1], data.shape[0]
        )
        
        # Reproject to Web Mercator
        min_lat, min_lon, max_lat, max_lon = get_conus_bounds()
        dst_bounds = rasterio.warp.transform_bounds(
            src_crs, CRS.from_epsg(3857),
            min_lon, min_lat, max_lon, max_lat
        )
        
        reprojected_data, dst_transform = reproject_to_webmercator(
            data, src_crs, src_transform, dst_bounds
        )
        
        # Generate tiles
        tiles_to_generate = []
        for z in range(MIN_ZOOM, MAX_ZOOM + 1):
            for tile in mercantile.tiles(min_lon, min_lat, max_lon, max_lat, [z]):
                tiles_to_generate.append(tile)
        
        output_base = base_path / product / timestamp
        
        # Generate tiles in parallel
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
        return timestamp
        
    except Exception as e:
        logger.error(f"Error processing {product}: {e}")
        return None
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)

def update_manifest(base_path: Path, products: List[str]):
    """Update the latest.json manifest file."""
    manifest_path = base_path / "latest.json"
    
    # Collect all valid timestamps
    all_timestamps = set()
    valid_timestamps = []
    
    for product in products:
        product_path = base_path / product
        if product_path.exists():
            for timestamp_dir in product_path.iterdir():
                if timestamp_dir.is_dir():
                    all_timestamps.add(timestamp_dir.name)
    
    # Only include timestamps that have all products
    for timestamp in sorted(all_timestamps, reverse=True)[:MAX_FRAMES]:
        has_all_products = all(
            (base_path / product / timestamp).exists() 
            for product in products
        )
        if has_all_products:
            valid_timestamps.append(timestamp)
    
    # Create manifest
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
    
    # Clean old timestamps
    for product in products:
        clean_old_timestamps(base_path, product, valid_timestamps)

def main():
    """Main pipeline execution."""
    base_path = Path(__file__).parent.parent / "public" / "mrms"
    base_path.mkdir(parents=True, exist_ok=True)
    
    # Process each product
    timestamps = []
    for product in PRODUCTS:
        timestamp = process_product(product, base_path)
        if timestamp:
            timestamps.append(timestamp)
    
    if timestamps:
        update_manifest(base_path, PRODUCTS)
        logger.info("Pipeline completed successfully")
    else:
        logger.error("No products processed successfully")
        sys.exit(1)

if __name__ == "__main__":
    main()