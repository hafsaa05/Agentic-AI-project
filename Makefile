.PHONY: dev dev-frontend dev-backend build install clean docker-build deploy \
	cloud-setup cloud-status cloud-cost cloud-logs tunnel

# Install all dependencies
install:
	cd frontend && npm install
	$(VENV)/pip install -e .

# Run frontend dev server
dev-frontend:
	cd frontend && npm run dev

# Run backend dev server (uses project venv)
VENV := $(shell cd .. && pwd)/.venv/bin
dev-backend:
	$(VENV)/uvicorn backend.main:app --reload --port 8000

# Run both in parallel
dev:
	@echo "Starting frontend (localhost:5173) and backend (localhost:8000)..."
	$(MAKE) -j2 dev-frontend dev-backend

# Build frontend for production
build:
	cd frontend && npm run build

# Build Docker image
docker-build:
	docker build -t clarimind .

# Deploy via Cloud Build
deploy:
	gcloud builds submit --config=cloudbuild.yaml .

# Clean build artifacts
clean:
	rm -rf frontend/dist frontend/node_modules
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true

# --- Cloud Run (free tier) --- see deploy/cloudrun/README.md

# One-time: enable APIs, arm the billing kill-switch, push secrets from .env.
cloud-setup:
	bash deploy/cloudrun/setup.sh

# Is billing still attached? Prints billingEnabled: false if the switch fired.
cloud-status:
	gcloud billing projects describe $$(gcloud config get-value project)

# Month-to-date spend. Should read 0.
cloud-cost:
	gcloud billing accounts list
	@echo "Detailed breakdown: console.cloud.google.com/billing -> Reports"

# Tail the running service.
cloud-logs:
	gcloud run services logs tail chalkmind --region us-central1

# Public HTTPS URL for the local backend via a Cloudflare quick tunnel.
# Free, no account. Lives only while this process runs. See scripts/tunnel.sh.
tunnel:
	bash scripts/tunnel.sh
