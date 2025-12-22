# Photomojo Server

The Python backend for the Photomojo Kiosk system.

## Architecture
- **Framework**: FastAPI (ASGI)
- **Indexing**: SDAX (Structured Declarative Async eXecution)
- **Deployment**: Aimed at Raspberry Pi 4 (Raspbian Bookworm)

## Quick Start
1. Install dependencies: `pip install .`
2. Run server: `./run_server.sh`

## Environment Variables
- `PHOTOMOJO_LIB_PATH`: Path to source images (default: `./library`)
- `PHOTOMOJO_CACHE_PATH`: Path to generated thumbnails (default: `./cache`)
