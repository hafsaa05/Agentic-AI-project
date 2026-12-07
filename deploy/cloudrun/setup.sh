#!/usr/bin/env bash
# One-time bootstrap for the free-tier Cloud Run deployment.
#
#   bash deploy/cloudrun/setup.sh
#
# Idempotent: every step checks for the resource before creating it, so a rerun
# after a failure is safe.
#
# Order matters. The budget kill-switch goes in BEFORE the service does, so
# there is never a window where the project can bill without a stop attached.
set -euo pipefail

PROJECT_ID="${PROJECT_ID:-triple-nectar-468111-n2}"
REGION="${REGION:-us-central1}"          # free-tier eligible region
REPO="${REPO:-chalkmind}"
BUDGET_USD="${BUDGET_USD:-1}"            # unlink billing past this
TOPIC="${TOPIC:-billing-killswitch}"
BUDGET_NAME="${BUDGET_NAME:-sirjee-hard-stop}"

say() { printf '\n==> %s\n' "$*"; }

gcloud config set project "$PROJECT_ID" >/dev/null

BILLING_ACCOUNT="$(gcloud billing projects describe "$PROJECT_ID" \
  --format='value(billingAccountName)' | sed 's|billingAccounts/||')"
if [[ -z "$BILLING_ACCOUNT" ]]; then
  echo "No billing account linked to $PROJECT_ID." >&2
  echo "Link one in the console first — Cloud Run cannot deploy without it," >&2
  echo "even to use the free tier." >&2
  exit 1
fi
if [[ "$(gcloud billing projects describe "$PROJECT_ID"         --format='value(billingEnabled)')" != "True" ]]; then
  echo "Billing account $BILLING_ACCOUNT is linked to $PROJECT_ID but DISABLED." >&2
  echo "Enable it (console -> Billing -> link project) and rerun. Cloud Run" >&2
  echo "cannot deploy without it, even for the free tier." >&2
  exit 1
fi
say "Billing account: $BILLING_ACCOUNT (enabled)"

say "Enabling APIs"
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  cloudfunctions.googleapis.com \
  cloudbilling.googleapis.com \
  billingbudgets.googleapis.com \
  pubsub.googleapis.com \
  eventarc.googleapis.com

# --- kill-switch ------------------------------------------------------------
say "Pub/Sub topic for budget notifications"
gcloud pubsub topics describe "$TOPIC" >/dev/null 2>&1 \
  || gcloud pubsub topics create "$TOPIC"

say "Deploying billing kill-switch function"
gcloud functions deploy billing-killswitch \
  --gen2 \
  --runtime python312 \
  --region "$REGION" \
  --source deploy/cloudrun/killswitch \
  --entry-point stop_billing \
  --trigger-topic "$TOPIC" \
  --set-env-vars "TARGET_PROJECT_ID=$PROJECT_ID" \
  --max-instances 1 \
  --memory 256Mi

# The function runs as the project's compute service account by default. To
# unlink billing it needs billing.projectManager ON THE BILLING ACCOUNT, which
# is a different resource from the project — project-level IAM will not do.
FN_SA="$(gcloud functions describe billing-killswitch --gen2 --region "$REGION" \
  --format='value(serviceConfig.serviceAccountEmail)')"
say "Granting billing.projectManager to $FN_SA"
gcloud billing accounts add-iam-policy-binding "$BILLING_ACCOUNT" \
  --member="serviceAccount:$FN_SA" \
  --role='roles/billing.projectManager'

say "Creating \$${BUDGET_USD} budget wired to the kill-switch"
if ! gcloud billing budgets list --billing-account="$BILLING_ACCOUNT" \
      --format='value(displayName)' | grep -qx "$BUDGET_NAME"; then
  gcloud billing budgets create \
    --billing-account="$BILLING_ACCOUNT" \
    --display-name="$BUDGET_NAME" \
    --budget-amount="${BUDGET_USD}USD" \
    --filter-projects="projects/$PROJECT_ID" \
    --threshold-rule=percent=0.5 \
    --threshold-rule=percent=0.9 \
    --threshold-rule=percent=1.0 \
    --notifications-rule-pubsub-topic="projects/$PROJECT_ID/topics/$TOPIC"
else
  echo "Budget '$BUDGET_NAME' already exists, leaving it alone."
fi

# --- registry ---------------------------------------------------------------
say "Artifact Registry repo"
gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 \
  || gcloud artifacts repositories create "$REPO" \
       --repository-format=docker --location "$REGION" \
       --description="Sir Jee AI container images"

# Images are billed by storage past 0.5 GB. Keep only the newest few.
say "Cleanup policy: keep 3 most recent images"
POLICY_FILE="$(mktemp)"
cat > "$POLICY_FILE" <<'JSON'
[
  {
    "name": "keep-recent",
    "action": {"type": "Keep"},
    "mostRecentVersions": {"keepCount": 3}
  },
  {
    "name": "delete-old",
    "action": {"type": "Delete"},
    "condition": {"olderThan": "7d"}
  }
]
JSON
gcloud artifacts repositories set-cleanup-policies "$REPO" \
  --location "$REGION" --policy="$POLICY_FILE" --no-dry-run
rm -f "$POLICY_FILE"

# --- secrets ----------------------------------------------------------------
# Read from the local .env so the deploy does not silently fall back to
# config.py defaults — MONGODB_URI would become mongodb://localhost:27017 and
# JWT_SECRET would become the literal string "change-this-in-production".
say "Secrets from .env"
REQUIRED=(GOOGLE_API_KEY GOOGLE_API_KEY_2 GOOGLE_API_KEY_3 MONGODB_URI JWT_SECRET
          ANTHROPIC_API_KEY GROQ_API_KEY ADMIN_PASSWORD RECAPTCHA_SECRET_KEY
          LANGFUSE_SECRET_KEY LANGFUSE_PUBLIC_KEY)

for name in "${REQUIRED[@]}"; do
  value="$(grep -E "^${name}=" .env 2>/dev/null | head -1 | cut -d= -f2- | sed 's/^"//;s/"$//' || true)"
  if [[ -z "$value" ]]; then
    echo "  ! $name missing from .env — creating empty placeholder."
    value=""
  fi
  if ! gcloud secrets describe "$name" >/dev/null 2>&1; then
    gcloud secrets create "$name" --replication-policy=automatic
  fi
  printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  echo "  ok $name"
done

PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
RUN_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
say "Granting secret access to $RUN_SA"
for name in "${REQUIRED[@]}"; do
  gcloud secrets add-iam-policy-binding "$name" \
    --member="serviceAccount:$RUN_SA" \
    --role='roles/secretmanager.secretAccessor' >/dev/null
done

say "Done. Kill-switch armed at \$${BUDGET_USD}. Deploy with:  make deploy"
