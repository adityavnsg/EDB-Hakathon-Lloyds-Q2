# End-to-End Prompt Pack (Exact Prompts)

Use these prompts in order with your coding agent to rebuild this project flow end-to-end.

## Prompt 1: Project Setup and Run Baseline
Create and validate a runnable ADK service from this repo structure. Do not redesign architecture. Keep FastAPI + ADK wiring. Ensure app runs on port 8080 and /health returns ok.

## Prompt 2: BigQuery Dataset Variables and Auth Readiness
Set up environment loading so the app uses GOOGLE_CLOUD_PROJECT, BQ_DATASET, and PRODUCT_ADVISER_DATASET from bank_agent/.env. Validate ADC and print effective project/dataset values at runtime.

## Prompt 3: Build Product Adviser Bank Datasets
Create dataset definitions and seed integration so customers, accounts, and transactions are deployable to BigQuery. Use JSON seed files in bq_seed and YAML in datasets. Keep existing schemas backward compatible.

## Prompt 4: Deploy BigQuery Data
Run deployment for datasets in datasets/*.yaml and verify row counts are loaded. Report loaded counts per table.

## Prompt 5: BigQuery-First Data Access with CSV Fallback
In common/banking_data.py implement BigQuery-first loaders for customers, accounts, transactions, and products, but keep CSV fallback logic. Normalize BigQuery date/datetime/decimal values before model parsing.

## Prompt 6: Customer Support Agent Routing
Implement deterministic routing in common/cortex_customersupport/agent.py:
- Route account, transactions, product recommendation requests to product handoff.
- Route non-product questions to direct customer support tools.
- Return route metadata fields detected_intent and route_used.

## Prompt 7: Product Recommendation Agent Integration
Ensure customer support agent calls product recommendation logic from common/cortex_productRemommendations/agent.py via product_agent_recommend_from_context using customer_profile and customer_insights handoff.

## Prompt 8: Server Defaults to Customer Support Agent
In main.py set ADK agents_dir default to common/cortex_customersupport so this is the first/primary app served.

## Prompt 9: Polished Custom UI
Create a polished custom UI at /ui while retaining /dev-ui:
- Add web/index.html with responsive modern chat layout.
- Add /ui/session endpoint to create session.
- Add /ui/chat endpoint to proxy messages to /run.
- Keep compatibility with ADK response payload shapes.

## Prompt 10: Fix UI Response Parsing
Update frontend parser to support payload variants: array, value, events, data. Extract latest model text reliably. If model text missing, show function response result fallback.

## Prompt 11: End-to-End Runtime Validation
Run live checks and capture proof payloads:
- account request
- transactions request
- product suggestion request
- general context request
Save outputs to payload_account.json, payload_transactions.json, payload_product.json, payload_general.json.

## Prompt 12: Architecture and Evidence Report
Generate PROOF_REPORT.md containing:
1. Mermaid call graph from /ui to /run to customer support routing to product recommendation to BigQuery data layer.
2. Exact payload excerpts proving route_customer_request and route_used outcomes.
3. Repeatable demo/audit checklist with expected evidence points.

## Prompt 13: Smoke Test Command
Run this smoke test and report output:
uv run python -c "import common.banking_data as b; print('project', b.PROJECT_ID); print('bq_dataset', b.BQ_DATASET); print('product_dataset', b.PRODUCT_ADVISER_DATASET); print('customers', len(b.CUSTOMERS)); print('accounts', len(b.ACCOUNTS)); print('transactions', len(b.TRANSACTIONS)); print('products', len(b.PRODUCTS))"

## Prompt 14: Final Acceptance Criteria
Validate and report pass/fail for:
- /health returns ok
- /ui loads and returns model answers
- product/account/transactions prompts route to product_agent_handoff
- general context prompt routes to advisor_context_tools
- data loads from BigQuery when fallback CSV files are absent

## Single-shot Master Prompt (Optional)
Build this repo end-to-end with these requirements:
- Use FastAPI + ADK, default app cortex_customersupport.
- Integrate BigQuery-first data loading with CSV fallback in common/banking_data.py.
- Support customer support routing and product recommendation handoff.
- Ensure account/transaction/product intents use product handoff; non-product intents use direct support path.
- Add polished custom UI at /ui with /ui/session and /ui/chat proxying to /run.
- Fix frontend parser for all ADK payload shapes and prevent No model text returned false fallback.
- Produce payload evidence files and a PROOF_REPORT.md with call graph, payload excerpts, and repeatable audit checklist.
- Run smoke tests and provide final validation summary.
