# MRMS Radar MVP

Zero-keys NOAA MRMS national weather radar mosaic, hosted entirely on GitHub (Pages + Actions). No AWS credentials, no Terraform, no secrets required.

## Overview

This project provides a real-time weather radar visualization using NOAA's Multi-Radar Multi-Sensor (MRMS) data. It automatically fetches the latest radar data every 5 minutes, processes it into web-friendly tiles, and serves an interactive map through GitHub Pages.

**⚠️ Current Status**: MRMS servers are currently unavailable (as of August 2025). The demo uses simulated radar data. See [MRMS_DATA_NOTES.md](MRMS_DATA_NOTES.md) for details and alternatives.

### Features

- **Full CONUS radar coverage** with 2-minute resolution
- **Two radar products**: Composite Reflectivity and Base Reflectivity
- **Interactive controls**: Play/pause animation, frame scrubber, product switcher
- **Cross-fade animation** between frames for smooth transitions
- **Dark/light mode** following system preferences
- **No external dependencies**: Completely self-hosted on GitHub

## How It Works

1. **GitHub Actions** runs every 5 minutes to fetch the latest MRMS GRIB2 files
2. **Python pipeline** decodes, colorizes, and tiles the radar data (z=4-6)
3. **Tiles are committed** to the `gh-pages` branch
4. **GitHub Pages** serves the static site with Leaflet-based visualization
5. **Frontend** polls `latest.json` manifest and animates the last 12 frames

## Local Development

### Prerequisites

```bash
# System dependencies (Ubuntu/Debian)
sudo apt-get update
sudo apt-get install -y libeccodes0 libeccodes-dev gdal-bin libgdal-dev python3-pip

# Python dependencies
pip install xarray cfgrib eccodes rasterio numpy Pillow requests mercantile
```

### Run Locally

```bash
# Generate tiles
python tools/generate_tiles.py

# Serve the frontend (requires a local web server)
python -m http.server 8000 --directory public
# Visit http://localhost:8000
```

## Deployment

1. **Fork this repository**
2. **Enable GitHub Pages**:
   - Go to Settings → Pages
   - Source: Deploy from branch
   - Branch: `gh-pages` / `root`
3. **Enable Actions**:
   - Go to Actions tab
   - Enable workflows
4. **Wait 5 minutes** for the first scheduled run, or manually trigger the workflow

Your radar map will be available at `https://[username].github.io/[repo-name]/`

## Configuration

### Adjust Products
Edit `PRODUCTS` list in `tools/generate_tiles.py`:
```python
PRODUCTS = [
    "MergedReflectivityQCComposite",
    "ReflectivityAtLowestAltitude",
    # Add more MRMS products here
]
```

### Adjust Zoom Levels
Edit `MIN_ZOOM` and `MAX_ZOOM` in `tools/generate_tiles.py`:
```python
MIN_ZOOM = 4  # Minimum zoom level
MAX_ZOOM = 6  # Maximum zoom level (higher = more detail, more tiles)
```

### Adjust Frame Count
Edit `MAX_FRAMES` in `tools/generate_tiles.py`:
```python
MAX_FRAMES = 12  # Number of frames to keep (2 min intervals)
```

## Upgrade Path

To scale beyond GitHub's limits:

1. **Replace tile storage**: Change `base_path` in `generate_tiles.py` to write to S3 instead
2. **Update manifest location**: Host `latest.json` on S3/CloudFront
3. **Update frontend**: Change tile URL template to point to CDN
4. **Keep Actions**: Continue using GitHub Actions for scheduling (or migrate to Lambda)

Example S3 migration:
```python
# In generate_tiles.py
import boto3
s3 = boto3.client('s3')
# Write tiles to S3 instead of local filesystem
s3.upload_file(local_path, 'bucket-name', s3_key)
```

## Fair Use

This project uses publicly available NOAA MRMS data. Please:
- Don't hammer NOAA servers (the 5-minute schedule is reasonable)
- Consider caching/CDN for production use
- Attribute NOAA/MRMS as the data source
- Follow NOAA's data usage guidelines

## Technical Details

- **Data format**: GRIB2 (compressed meteorological data)
- **Projection**: Web Mercator (EPSG:3857) for web mapping
- **Tile scheme**: XYZ tiles at 256x256 pixels
- **Color scale**: 17-level dBZ precipitation intensity
- **Update frequency**: Every 2 minutes (MRMS resolution)
- **Coverage**: Continental United States (CONUS)

## Troubleshooting

**Tiles not updating?**
- Check Actions tab for workflow errors
- Verify MRMS data availability at source URLs
- Ensure gh-pages branch has write permissions

**Map shows "Loading radar data"?**
- Wait for first GitHub Actions run to complete
- Check browser console for 404 errors
- Verify `latest.json` exists in `public/mrms/`

**Performance issues?**
- Limit zoom levels (z=4-6 recommended for national view)
- Reduce frame count if needed
- Enable PNG optimization in pipeline

## License

MIT

## Credits

- Weather data: NOAA Multi-Radar Multi-Sensor System (MRMS)
- Map library: Leaflet.js
- Base maps: OpenStreetMap, CartoDB