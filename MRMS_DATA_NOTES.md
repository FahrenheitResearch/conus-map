# MRMS Data Source Status

## Current Situation (August 2025)

The demo currently shows simulated radar data (colored circles) because:

1. **NOAA MRMS servers** (mrms.ncep.noaa.gov) - Currently unreachable/timeout
2. **Iowa State Archive** - No current data available  
3. **AWS S3 NOAA Big Data** - Only has historical data from 2020

## Working Alternatives for Real Data

### Option 1: Use NWS Radar API
The National Weather Service provides radar imagery through their API:
```
https://api.weather.gov/radar/stations/{station}/standard
```
This requires aggregating individual radar stations rather than using the pre-merged MRMS mosaic.

### Option 2: Use NOAA GOES-16/17 Satellite Data
Available on AWS S3 with near real-time updates:
```
https://noaa-goes16.s3.amazonaws.com/
```

### Option 3: Use RainViewer API (Free Tier)
Provides global precipitation radar with 2-hour history:
```
https://api.rainviewer.com/public/weather-maps.json
```
Note: This would replace the MRMS approach but provides reliable real-time data.

## How to Update When MRMS Returns

When NOAA MRMS servers are back online, update `tools/util.py`:

```python
MRMS_BASE_URLS = [
    "https://mrms.ncep.noaa.gov/data/2D",  # Primary
    "https://mrms.nssl.noaa.gov/data/2D"   # Backup
]
```

The pipeline (`generate_tiles.py`) is already configured to fetch, decode, and tile MRMS GRIB2 files once they're accessible.

## Demo Mode

The current `generate_demo_tiles.py` creates synthetic radar patterns for testing the system without real data. This ensures:
- The tiling pipeline works
- The frontend animation functions
- GitHub Actions can run successfully

## Monitoring MRMS Status

Check MRMS server status:
```bash
curl -I https://mrms.ncep.noaa.gov/data/2D/MergedReflectivityQCComposite/
```

When this returns HTTP 200, real data fetching can resume.