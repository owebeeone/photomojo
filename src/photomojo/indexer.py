import os
import asyncio
import logging
from typing import Dict, Any
from PIL import Image

# SDAX Import - Assumes sdax is available in the python path
try:
    from sdax import AsyncDagTaskProcessor, task, task_func
except ImportError:
    # Mocking SDAX for bootstrapping if the user hasn't installed the whl yet
    print("WARNING: SDAX not found. Running in fallback linear mode.")
    class AsyncDagTaskProcessor:
        @staticmethod
        def builder(): return None
    def task(n, execute): return None
    def task_func(f): return f

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("PhotomojoIndexer")

class LibraryIndexer:
    def __init__(self, lib_path: str, cache_path: str):
        self.lib_path = lib_path
        self.cache_path = cache_path
        self._status = "idle" # idle, scanning
        self._photos = []     # In-memory cache of photo metadata

    def get_status(self) -> Dict[str, str]:
        return {"status": self._status, "count": str(len(self._photos))}

    def get_count(self) -> int:
        """Returns the total number of indexed photos (1 to N)."""
        return len(self._photos)

    def get_photo_by_index(self, index: int) -> Dict[str, Any] | None:
        """
        Returns metadata for a photo by index (1-based).
        Returns None if index is out of range.
        """
        # Convert 1-based index to 0-based array index
        if index < 1 or index > len(self._photos):
            return None
        return self._photos[index - 1]

    async def run_scan(self):
        if self._status == "scanning":
            logger.info("Scan already in progress.")
            return

        self._status = "scanning"
        logger.info("Starting library scan...")

        try:
            # Discovery Task - just find and index files immediately
            async def discover_and_index(ctx: Dict[str, Any]):
                logger.info("Discovering files...")
                files = []
                for root, _, filenames in os.walk(self.lib_path):
                    for filename in filenames:
                        if filename.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
                            full_path = os.path.join(root, filename)
                            rel_path = os.path.relpath(full_path, self.lib_path)
                            # Index files immediately without generating thumbnails
                            files.append({
                                "full_path": full_path,
                                "rel_path": rel_path,
                                "filename": filename,
                                "thumb_url": f"/cache/thumb_{filename}",  # URL for on-demand generation
                                "full_url": f"/library/{rel_path}"
                            })
                
                logger.info(f"Found {len(files)} files.")
                # Atomic swap of the in-memory list
                self._photos = files
                logger.info(f"Index committed. {len(files)} photos ready.")
                return "discovery_complete"

            # Simple discovery - no thumbnail generation
            ctx = {}
            await discover_and_index(ctx)

        except Exception as e:
            logger.error(f"Scan failed: {e}")
        finally:
            self._status = "idle"

    async def ensure_thumbnail(self, index: int) -> bool:
        """
        Generate thumbnail for a photo by index if it doesn't exist.
        Returns True if thumbnail exists or was generated, False on error.
        """
        photo = self.get_photo_by_index(index)
        if photo is None:
            return False
        
        thumb_name = f"thumb_{photo['filename']}"
        thumb_path = os.path.join(self.cache_path, thumb_name)
        
        # If thumbnail already exists, we're done
        if os.path.exists(thumb_path):
            return True
        
        # Generate thumbnail on-demand
        try:
            await asyncio.to_thread(self._make_thumb, photo["full_path"], thumb_path)
            logger.debug(f"Generated thumbnail for {photo['filename']}")
            return True
        except Exception as e:
            logger.error(f"Failed to generate thumbnail for {photo['filename']}: {e}")
            return False

    def _make_thumb(self, src, dest):
        with Image.open(src) as img:
            img.thumbnail((400, 400))
            img.save(dest, "JPEG", quality=80)
