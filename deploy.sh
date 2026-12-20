#!/usr/bin/env bash
# Deploy everything. Re-run after any change; only what changed is updated.
#   ./deploy.sh
#   ./deploy.sh AlertEmail=you@example.com EmailReader=ENABLED     # settings are remembered
set -euo pipefail
cd "$(dirname "$0")"
REGION=us-west-2; export AWS_DEFAULT_REGION=$REGION AWS_PAGER=""
STACK=internship-tracker
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
[ "$ACCOUNT" = 463363156626 ] || { echo "Signed in to account $ACCOUNT, not the project account."; exit 1; }
ARTIFACTS=internship-tracker-artifacts-$ACCOUNT

echo "1/4 Build"
rm -rf build function.zip && mkdir build
cp -R tracker companies.json build/ && find build -name __pycache__ -prune -exec rm -rf {} +
(cd build && zip -qr ../function.zip .)
aws s3api head-bucket --bucket "$ARTIFACTS" 2>/dev/null ||
  aws s3api create-bucket --bucket "$ARTIFACTS" --create-bucket-configuration LocationConstraint=$REGION >/dev/null

echo "2/4 Collector code"
aws lambda update-function-code --function-name internship-tracker --zip-file fileb://function.zip --query CodeSha256 --output text
aws lambda wait function-updated-v2 --function-name internship-tracker

echo "3/4 Stack (CloudFront makes the first deploy take several minutes)"
aws cloudformation package --template-file infra/stack.yaml --s3-bucket "$ARTIFACTS" --output-template-file build/packaged.yaml >/dev/null
aws cloudformation deploy --template-file build/packaged.yaml --stack-name $STACK --capabilities CAPABILITY_IAM \
  --no-fail-on-empty-changeset ${@:+--parameter-overrides "$@"}

echo "4/4 Dashboard"
out() { aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
cp -R web build/web
printf 'window.CONFIG = {api: "%s", auth: "%s", clientId: "%s"};\n' "$(out ApiUrl)" "$(out AuthUrl)" "$(out ClientId)" > build/web/config.js
aws s3 sync build/web "s3://$(out SiteBucket)" --delete --only-show-errors
aws cloudfront create-invalidation --distribution-id "$(out DistributionId)" --paths "/*" --query Invalidation.Status --output text
echo "Dashboard: $(out DashboardUrl)"
