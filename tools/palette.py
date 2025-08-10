"""dBZ to RGBA color mapping for MRMS radar data."""

import numpy as np
from typing import Tuple

LEVELS = [-10, 0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75]
COLORS = [
    "#B7F9FF", "#9DEBFF", "#85DBFF", "#6CC8FF", "#55B2FF",
    "#4DE1A0", "#34C26E", "#22A23F",
    "#F7F770", "#FFC84D", "#FF9B3A", "#FF6A2A", "#FF3D2A",
    "#E025A9", "#B21FAF", "#7E1FAD", "#5B1BA6"
]

def hex_to_rgba(hex_color: str) -> Tuple[int, int, int, int]:
    """Convert hex color to RGBA tuple."""
    hex_color = hex_color.lstrip('#')
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (r, g, b, 255)

RGBA_COLORS = [hex_to_rgba(c) for c in COLORS]

def dbz_to_rgba(dbz_value: float) -> Tuple[int, int, int, int]:
    """Convert dBZ value to RGBA color using nearest-bin interpolation."""
    if np.isnan(dbz_value) or dbz_value < LEVELS[0]:
        return (0, 0, 0, 0)
    
    for i in range(len(LEVELS) - 1):
        if dbz_value < LEVELS[i + 1]:
            return RGBA_COLORS[i]
    
    return RGBA_COLORS[-1]

def colorize_array(dbz_array: np.ndarray) -> np.ndarray:
    """Convert 2D dBZ array to RGBA image array."""
    height, width = dbz_array.shape
    rgba_array = np.zeros((height, width, 4), dtype=np.uint8)
    
    mask = ~np.isnan(dbz_array)
    
    for i in range(len(LEVELS)):
        if i == 0:
            level_mask = mask & (dbz_array >= LEVELS[i]) & (dbz_array < LEVELS[i + 1] if i < len(LEVELS) - 1 else True)
        elif i == len(LEVELS) - 1:
            level_mask = mask & (dbz_array >= LEVELS[i])
        else:
            level_mask = mask & (dbz_array >= LEVELS[i]) & (dbz_array < LEVELS[i + 1])
        
        rgba_array[level_mask] = RGBA_COLORS[i]
    
    return rgba_array