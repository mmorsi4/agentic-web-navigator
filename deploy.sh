#!/usr/bin/env bash
# Deploy UI Navigator to Google Cloud Run
# Prerequisites: gcloud CLI authenticated, project set, Docker installed
#
# Usage: ./deploy.sh <PROJECT_ID> <REGION> <GEMINI_API_KEY>

set -euo pipefail

PROJECT_ID="${1:?Usage: ./deploy.sh <PROJECT_ID> <REGION> <GEMINI_API_KEY>}"
REGION="${2:-us-central1}"
GEMINI_API_KEY="${3:?Must provide GEMINI_API_KEY}"

BACKEND_IMAGE="gcr.io/${PROJECT_ID}/ui-navigator-backend"
FRONTEND_IMAGE="gcr.io/${PROJECT_ID}/ui-navigator-frontend"

echo "=== Building and pushing backend ==="
docker build -t "${BACKEND_IMAGE}" ./backend
docker push "${BACKEND_IMAGE}"

echo "=== Deploying backend to Cloud Run ==="
gcloud run deploy ui-navigator-backend \
  --image "${BACKEND_IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --set-env-vars "GEMINI_API_KEY=${GEMINI_API_KEY}" \
  --set-env-vars "GEMINI_MODEL=gemini-2.5-flash" \
  --memory 1Gi \
  --timeout 300 \
  --concurrency 10

BACKEND_URL=$(gcloud run services describe ui-navigator-backend \
  --region "${REGION}" \
  --format "value(status.url)")

echo "Backend URL: ${BACKEND_URL}"

echo "=== Building frontend with backend URL ==="
# Update nginx config to point to Cloud Run backend
sed "s|http://backend:8000|${BACKEND_URL}|g" \
  frontend/nginx.conf > frontend/nginx-cloudrun.conf

docker build -t "${FRONTEND_IMAGE}" ./frontend

echo "=== Deploying frontend to Cloud Run ==="
docker push "${FRONTEND_IMAGE}"
gcloud run deploy ui-navigator-frontend \
  --image "${FRONTEND_IMAGE}" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --memory 256Mi

FRONTEND_URL=$(gcloud run services describe ui-navigator-frontend \
  --region "${REGION}" \
  --format "value(status.url)")

echo ""
echo "=== Deployment Complete ==="
echo "Frontend: ${FRONTEND_URL}"
echo "Backend:  ${BACKEND_URL}"
echo "API Health: ${BACKEND_URL}/api/health"
