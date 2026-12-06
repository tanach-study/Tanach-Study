#!/usr/bin/env bash
# Read-only inventory of an AWS account, for planning a Terraform import.
#
# Run it in AWS CloudShell (already signed in, no keys needed):
#   bash aws-inventory.sh                  # us-east-1 only
#   bash aws-inventory.sh us-east-1 us-west-2
#
# It only calls list/describe/get-*-metadata APIs and writes JSON to
# ./aws-inventory-<account>/ and a .tar.gz next to it. It does NOT read S3
# objects, SSM/Secrets Manager values, Lambda code or environment variables,
# EC2 user data, or database contents. CloudFront origin custom header values
# are blanked. Skim the output before sharing it anyway.
set -uo pipefail

REGIONS=("$@")
[ ${#REGIONS[@]} -eq 0 ] && REGIONS=(us-east-1)

ACCOUNT=$(aws sts get-caller-identity --query Account --output text) || exit 1
OUT="aws-inventory-${ACCOUNT}"
mkdir -p "$OUT"
ERRORS="$OUT/_errors.txt"
: >"$ERRORS"

# run <file> <aws args...>: save JSON, note failures and carry on.
run() {
  local file=$1
  shift
  if ! aws "$@" --output json >"$OUT/$file.json" 2>>"$ERRORS.tmp"; then
    echo "FAILED: $file ($*)" >>"$ERRORS"
    sed 's/^/  /' "$ERRORS.tmp" >>"$ERRORS"
    rm -f "$OUT/$file.json"
  fi
  rm -f "$ERRORS.tmp"
}

echo "Account $ACCOUNT, regions: ${REGIONS[*]}"

# ---- Global services -------------------------------------------------------
G="global"
mkdir -p "$OUT/$G"
run "$G/identity" sts get-caller-identity
run "$G/iam-account-summary" iam get-account-summary
run "$G/iam-users" iam list-users
run "$G/iam-groups" iam list-groups
run "$G/iam-roles" iam list-roles
run "$G/iam-customer-policies" iam list-policies --scope Local
run "$G/iam-instance-profiles" iam list-instance-profiles
run "$G/iam-oidc-providers" iam list-open-id-connect-providers
run "$G/iam-saml-providers" iam list-saml-providers
run "$G/iam-account-aliases" iam list-account-aliases

# Attached/inline policies per role and user (names only; policy documents
# for customer-managed policies are fetched below).
for role in $(aws iam list-roles --query 'Roles[].RoleName' --output text 2>/dev/null); do
  run "$G/iam-role-$role-attached" iam list-attached-role-policies --role-name "$role"
  run "$G/iam-role-$role-inline" iam list-role-policies --role-name "$role"
done
for user in $(aws iam list-users --query 'Users[].UserName' --output text 2>/dev/null); do
  run "$G/iam-user-$user-attached" iam list-attached-user-policies --user-name "$user"
  run "$G/iam-user-$user-inline" iam list-user-policies --user-name "$user"
  # Key metadata only (id, status, dates), never secrets.
  run "$G/iam-user-$user-access-keys" iam list-access-keys --user-name "$user"
done
for arn in $(aws iam list-policies --scope Local --query 'Policies[].Arn' --output text 2>/dev/null); do
  v=$(aws iam get-policy --policy-arn "$arn" --query Policy.DefaultVersionId --output text 2>/dev/null)
  name=${arn##*/}
  run "$G/iam-policy-$name" iam get-policy-version --policy-arn "$arn" --version-id "$v"
done

run "$G/route53-zones" route53 list-hosted-zones
for zone in $(aws route53 list-hosted-zones --query 'HostedZones[].Id' --output text 2>/dev/null); do
  z=${zone##*/}
  run "$G/route53-records-$z" route53 list-resource-record-sets --hosted-zone-id "$z"
done
run "$G/route53-domains" route53domains list-domains --region us-east-1

# CloudFront: blank origin custom header values (they can hold shared secrets).
if aws cloudfront list-distributions --output json >"$OUT/$G/cloudfront-distributions.json" 2>>"$ERRORS"; then
  if command -v jq >/dev/null; then
    jq 'walk(if type == "object" and has("HeaderValue") then .HeaderValue = "REDACTED" else . end)' \
      "$OUT/$G/cloudfront-distributions.json" >"$OUT/$G/cloudfront-distributions.tmp" &&
      mv "$OUT/$G/cloudfront-distributions.tmp" "$OUT/$G/cloudfront-distributions.json"
  else
    rm -f "$OUT/$G/cloudfront-distributions.json"
    echo "SKIPPED: cloudfront (jq missing, cannot redact)" >>"$ERRORS"
  fi
else
  echo "FAILED: cloudfront list-distributions" >>"$ERRORS"
fi
run "$G/cloudfront-oacs" cloudfront list-origin-access-controls
run "$G/cloudfront-cache-policies" cloudfront list-cache-policies --type custom
run "$G/cloudfront-origin-request-policies" cloudfront list-origin-request-policies --type custom
run "$G/cloudfront-response-headers-policies" cloudfront list-response-headers-policies --type custom
run "$G/cloudfront-functions" cloudfront list-functions

# S3 is global for listing, regional per bucket. Settings only, never objects.
run "$G/s3-buckets" s3api list-buckets
for b in $(aws s3api list-buckets --query 'Buckets[].Name' --output text 2>/dev/null); do
  d="$G/s3-$b"
  mkdir -p "$OUT/$d"
  for call in get-bucket-location get-bucket-versioning get-bucket-encryption \
    get-bucket-policy get-public-access-block get-bucket-tagging \
    get-bucket-lifecycle-configuration get-bucket-cors get-bucket-website \
    get-bucket-logging get-bucket-ownership-controls get-bucket-policy-status; do
    # Missing config returns an error for most of these; that is normal.
    aws s3api "$call" --bucket "$b" --output json >"$OUT/$d/${call#get-}.json" 2>/dev/null ||
      rm -f "$OUT/$d/${call#get-}.json"
  done
done

# Cost by service for the last 3 full months: shows which services are in use.
START=$(date -u -d '3 months ago' +%Y-%m-01)
END=$(date -u +%Y-%m-01)
run "$G/cost-by-service" ce get-cost-and-usage --region us-east-1 \
  --time-period "Start=$START,End=$END" --granularity MONTHLY \
  --metrics UnblendedCost --group-by Type=DIMENSION,Key=SERVICE

# ---- Regional services -----------------------------------------------------
for r in "${REGIONS[@]}"; do
  d="$r"
  mkdir -p "$OUT/$d"
  R=(--region "$r")
  echo "Region $r"

  # EC2 and networking. describe-instances omits user data.
  run "$d/ec2-instances" ec2 describe-instances "${R[@]}"
  run "$d/ec2-volumes" ec2 describe-volumes "${R[@]}"
  run "$d/ec2-snapshots-owned" ec2 describe-snapshots --owner-ids self "${R[@]}"
  run "$d/ec2-images-owned" ec2 describe-images --owners self "${R[@]}"
  run "$d/ec2-addresses" ec2 describe-addresses "${R[@]}"
  run "$d/ec2-key-pairs" ec2 describe-key-pairs "${R[@]}"
  run "$d/ec2-security-groups" ec2 describe-security-groups "${R[@]}"
  run "$d/ec2-vpcs" ec2 describe-vpcs "${R[@]}"
  run "$d/ec2-subnets" ec2 describe-subnets "${R[@]}"
  run "$d/ec2-route-tables" ec2 describe-route-tables "${R[@]}"
  run "$d/ec2-internet-gateways" ec2 describe-internet-gateways "${R[@]}"
  run "$d/ec2-nat-gateways" ec2 describe-nat-gateways "${R[@]}"
  run "$d/ec2-vpc-endpoints" ec2 describe-vpc-endpoints "${R[@]}"
  run "$d/ec2-network-acls" ec2 describe-network-acls "${R[@]}"
  run "$d/ec2-launch-templates" ec2 describe-launch-templates "${R[@]}"

  # Load balancers, certificates.
  run "$d/elbv2-load-balancers" elbv2 describe-load-balancers "${R[@]}"
  run "$d/elbv2-target-groups" elbv2 describe-target-groups "${R[@]}"
  run "$d/acm-certificates" acm list-certificates "${R[@]}"

  # Databases.
  run "$d/rds-instances" rds describe-db-instances "${R[@]}"
  run "$d/rds-clusters" rds describe-db-clusters "${R[@]}"
  run "$d/rds-subnet-groups" rds describe-db-subnet-groups "${R[@]}"
  run "$d/rds-parameter-groups" rds describe-db-parameter-groups "${R[@]}"
  run "$d/rds-snapshots" rds describe-db-snapshots "${R[@]}"
  run "$d/dynamodb-tables" dynamodb list-tables "${R[@]}"
  run "$d/elasticache-clusters" elasticache describe-cache-clusters "${R[@]}"

  # Containers, functions (no env vars, no code), queues, topics.
  run "$d/ecr-repositories" ecr describe-repositories "${R[@]}"
  run "$d/ecs-clusters" ecs list-clusters "${R[@]}"
  run "$d/lambda-functions" lambda list-functions "${R[@]}" \
    --query 'Functions[].{FunctionName:FunctionName,Runtime:Runtime,Handler:Handler,Role:Role,MemorySize:MemorySize,Timeout:Timeout,LastModified:LastModified}'
  run "$d/sqs-queues" sqs list-queues "${R[@]}"
  run "$d/sns-topics" sns list-topics "${R[@]}"
  run "$d/events-rules" events list-rules "${R[@]}"
  run "$d/firehose-streams" firehose list-delivery-streams "${R[@]}"

  # Config and monitoring metadata. SSM: names/types only, no values.
  run "$d/ssm-parameter-names" ssm describe-parameters "${R[@]}" \
    --query 'Parameters[].{Name:Name,Type:Type,LastModifiedDate:LastModifiedDate}'
  run "$d/secretsmanager-secret-names" secretsmanager list-secrets "${R[@]}" \
    --query 'SecretList[].{Name:Name,ARN:ARN,LastChangedDate:LastChangedDate}'
  run "$d/kms-aliases" kms list-aliases "${R[@]}"
  run "$d/logs-groups" logs describe-log-groups "${R[@]}"
  run "$d/cloudwatch-alarms" cloudwatch describe-alarms "${R[@]}"
  run "$d/cloudformation-stacks" cloudformation describe-stacks "${R[@]}" \
    --query 'Stacks[].{StackName:StackName,StackStatus:StackStatus,CreationTime:CreationTime}'
  run "$d/wafv2-web-acls" wafv2 list-web-acls --scope REGIONAL "${R[@]}"

  # Everything that has tags, across services: a cross-check for gaps.
  run "$d/tagged-resources" resourcegroupstaggingapi get-resources "${R[@]}"
done

# WAF for CloudFront lives only in us-east-1.
run "$G/wafv2-cloudfront-web-acls" wafv2 list-web-acls --scope CLOUDFRONT --region us-east-1

[ -s "$ERRORS" ] || rm -f "$ERRORS"
tar czf "$OUT.tar.gz" "$OUT"
echo
echo "Done: $OUT.tar.gz ($(du -h "$OUT.tar.gz" | cut -f1))"
[ -f "$ERRORS" ] && echo "Some calls failed (often 'not subscribed' or 'access denied'): see $ERRORS"
echo "In CloudShell use Actions > Download file and enter: $OUT.tar.gz"
