param([string]$Image = "cloud-custodian-poc:local")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$base = (Get-Content -Raw -LiteralPath "base-image.lock").Trim()
if ($base -notmatch '^public\.ecr\.aws/lambda/python@sha256:[0-9a-f]{64}$') {
    throw "An approved pinned Lambda base-image digest is required."
}
docker build --platform linux/amd64 --provenance=false --build-arg "BASE_IMAGE=$base" --tag $Image .
if ($LASTEXITCODE -ne 0) { throw "Local image build failed." }
