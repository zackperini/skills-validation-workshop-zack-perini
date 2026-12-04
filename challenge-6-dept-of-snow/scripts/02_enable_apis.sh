#!/usr/bin/env bash
# Step 02: turn on the Google Cloud APIs this challenge uses (no-op if already on).
source "$(dirname "$0")/_common.sh"
log "Enabling APIs in ${PROJECT_ID}"
gcloud config set project "${PROJECT_ID}" >/dev/null
gcloud services enable \
  aiplatform.googleapis.com \
  discoveryengine.googleapis.com \
  storage.googleapis.com \
  cloudbuild.googleapis.com \
  cloudresourcemanager.googleapis.com \
  --project "${PROJECT_ID}"
echo "APIs enabled."
