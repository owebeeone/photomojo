#!/bin/bash
# Script to copy the built client dist folder into the server package

set -e

# Get the script directory
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
PROJECT_ROOT="$( cd "$SCRIPT_DIR/.." && pwd )"

CLIENT_DIST="$PROJECT_ROOT/photomojo-client/dist"
SERVER_STATIC="$SCRIPT_DIR/src/photomojo/static"

echo "Installing client dist to server..."
echo "Source: $CLIENT_DIST"
echo "Destination: $SERVER_STATIC"

# Create static directory if it doesn't exist
mkdir -p "$SERVER_STATIC"

# Copy dist contents to static directory
if [ -d "$CLIENT_DIST" ]; then
    echo "Copying files..."
    cp -r "$CLIENT_DIST"/* "$SERVER_STATIC/"
    echo "Client dist installed successfully!"
    echo "Static files are now in: $SERVER_STATIC"
else
    echo "Error: Client dist directory not found: $CLIENT_DIST"
    echo "Please build the client first with: cd photomojo-client && npm run build"
    exit 1
fi

