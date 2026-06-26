# Deployment Runbook (GCP)

This runbook describes how to deploy and operate this project on Google Cloud so it can be accessed by a team.

## Scope
- Runtime: Cloud Run
- Infra provisioning: Terraform via `uv run tf-deploy`
- Data: BigQuery datasets via `uv run bq-deploy`
- Public app URLs:
  - `https://<cloud-run-url>/ui`
  - `https://<cloud-run-url>/dev-ui/`

---

## 1) Shared Deployment Steps (Owner)

### Prerequisites
- A GCP project with billing enabled.
- Google Cloud SDK installed and authenticated.
- Python + `uv` installed.
- Terraform available (the repo wraps it via `uv run tf ...`).

### A. Clone and bootstrap
```powershell
cd ADKAgents
uv sync
```

### B. Authenticate and set project
```powershell
gcloud auth login
gcloud auth application-default login
gcloud config set project <YOUR_PROJECT_ID>
```

### C. Configure environment
Create/update `bank_agent/.env` with at least:
```dotenv
GOOGLE_CLOUD_PROJECT=<YOUR_PROJECT_ID>
GOOGLE_CLOUD_LOCATION=global
BQ_DATASET=bank_data
ECOMMERCE_DATASET=ecommerce_data
PRODUCT_ADVISER_DATASET=product_adviser_data
WEBSITE_DOMAIN=<your-domain-if-needed>
MEMBER_EMAIL=user:<owner-or-deployer-email>
```

### D. Deploy BigQuery datasets
```powershell
uv run bq-deploy
```
Expected: datasets/tables created and rows loaded.

### E. Deploy infra + image + Cloud Run
```powershell
uv run tf-deploy
```
This performs:
- Terraform apply (infra)
- Cloud Build image build/push
- Cloud Run deployment
- Prints Cloud Run URL

### F. Verify deployment
```powershell
# replace URL from tf-deploy output
Invoke-RestMethod https://<CLOUD_RUN_URL>/health
```
Open:
- `https://<CLOUD_RUN_URL>/ui`
- `https://<CLOUD_RUN_URL>/dev-ui/`

### G. Share URL with team
Share only the Cloud Run URL for consumers who only need app usage.

### H. Verify public invocation and multi-user readiness
```powershell
# confirm public invoker binding exists
gcloud run services get-iam-policy agent-service --region us-central1 --format="json"

# confirm health endpoint is reachable without auth
Invoke-RestMethod https://<CLOUD_RUN_URL>/health
```
Expected:
- IAM policy includes `roles/run.invoker` for `allUsers`.
- Health returns status `ok` without requiring local gcloud auth.

Note:
- `/ui` uses a per-browser persistent user ID and creates unique sessions per visitor, so multiple teammates can use the same shared URL concurrently.

---

## 2) Consumer Steps (Team Members)

## Option A: Use shared deployed URL (recommended)
No local cloud setup required.

1. Open the shared URL:
- `https://<CLOUD_RUN_URL>/ui`
2. Ask a customer-specific prompt, for example:
- `For James Walker, what account is best for me?`

## Option B: Deploy your own instance (per-clone isolation)
If a team member needs their own environment:

1. Clone repo.
2. Set their own `.env` values in `bank_agent/.env`.
3. Authenticate with their own GCP account.
4. Run:
```powershell
cd ADKAgents
uv sync
uv run bq-deploy
uv run tf-deploy
```
5. Use their own Cloud Run URL.

---

## 3) Troubleshooting and Rollback Commands

### A. Common troubleshooting

### 1. ADC/auth errors
```powershell
gcloud auth login
gcloud auth application-default login
gcloud config set project <YOUR_PROJECT_ID>
```

### 2. BigQuery missing table/dataset errors
```powershell
cd ADKAgents
uv run bq-deploy
```

### 3. Validate runtime data source quickly
```powershell
cd ADKAgents
uv run python -c "import common.banking_data as b; print('project', b.PROJECT_ID); print('bq_dataset', b.BQ_DATASET); print('product_dataset', b.PRODUCT_ADVISER_DATASET); print('customers', len(b.CUSTOMERS)); print('accounts', len(b.ACCOUNTS)); print('transactions', len(b.TRANSACTIONS)); print('products', len(b.PRODUCTS))"
```

### 4. Check Cloud Run service URL/output
```powershell
cd ADKAgents
uv run tf output -raw cloud_run_url
```

### 5. Re-apply infra if drifted
```powershell
cd ADKAgents
uv run tf apply -auto-approve
```

### B. Rollback options

### Option 1: Roll back to previous Cloud Run revision
Use GCP Console:
- Cloud Run -> `agent-service` -> Revisions -> Route traffic back to last known good revision.

CLI alternative:
```powershell
gcloud run services describe agent-service --region us-central1 --format="value(status.traffic)"
# then update traffic to stable revision as needed from console or gcloud
```

### Option 2: Rebuild and redeploy current commit
```powershell
cd ADKAgents
uv run tf-deploy
```

### Option 3: Reset data only
```powershell
cd ADKAgents
uv run bq-destroy
uv run bq-deploy
```

### Option 4: Full teardown (destructive)
```powershell
cd ADKAgents
uv run obliterate
# optional non-interactive:
uv run obliterate --force
```
Then redeploy:
```powershell
uv run tf-deploy
uv run bq-deploy
```

---

## 4) Security Hardening Options for Public Access

Current default in Terraform allows public invocation (`allUsers`) on Cloud Run. For production-like hardening, apply one or more options below.

### Option A: Disable anonymous public access (recommended for controlled access)
In `deploy/main.tf`, replace or remove public invoker binding:
- Current: `member = "allUsers"`
- Replace with specific principals/groups, e.g.:
  - `group:team@yourcompany.com`
  - `serviceAccount:client-sa@project.iam.gserviceaccount.com`

Then apply:
```powershell
cd ADKAgents
uv run tf apply -auto-approve
```

### Option B: Put Cloud Run behind API Gateway / IAP / load balancer
- Enforce auth at edge.
- Add rate limits and API key/JWT policies.
- Restrict who can invoke endpoints.

### Option C: Reduce blast radius via least privilege IAM
- Keep Cloud Run runtime service account with only:
  - `roles/bigquery.dataViewer`
  - `roles/bigquery.jobUser`
  - minimal Vertex Search roles actually needed
- Remove broad roles not required by runtime.

### Option D: Add abuse protection and throttling
- Cloud Armor / API Gateway quota.
- Request size limits.
- Optional WAF rules for suspicious patterns.

### Option E: Secrets and env management
- Do not store sensitive values directly in `.env` in shared repos.
- Use Secret Manager for keys/secrets.
- Rotate credentials periodically.

### Option F: Observability + audit
- Keep `/obs` endpoints internal if they expose sensitive metadata.
- Export logs/traces and set alerts for error spikes, unusual traffic, and cost anomalies.

---

## Recommended Team Operating Model

1. Owner runs a shared environment for demo/staging.
2. Team members consume shared URL for usage/testing.
3. Individual developers deploy personal environments only when needed.
4. Production/public demo should use hardened access controls, not `allUsers` without guardrails.

---

## Quick Command Summary
```powershell
# Deploy data
cd ADKAgents
uv run bq-deploy

# Deploy infra + app
uv run tf-deploy

# App URL
uv run tf output -raw cloud_run_url

# Destroy data
uv run bq-destroy

# Full teardown
uv run obliterate
```
