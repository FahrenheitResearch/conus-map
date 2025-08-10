#!/usr/bin/env python3
"""Generate demo XYZ tiles with simulated radar data for testing."""

import os
import json
import numpy as np
from pathlib import Path
from datetime import datetime, timedelta
from PIL import Image
import mercantile
from concurrent.futures import ThreadPoolExecutor
import logging

from palette import colorize_array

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

def generate_simulated_radar_data() -> np.ndarray:
    """Generate simulated radar data for demo purposes."""
    # Create a 2048x4096 array with simulated weather patterns
    data = np.full((2048, 4096), np.nan, dtype=np.float32)
    
    # Add some circular storm cells
    for _ in range(15):
        cx = np.random.randint(500, 3500)
        cy = np.random.randint(300, 1700)
        radius = np.random.randint(50, 200)
        intensity = np.random.uniform(20, 65)
        
        y, x = np.ogrid[:2048, :4096]
        mask = (x - cx)**2 + (y - cy)**2 <= radius**2
        
        # Add gradient from center
        distances = np.sqrt((x - cx)**2 + (y - cy)**2)
        storm_data = intensity * np.exp(-distances / radius)
        
        data[mask] = np.maximum(data[mask], storm_data[mask])
    
    # Add some noise
    noise = np.random.normal(0, 5, data.shape)
    data = np.where(~np.isnan(data), data + noise, data)
    
    # Clip values
    data = np.clip(data, -10, 75)
    
    return data

def generate_tile(data: np.ndarray, tile: mercantile.Tile, output_path: Path) -> bool:
    """Generate a single tile from data."""
    # Simply generate a colorful tile for demo purposes
    np.random.seed(tile.x * 1000 + tile.y * 10 + tile.z)
    
    # Create tile-sized data with some patterns
    tile_data = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)
    
    # Add some circular patterns
    for _ in range(3):
        cx = np.random.randint(50, TILE_SIZE - 50)
        cy = np.random.randint(50, TILE_SIZE - 50)
        radius = np.random.randint(20, 80)
        intensity = np.random.uniform(15, 55)
        
        y, x = np.ogrid[:TILE_SIZE, :TILE_SIZE]
        mask = (x - cx)**2 + (y - cy)**2 <= radius**2
        tile_data[mask] = intensity + np.random.normal(0, 5, np.sum(mask))
    
    # Skip if no data
    if np.all(np.isnan(tile_data)):
        return False
    
    # Colorize
    tile_rgba = colorize_array(tile_data)
    
    # Save
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tile_img = Image.fromarray(tile_rgba, mode='RGBA')
    tile_img.save(output_path, 'PNG', optimize=True)
    
    return True

def process_product(product: str, timestamp: str, base_path: Path) -> bool:
    """Process a single product to generate demo tiles."""
    logger.info(f"Generating demo tiles for {product} at {timestamp}")
    
    # Generate simulated data
    data = generate_simulated_radar_data()
    
    # Generate tiles for CONUS bounds
    tiles_to_generate = []
    for z in range(MIN_ZOOM, MAX_ZOOM + 1):
        for tile in mercantile.tiles(-125, 25, -65, 49, [z]):
            tiles_to_generate.append(tile)
    
    output_base = base_path / product / timestamp
    
    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = []
        for tile in tiles_to_generate:
            output_path = output_base / str(tile.z) / str(tile.x) / f"{tile.y}.png"
            futures.append(
                executor.submit(generate_tile, data, tile, output_path)
            )
        
        success_count = sum(1 for f in futures if f.result())
    
    logger.info(f"Generated {success_count} demo tiles for {product}")
    return True

def main():
    """Generate demo tiles for testing."""
    base_path = Path(__file__).parent.parent / "public" / "mrms"
    base_path.mkdir(parents=True, exist_ok=True)
    
    # Generate 12 frames with 2-minute intervals
    current_time = datetime.utcnow()
    timestamps = []
    
    for i in range(MAX_FRAMES):
        frame_time = current_time - timedelta(minutes=i * 2)
        timestamp = frame_time.strftime("%Y%m%dT%H%M%SZ")
        timestamps.append(timestamp)
        
        for product in PRODUCTS:
            process_product(product, timestamp, base_path)
    
    # Create manifest
    manifest = {
        "tileUrlTemplate": "/mrms/{product}/{timestamp}/{z}/{x}/{y}.png",
        "products": PRODUCTS,
        "frames": timestamps,
        "issued": current_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updateIntervalSec": 120
    }
    
    manifest_path = base_path / "latest.json"
    with open(manifest_path, 'w') as f:
        json.dump(manifest, f, indent=2)
    
    logger.info(f"Demo generation complete - created {len(timestamps)} frames")

if __name__ == "__main__":
    main()