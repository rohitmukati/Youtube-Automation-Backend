#!/usr/bin/env bash
# Registers the ECS task definitions with the new image and rolls the services over.
#
#   deploy/ecs/deploy.sh <image-uri>
#
# Needs (set by the workflow): AWS_REGION, ECS_CLUSTER, BACKEND_SECRET_ARN, FRONTEND_URL,
# API_URL, R2_ACCOUNT_ID, R2_BUCKET_NAME, SMTP_USERNAME, and AWS credentials.
#
# A service that does not exist yet is skipped with a warning (the task definition is still
# registered), so the very first run works before the services are created in the console.
set -euo pipefail

IMAGE="${1:?usage: deploy.sh <image-uri>}"
SERVICES=(api worker-uploads worker-general beat)
PREFIX="hubbly-dev"

export IMAGE
AWS_ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export AWS_ACCOUNT_ID
VARS='${IMAGE} ${AWS_ACCOUNT_ID} ${AWS_REGION} ${BACKEND_SECRET_ARN} ${FRONTEND_URL} ${API_URL} ${R2_ACCOUNT_ID} ${R2_BUCKET_NAME} ${SMTP_USERNAME}'

work="$(mktemp -d)"
declare -A TASKDEF

for svc in "${SERVICES[@]}"; do
  envsubst "$VARS" < "deploy/ecs/task-definition-${svc}.json" > "${work}/${svc}.json"
  if grep -q '\${' "${work}/${svc}.json"; then
    echo "::error::unreplaced \${...} placeholder in task-definition-${svc}.json"
    grep -n '\${' "${work}/${svc}.json"
    exit 1
  fi
  TASKDEF[$svc]="$(aws ecs register-task-definition \
    --cli-input-json "file://${work}/${svc}.json" \
    --query taskDefinition.taskDefinitionArn --output text)"
  echo "registered ${TASKDEF[$svc]}"
done

deployed=()
for svc in "${SERVICES[@]}"; do
  name="${PREFIX}-${svc}"
  status="$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$name" \
    --query 'services[0].status' --output text)"
  if [ "$status" != "ACTIVE" ]; then
    echo "::warning::service ${name} does not exist yet (status: ${status}); task definition registered only"
    continue
  fi
  aws ecs update-service --cluster "$ECS_CLUSTER" --service "$name" \
    --task-definition "${TASKDEF[$svc]}" --query 'service.serviceName' --output text
  deployed+=("$svc")
done

if [ "${#deployed[@]}" -eq 0 ]; then
  echo "No service to update."
  exit 0
fi

names=()
for svc in "${deployed[@]}"; do names+=("${PREFIX}-${svc}"); done
echo "Waiting for: ${names[*]}"
aws ecs wait services-stable --cluster "$ECS_CLUSTER" --services "${names[@]}"

# "stable" also happens after a rollback, so check that the NEW task definition is live.
failed=0
for svc in "${deployed[@]}"; do
  name="${PREFIX}-${svc}"
  row="$(aws ecs describe-services --cluster "$ECS_CLUSTER" --services "$name" \
    --query "services[0].deployments[?status=='PRIMARY'] | [0].[taskDefinition, rolloutState]" --output text)"
  td="$(echo "$row" | cut -f1)"; state="$(echo "$row" | cut -f2)"
  if [ "$td" = "${TASKDEF[$svc]}" ] && [ "$state" = "COMPLETED" ]; then
    echo "OK   ${name} -> ${td}"
  else
    echo "::error::${name} is on ${td} (${state}), expected ${TASKDEF[$svc]}. Rolled back? Check the ECS events and CloudWatch logs."
    failed=1
  fi
done
exit "$failed"
