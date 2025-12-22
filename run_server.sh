#!/bin/bash
export PHOTOMOJO_LIB_PATH="./library"
export PHOTOMOJO_CACHE_PATH="./cache"
# Add src to pythonpath for dev mode running without install
export PYTHONPATH=$PYTHONPATH:$(pwd)/src

# Create dummy library if it doesn't exist for demo purposes
mkdir -p ./library
if [ -z "$(ls -A ./library)" ]; then
   echo "Creating dummy image for testing..."
   # Create a small red square jpg
   echo "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA=" | base64 -d > ./library/test_image.jpg
fi

echo "Starting Photomojo Server..."
python3 -m photomojo.server
