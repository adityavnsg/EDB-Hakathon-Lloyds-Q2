## Plan: Product Adviser Sample BigQuery Dataset

Create a new BigQuery sample dataset through the existing YAML-driven deploy pipeline so it can be reproducibly created, reset, and destroyed with the starter-kit commands. Keep scope to dataset creation only (no agent code wiring).

**Steps**
1. Validate runtime prerequisites and credentials setup: confirm Google Cloud auth works locally and that ADKAgents/bank_agent/.env has GOOGLE_CLOUD_PROJECT plus a dedicated dataset env var for the adviser dataset (recommended: PRODUCT_ADVISER_DATASET). This avoids collisions with BQ_DATASET/ECOMMERCE_DATASET.
2. Define the sample data contract for product advising before authoring YAML: identify tables and columns needed for advising use cases (for example: product catalog, eligibility rules, pricing/rates/fees, and FAQ snippets if needed). Keep datatypes compatible with loader usage (STRING, INTEGER, FLOAT, BOOLEAN, DATE, TIMESTAMP).
3. Add one new dataset YAML under ADKAgents/datasets using dataset: ${PRODUCT_ADVISER_DATASET} and table blocks with schema plus seed_data or seed_file (never both in one table). Use seed_data for tiny examples; use seed_file for larger fixtures.
4. If using seed files, add newline-delimited JSON fixtures under ADKAgents/bq_seed and verify each JSON object matches schema names/types exactly. *parallel with step 3 once schema stabilizes*
5. Run deployment from ADKAgents with uv run bq-deploy to create the dataset/tables and load data. This command deploys all YAML datasets, so ensure PRODUCT_ADVISER_DATASET is present in .env before running.
6. Validate in BigQuery: verify the new dataset exists, row counts match expected seed counts, and sample SELECTs return realistic adviser data. Re-run uv run bq-deploy to confirm idempotent reset behavior (WRITE_TRUNCATE semantics).
7. Document operational lifecycle for the team: how to reset (uv run bq-deploy), how to remove all starter datasets (uv run bq-destroy), and the caution that destroy removes all datasets declared in ADKAgents/datasets/*.yaml.

**Relevant files**
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\ADKAgents\deploy\bq_deploy.py — Reuse load_dataset_configs, interpolate, and load_from_inline/load_from_file behavior to shape YAML and seeding choices.
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\ADKAgents\datasets\ecommerce.yaml — Use as the closest template for product-centric tables and inline seed_data style.
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\ADKAgents\datasets\bank.yaml — Use as template when seed_file is preferred over inline rows.
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\ADKAgents\deploy\tf_run.py — Confirms .env source location and env loading behavior used by deployment scripts.
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\ADKAgents\setup_env.py — Note: setup prompts do not include ECOMMERCE_DATASET/PRODUCT_ADVISER_DATASET by default; add new env vars manually in ADKAgents/bank_agent/.env.
- c:\Users\Admin\edb-hackathon\EDB-Hackathon-Starter\README.md — Align with starter-kit conventions and command usage communicated to the team.

**Verification**
1. Environment verification: confirm ADKAgents/bank_agent/.env contains GOOGLE_CLOUD_PROJECT and PRODUCT_ADVISER_DATASET with non-empty values.
2. Deploy verification: run uv run bq-deploy from ADKAgents and confirm console output includes creation/loading for the new dataset tables.
3. Data verification: query each adviser table in BigQuery UI (or CLI) for row counts and spot-check key fields used by advising scenarios.
4. Reset verification: run uv run bq-deploy again and confirm seed data resets cleanly without schema drift.
5. Cleanup verification (optional): run uv run bq-destroy only when a full cleanup is intended, then confirm datasets are removed.

**Decisions**
- In scope: create a repeatable sample BigQuery dataset for product-adviser experimentation.
- Out of scope: tool/query code updates, agent prompt updates, and Vertex AI Search indexing changes.
- Naming decision: use a dedicated env variable PRODUCT_ADVISER_DATASET instead of overloading BQ_DATASET.

**Further Considerations**
1. Data realism level recommendation: start with 20-100 rows per table for meaningful adviser responses without heavy fixture maintenance.
2. Governance recommendation: avoid PII in seed fixtures; use synthetic customer/product attributes only.
3. Team workflow recommendation: keep one YAML per logical dataset so bq-deploy and bq-destroy behavior remains predictable.