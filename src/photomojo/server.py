import os
import argparse
import uvicorn
from fastapi import FastAPI, BackgroundTasks, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio

# Intra-package import
try:
    from .indexer import LibraryIndexer
except ImportError:
    # Fallback for when running as a script directly
    from indexer import LibraryIndexer

# Parse command-line arguments
def parse_args():
    parser = argparse.ArgumentParser(description="Photomojo Photo Slideshow Server")
    parser.add_argument(
        "--static-dir",
        type=str,
        default=None,
        help="Directory containing static SPA files (default: derived from module location)"
    )
    parser.add_argument(
        "--lib-path",
        type=str,
        default=None,
        help="Path to photo library directory (default: from PHOTOMOJO_LIB_PATH env var)"
    )
    parser.add_argument(
        "--cache-path",
        type=str,
        default=None,
        help="Path to cache directory (default: from PHOTOMOJO_CACHE_PATH env var)"
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="Host to bind to (default: from PHOTOMOJO_HOST env var or 0.0.0.0)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port to bind to (default: from PHOTOMOJO_PORT env var or 8000)"
    )
    return parser.parse_args()

# Parse arguments
args = parse_args()

# Configuration - command-line args override environment variables
LIBRARY_PATH = args.lib_path or os.getenv("PHOTOMOJO_LIB_PATH", "C:/Users/gianni/git/photomojo-dev/OLD_PHOTOS")
CACHE_PATH = args.cache_path or os.getenv("PHOTOMOJO_CACHE_PATH", "C:/Users/gianni/git/photomojo-dev/cache")
HOST = args.host or os.getenv("PHOTOMOJO_HOST", "0.0.0.0")
PORT = args.port or int(os.getenv("PHOTOMOJO_PORT", 8000))

# Static files directory for SPA (client dist)
# Default: derived from module location, can be overridden via --static-dir
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = args.static_dir or os.path.join(SCRIPT_DIR, "static")

# Global Indexer State
indexer = LibraryIndexer(LIBRARY_PATH, CACHE_PATH)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Ensure directories exist and start initial scan
    os.makedirs(LIBRARY_PATH, exist_ok=True)
    os.makedirs(CACHE_PATH, exist_ok=True)
    
    # Trigger an initial non-blocking scan
    asyncio.create_task(indexer.run_scan())
    
    yield
    # Shutdown logic if needed

app = FastAPI(lifespan=lifespan)

# CORS for the React Client
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Endpoints
@app.get("/api/status")
async def get_status():
    """Returns the current status of the indexer."""
    return indexer.get_status()

@app.get("/api/library/count")
async def get_library_count():
    """Returns the total count of indexed photos (1 to N)."""
    return {"count": indexer.get_count()}

@app.get("/api/library/{index}")
async def get_photo_by_index(index: int):
    """Returns metadata for a specific photo by index (1-based).
    Generates thumbnail on-demand if it doesn't exist.
    """
    photo = indexer.get_photo_by_index(index)
    if photo is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"Photo at index {index} not found")
    
    # Generate thumbnail on-demand (non-blocking, but ensures it exists)
    # This will create the thumbnail if needed, but won't block the response
    asyncio.create_task(indexer.ensure_thumbnail(index))
    
    # Return metadata with index-based URLs instead of filename-based
    return {
        "index": index,
        "image_url": f"/api/library/{index}/image",
        "thumb_url": f"/api/library/{index}/thumb",
        "rotation": photo.get("rotation", 0),
        "excluded": photo.get("excluded", False),
    }

@app.patch("/api/library/{index}/metadata")
async def update_photo_metadata(index: int, request: Request):
    """Update metadata for a photo by index (1-based).
    Body can contain rotation (0, 90, 180, 270) and/or excluded (bool).
    """
    from fastapi import HTTPException
    
    # Parse JSON body
    body = await request.json()
    rotation = body.get("rotation")
    excluded = body.get("excluded")
    
    success = indexer.update_photo_metadata(index, rotation=rotation, excluded=excluded)
    if not success:
        raise HTTPException(status_code=404, detail=f"Photo at index {index} not found")
    
    # Return updated photo metadata
    photo = indexer.get_photo_by_index(index)
    return {
        "index": index,
        "rotation": photo.get("rotation", 0),
        "excluded": photo.get("excluded", False),
    }

@app.get("/api/library/{index}/image")
async def get_photo_image(index: int):
    """Serves the full-resolution image file by index (1-based)."""
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    
    photo = indexer.get_photo_by_index(index)
    if photo is None:
        raise HTTPException(status_code=404, detail=f"Photo at index {index} not found")
    
    return FileResponse(photo["full_path"])

@app.get("/api/library/{index}/thumb")
async def get_photo_thumb(index: int):
    """Serves the thumbnail image by index (1-based), with rotation applied."""
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    
    photo = indexer.get_photo_by_index(index)
    if photo is None:
        raise HTTPException(status_code=404, detail=f"Photo at index {index} not found")
    
    # Get rotation from metadata (default to 0)
    rotation = photo.get("rotation", 0)
    
    # Include rotation in thumbnail filename
    thumb_name = f"thumb_{photo['filename']}_r{rotation}.jpg"
    thumb_path = os.path.join(CACHE_PATH, thumb_name)
    
    # If thumbnail doesn't exist, trigger generation and return full image as fallback
    if not os.path.exists(thumb_path):
        asyncio.create_task(indexer.ensure_thumbnail(index))
        return FileResponse(photo["full_path"])
    
    return FileResponse(thumb_path)

@app.get("/api/settings")
async def get_settings():
    """Get current settings."""
    return indexer.get_settings()

@app.patch("/api/settings")
async def update_settings(request: Request):
    """Update settings.
    Body can contain transitionDuration (int) and/or showingDuration (int).
    """
    from fastapi import HTTPException
    
    body = await request.json()
    transition_duration = body.get("transitionDuration")
    showing_duration = body.get("showingDuration")
    
    if transition_duration is not None and not isinstance(transition_duration, int):
        raise HTTPException(status_code=400, detail="transitionDuration must be an integer")
    if showing_duration is not None and not isinstance(showing_duration, int):
        raise HTTPException(status_code=400, detail="showingDuration must be an integer")
    
    indexer.update_settings(
        transition_duration=transition_duration,
        showing_duration=showing_duration
    )
    
    return indexer.get_settings()

@app.post("/api/scan")
async def trigger_scan(background_tasks: BackgroundTasks):
    """Manually trigger a library scan."""
    background_tasks.add_task(indexer.run_scan)
    return {"message": "Scan initiated"}

# Serve Static Files
# Mount the library directly for full-res access (read-only)
app.mount("/library", StaticFiles(directory=LIBRARY_PATH), name="library")
# Mount the cache for thumbnails
app.mount("/cache", StaticFiles(directory=CACHE_PATH), name="cache")

# Serve SPA static files (if static directory exists)
if os.path.exists(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")
    
    # Catch-all route for SPA - serve index.html for all non-API routes
    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        """
        Serve the SPA for all non-API routes.
        API routes are handled above, so this catches everything else.
        """
        # Don't serve SPA for API routes
        if full_path.startswith("api/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Not found")
        
        # Don't serve SPA for library or cache routes (handled by mounts)
        if full_path.startswith("library/") or full_path.startswith("cache/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="Not found")
        
        # Serve index.html for all other routes (SPA routing)
        index_path = os.path.join(STATIC_DIR, "index.html")
        if os.path.exists(index_path):
            return FileResponse(index_path)
        else:
            from fastapi import HTTPException
            raise HTTPException(status_code=404, detail="SPA not found. Run install-client-dist.sh first.")

if __name__ == "__main__":
    print(f"Starting Photomojo Server on {HOST}:{PORT}")
    print(f"Library: {LIBRARY_PATH}")
    print(f"Cache:   {CACHE_PATH}")
    print(f"Static:  {STATIC_DIR}")
    if os.path.exists(STATIC_DIR):
        print("  ✓ Static directory found - SPA will be served at /")
    else:
        print("  ✗ Static directory not found - SPA will not be available")
    uvicorn.run(app, host=HOST, port=PORT)
