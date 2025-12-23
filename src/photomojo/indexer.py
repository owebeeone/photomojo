import os
import asyncio
import logging
import json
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
        self._metadata_file = os.path.join(cache_path, "photo_metadata.json")
        self._settings_file = os.path.join(cache_path, "settings.json")
        self._metadata = self._load_metadata()  # Load persisted metadata
        self._settings = self._load_settings()  # Load persisted settings

    def _is_excluded(self, photo: Dict[str, Any]) -> bool:
        """Check if a photo is excluded based on metadata."""
        photo_key = self._get_photo_key(photo)
        if photo_key in self._metadata:
            return self._metadata[photo_key].get("excluded", False)
        return False
    
    def _get_non_excluded_photos(self) -> list[Dict[str, Any]]:
        """Get list of photos excluding those marked as excluded."""
        return [p for p in self._photos if not self._is_excluded(p)]

    def get_status(self) -> Dict[str, str]:
        non_excluded = self._get_non_excluded_photos()
        return {"status": self._status, "count": str(len(non_excluded))}

    def get_count(self) -> int:
        """Returns the total number of non-excluded indexed photos (1 to N)."""
        return len(self._get_non_excluded_photos())

    def _load_metadata(self) -> Dict[str, Dict[str, Any]]:
        """Load persisted metadata from JSON file."""
        if os.path.exists(self._metadata_file):
            try:
                with open(self._metadata_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load metadata: {e}")
        return {}
    
    def _save_metadata(self):
        """Save metadata to JSON file."""
        try:
            os.makedirs(self.cache_path, exist_ok=True)
            with open(self._metadata_file, 'w') as f:
                json.dump(self._metadata, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save metadata: {e}")
    
    def _load_settings(self) -> Dict[str, Any]:
        """Load persisted settings from JSON file."""
        if os.path.exists(self._settings_file):
            try:
                with open(self._settings_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load settings: {e}")
        return {
            "transitionDuration": 1000,
            "showingDuration": 8000
        }
    
    def _save_settings(self):
        """Save settings to JSON file."""
        try:
            os.makedirs(self.cache_path, exist_ok=True)
            with open(self._settings_file, 'w') as f:
                json.dump(self._settings, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save settings: {e}")
    
    def get_settings(self) -> Dict[str, int]:
        """Get current settings."""
        return self._settings.copy()
    
    def update_settings(self, transition_duration: int | None = None, showing_duration: int | None = None) -> bool:
        """Update settings."""
        if transition_duration is not None:
            self._settings["transitionDuration"] = transition_duration
        if showing_duration is not None:
            self._settings["showingDuration"] = showing_duration
        self._save_settings()
        return True
    
    def _get_photo_key(self, photo: Dict[str, Any]) -> str:
        """Generate a unique key for a photo (using full_path)."""
        return photo.get("full_path", "")
    
    def get_photo_by_index(self, index: int) -> Dict[str, Any] | None:
        """
        Returns metadata for a photo by index (1-based), excluding excluded photos.
        Returns None if index is out of range.
        """
        # Get non-excluded photos only
        non_excluded = self._get_non_excluded_photos()
        
        # Convert 1-based index to 0-based array index
        if index < 1 or index > len(non_excluded):
            return None
        
        photo = non_excluded[index - 1].copy()
        
        # Merge with persisted metadata
        photo_key = self._get_photo_key(photo)
        if photo_key in self._metadata:
            photo.update(self._metadata[photo_key])
        
        # Ensure defaults
        photo.setdefault("rotation", 0)
        photo.setdefault("excluded", False)
        
        return photo
    
    def update_photo_metadata(self, index: int, rotation: int | None = None, excluded: bool | None = None) -> bool:
        """
        Update metadata for a photo by index (1-based, excluding excluded photos).
        Returns True if successful, False if photo not found.
        """
        # Get non-excluded photos to find the actual photo
        non_excluded = self._get_non_excluded_photos()
        if index < 1 or index > len(non_excluded):
            return False
        
        photo = non_excluded[index - 1]
        photo_key = self._get_photo_key(photo)
        
        if photo_key not in self._metadata:
            self._metadata[photo_key] = {}
        
        if rotation is not None:
            # Normalize rotation to 0, 90, 180, 270
            rotation = rotation % 360
            if rotation not in [0, 90, 180, 270]:
                rotation = ((rotation + 45) // 90) * 90 % 360
            self._metadata[photo_key]["rotation"] = rotation
        
        if excluded is not None:
            self._metadata[photo_key]["excluded"] = excluded
        
        self._save_metadata()
        return True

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
        Includes rotation in the thumbnail filename so rotated versions are cached separately.
        Returns True if thumbnail exists or was generated, False on error.
        """
        photo = self.get_photo_by_index(index)
        if photo is None:
            return False
        
        # Get rotation from metadata (default to 0)
        rotation = photo.get("rotation", 0)
        
        # Include rotation in thumbnail filename
        thumb_name = f"thumb_{photo['filename']}_r{rotation}.jpg"
        thumb_path = os.path.join(self.cache_path, thumb_name)
        
        # If thumbnail already exists, we're done
        if os.path.exists(thumb_path):
            return True
        
        # Generate thumbnail on-demand with rotation
        try:
            await asyncio.to_thread(self._make_thumb, photo["full_path"], thumb_path, rotation)
            logger.debug(f"Generated thumbnail for {photo['filename']} with rotation {rotation}°")
            return True
        except Exception as e:
            logger.error(f"Failed to generate thumbnail for {photo['filename']}: {e}")
            return False

    def _make_thumb(self, src, dest, rotation: int = 0):
        """Generate thumbnail with optional rotation applied."""
        with Image.open(src) as img:
            # Apply rotation if needed
            if rotation != 0:
                # PIL rotates counter-clockwise, so we need to negate
                img = img.rotate(-rotation, expand=True)
            
            img.thumbnail((400, 400))
            img.save(dest, "JPEG", quality=80)
