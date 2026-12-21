#!/bin/bash
# Runs ON the EC2 instance, invoked explicitly as `bash infra/deploy.sh` (never relying on a
# shebang: AWS-RunShellScript's outer commands run under sh). The caller is responsible for
# `git reset --hard` BEFORE invoking this script, as a separate command -- doing it here, inside
# the script bash is actively reading off disk, risks bash reading a half-replaced file.
#
# The instance's own IAM role already has ssm:GetParameter on /learncode/* (see
# terraform/main.tf's instance_inline policy), so secrets are read locally here and never pass
# through GitHub Actions or its logs.
set -euxo pipefail

cd /opt/learncode

region="$(curl -fsS -H 'X-aws-ec2-metadata-token: '"$(curl -fsS -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)" http://169.254.169.254/latest/meta-data/placement/region)"
param() { aws ssm get-parameter --region "$region" --name "$1" --with-decryption --query Parameter.Value --output text; }
# Like param(), but "" rather than a failed deploy when the parameter does not exist yet -- for a
# feature the app already runs fine without (see app/contact.py's own 503 for an unset key), so a
# deploy must not start failing the day this is added, only once someone actually goes looking for it.
optional_param() { aws ssm get-parameter --region "$region" --name "$1" --with-decryption --query Parameter.Value --output text 2>/dev/null || echo ""; }

export LEARNCODE_DATABASE_URL="$(param /learncode/database_url)"
export LEARNCODE_BASE_URL="$(param /learncode/base_url)"
export LEARNCODE_SECRET_KEY="$(param /learncode/learncode_secret_key)"
export GITHUB_CLIENT_ID="$(param /learncode/github_client_id)"
export GITHUB_CLIENT_SECRET="$(param /learncode/github_client_secret)"
export DEEPSEEK_API_KEY="$(param /learncode/deepseek_api_key)"
export RESEND_API_KEY="$(optional_param /learncode/resend_api_key)"
export CONTACT_FROM_EMAIL="$(optional_param /learncode/contact_from_email)"

cd infra
docker compose build
docker compose up -d backend caddy

# The build cache is what filled the disk before the EBS resize; prune it on every deploy instead
# of letting it accumulate again.
docker image prune -af
docker builder prune -af
