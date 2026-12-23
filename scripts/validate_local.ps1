$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$python = ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Create the local Python environment first." }
$env:AWS_EC2_METADATA_DISABLED = "true"
function Confirm-ExitCode {
    if ($LASTEXITCODE -ne 0) { throw "Local validation failed (exit $LASTEXITCODE)." }
}
& $python -m scripts.publish_policies validate
Confirm-ExitCode
& $python -m unittest discover -s tests -v
Confirm-ExitCode
& $python -m scripts.build_reporter
Confirm-ExitCode
& $python -m scripts.preview
Confirm-ExitCode
terraform fmt -check -recursive infra
Confirm-ExitCode
foreach ($module in @("common", "engine", "fixtures", "cicd")) {
    terraform "-chdir=infra/$module" init -backend=false -input=false -no-color
    Confirm-ExitCode
    terraform "-chdir=infra/$module" validate -no-color
    Confirm-ExitCode
    terraform "-chdir=infra/$module" test -no-color
    Confirm-ExitCode
}
