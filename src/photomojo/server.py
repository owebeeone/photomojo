import os
import uvicorn
from fastapi import FastAPI, BackgroundTasks
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import asyncio

# Intra-package import
try:
    from .indexer import LibraryIndexer
except ImportError:
    # Fallback for when running as a script directly
    from indexer import LibraryIndexer

# Configuration
LIBRARY_PATH = os.getenv("PHOTOMOJO_LIB_PATH", "C:/Users/gianni/git/photomojo-dev/OLD_PHOTOS")
CACHE_PATH = os.getenv("PHOTOMOJO_CACHE_PATH", "C:/Users/gianni/git/photomojo-dev/cache")
HOST = os.getenv("PHOTOMOJO_HOST", "0.0.0.0")
PORT = int(os.getenv("PHOTOMOJO_PORT", 8000))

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
    """Serves the thumbnail image by index (1-based)."""
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    
    photo = indexer.get_photo_by_index(index)
    if photo is None:
        raise HTTPException(status_code=404, detail=f"Photo at index {index} not found")
    
    thumb_name = f"thumb_{photo['filename']}"
    thumb_path = os.path.join(CACHE_PATH, thumb_name)
    
    # If thumbnail doesn't exist, trigger generation and return full image as fallback
    if not os.path.exists(thumb_path):
        asyncio.create_task(indexer.ensure_thumbnail(index))
        return FileResponse(photo["full_path"])
    
    return FileResponse(thumb_path)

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

if __name__ == "__main__":
    print(f"Starting Photomojo Server on {HOST}:{PORT}")
    print(f"Library: {LIBRARY_PATH}")
    print(f"Cache:   {CACHE_PATH}")
    uvicorn.run(app, host=HOST, port=PORT)
