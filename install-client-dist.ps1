# PowerShell script to copy the built client dist folder into the server package

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

$ClientDist = Join-Path $ProjectRoot "photomojo-client\dist"
$ServerStatic = Join-Path $ScriptDir "src\photomojo\static"

Write-Host "Installing client dist to server..."
Write-Host "Source: $ClientDist"
Write-Host "Destination: $ServerStatic"

# Create static directory if it doesn't exist
if (-not (Test-Path $ServerStatic)) {
    New-Item -ItemType Directory -Path $ServerStatic -Force | Out-Null
}

# Copy dist contents to static directory
if (Test-Path $ClientDist) {
    Write-Host "Copying files..."
    Copy-Item -Path "$ClientDist\*" -Destination $ServerStatic -Recurse -Force
    Write-Host "Client dist installed successfully!"
    Write-Host "Static files are now in: $ServerStatic"
} else {
    Write-Host "Error: Client dist directory not found: $ClientDist"
    Write-Host "Please build the client first with: cd photomojo-client; npm run build"
    exit 1
}

