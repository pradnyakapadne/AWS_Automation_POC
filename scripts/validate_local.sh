#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
export AWS_EC2_METADATA_DISABLED=true
.venv/bin/python -m scripts.publish_policies validate
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m scripts.build_reporter
.venv/bin/python -m scripts.preview
terraform fmt -check -recursive infra
for module in common engine fixtures cicd; do
    terraform -chdir="infra/$module" init -backend=false -input=false -no-color
    terraform -chdir="infra/$module" validate -no-color
    terraform -chdir="infra/$module" test -no-color
done
