# Local Development Setup

## Using Conda

### Create Environment
```bash
# Create the conda environment from the yml file
conda env create -f environment.yml

# Activate the environment
conda activate mrms-radar
```

### Alternative: Create Manually
```bash
# Create a new environment with Python 3.11
conda create -n mrms-radar python=3.11

# Activate it
conda activate mrms-radar

# Install packages from conda-forge
conda install -c conda-forge \
    numpy pillow requests \
    gdal rasterio mercantile \
    eccodes cfgrib xarray

# Install Python bindings for eccodes
pip install eccodes-python
```

## Using Pip (Alternative)

### System Dependencies First (Ubuntu/Debian)
```bash
sudo apt-get update
sudo apt-get install -y \
    libeccodes0 \
    libeccodes-dev \
    gdal-bin \
    libgdal-dev \
    python3-pip
```

### Then Install Python Packages
```bash
pip install -r requirements.txt
```

## Test the Setup

```bash
# Activate the environment
conda activate mrms-radar

# Test the pipeline
python tools/generate_tiles.py

# Serve the frontend locally
python -m http.server 8000 --directory public
# Visit http://localhost:8000
```

## Troubleshooting

### GRIB/ECCODES Issues
If you get eccodes errors, ensure the conda environment is activated and try:
```bash
conda install -c conda-forge eccodes cfgrib --force-reinstall
```

### GDAL Issues
If GDAL gives errors, ensure you're using conda-forge channel:
```bash
conda install -c conda-forge gdal rasterio --force-reinstall
```

### MacOS Specific
On Mac, you might need to set environment variables:
```bash
export ECCODES_DIR=$(conda info --base)/envs/mrms-radar
export PROJ_LIB=$(conda info --base)/envs/mrms-radar/share/proj
```