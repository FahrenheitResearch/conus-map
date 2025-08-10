"""Utility functions for MRMS radar data processing."""

import os
import time
import requests
import gzip
import shutil
from datetime import datetime, timedelta
from typing import List, Optional, Tuple
from pathlib import Path
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

MRMS_BASE_URLS = [
    "https://mrms.ncep.noaa.gov/data/2D",
    "https://mrms.agron.iastate.edu/data"
]

def fetch_with_retry(url: str, max_retries: int = 3, timeout: int = 30) -> Optional[bytes]:
    """Fetch URL with retry logic."""
    for attempt in range(max_retries):
        try:
            response = requests.get(url, timeout=timeout)
            if response.status_code == 200:
                return response.content
            elif response.status_code == 404:
                return None
        except Exception as e:
            logger.warning(f"Attempt {attempt + 1} failed for {url}: {e}")
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
    return None

def get_latest_grib_url(product: str, base_urls: List[str] = MRMS_BASE_URLS) -> Optional[Tuple[str, str]]:
    """Find the latest GRIB2 file URL for a product."""
    current_time = datetime.utcnow()
    
    # Try different time windows and formats
    for time_offset in range(0, 60, 2):  # Extended to 60 minutes
        check_time = current_time - timedelta(minutes=time_offset)
        
        # Try multiple timestamp formats
        timestamps = [
            check_time.strftime("%Y%m%d-%H%M%S"),
            check_time.strftime("%Y%m%d_%H%M%S"),
            check_time.replace(second=0).strftime("%Y%m%d-%H%M%S"),
            check_time.replace(second=0).strftime("%Y%m%d_%H%M%S")
        ]
        
        for base_url in base_urls:
            for timestamp in timestamps:
                # Try different URL patterns
                patterns = []
                
                if "agron.iastate.edu" in base_url:
                    # Iowa State patterns
                    patterns.extend([
                        f"{base_url}/{product}/{product}_00.00_{timestamp}",
                        f"{base_url}/{product}/{product}.00.{timestamp}"
                    ])
                else:
                    # NCEP patterns  
                    patterns.extend([
                        f"{base_url}/{product}/{product}.00.{timestamp}",
                        f"{base_url}/{product}/CONUS/{product}.00.{timestamp}",
                        f"{base_url}/{product}/CONUS/{product}_00.00_{timestamp}"
                    ])
                
                for pattern in patterns:
                    for ext in [".grib2.gz", ".grib2"]:
                        url = f"{pattern}{ext}"
                        
                        try:
                            response = requests.head(url, timeout=5, allow_redirects=True)
                            if response.status_code == 200:
                                logger.info(f"Found {product}: {url}")
                                return url, check_time.strftime("%Y%m%dT%H%M%SZ")
                        except:
                            continue
    
    logger.warning(f"No recent files found for {product} after checking multiple patterns")
    return None

def download_and_decompress(url: str, output_path: Path) -> bool:
    """Download and decompress GRIB file."""
    content = fetch_with_retry(url)
    if not content:
        return False
    
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    if url.endswith('.gz'):
        temp_gz = output_path.with_suffix('.gz')
        temp_gz.write_bytes(content)
        
        with gzip.open(temp_gz, 'rb') as f_in:
            with open(output_path, 'wb') as f_out:
                shutil.copyfileobj(f_in, f_out)
        
        temp_gz.unlink()
    else:
        output_path.write_bytes(content)
    
    return True

def parse_timestamp(timestamp_str: str) -> datetime:
    """Parse timestamp string to datetime."""
    return datetime.strptime(timestamp_str, "%Y%m%dT%H%M%SZ")

def format_timestamp(dt: datetime) -> str:
    """Format datetime to timestamp string."""
    return dt.strftime("%Y%m%dT%H%M%SZ")

def get_conus_bounds() -> Tuple[float, float, float, float]:
    """Get CONUS bounding box (min_lat, min_lon, max_lat, max_lon)."""
    return (25.0, -125.0, 49.0, -65.0)

def clean_old_timestamps(base_path: Path, product: str, keep_timestamps: List[str]):
    """Remove old timestamp directories."""
    product_path = base_path / product
    if not product_path.exists():
        return
    
    for timestamp_dir in product_path.iterdir():
        if timestamp_dir.is_dir() and timestamp_dir.name not in keep_timestamps:
            shutil.rmtree(timestamp_dir)
            logger.info(f"Removed old tiles: {timestamp_dir}")