# End-to-End Proof Report: Customer Support -> Product Recommendations -> BigQuery

## Scope
This report provides a reproducible proof that:
1. User requests are handled by the customer support agent.
2. Product/account/transaction requests are handed off to product recommendation logic.
3. Data used by this flow is loaded from BigQuery.

## 1) Architecture Call Graph
```mermaid
flowchart TD
    U[User Browser /ui] --> UIChat[/POST /ui/chat/]
    UIChat --> Run[/POST /run/]
    Run --> CSA[cortex_customersupport_agent]
    CSA --> Router[route_customer_request]

    Router -->|product_recommendation| PRPath[generate_customer_recommendation_response]
    Router -->|customer_context/financial/general| DirectPath[customer-support direct tools]

    PRPath --> PRA[product_agent_recommend_from_context]
    PRA --> ProdAgent[cortex_productRecommendations_agent logic]

    ProdAgent --> BD[common/banking_data.py loaders]
    BD --> BQ[(BigQuery datasets)]

    Run --> UIChat --> U
```

## 2) Exact Payload Excerpts
### A. Request reached customer support router
Source: ADKAgents/payload_account.json

```json
"functionCall": {
  "args": {
    "customer_request": "what account is best for me?",
    "customer_name": "James Walker"
  },
  "name": "route_customer_request"
}
```

### B. Router selected product handoff
Source: ADKAgents/payload_account.json

```json
"result": "{\n  \"banking_advisor_agent\": {\n    \"customer_name\": \"James Walker\",\n    \"customer_request\": \"what account is best for me?\",\n    \"detected_intent\": \"product_recommendation\",\n    \"route_used\": \"product_agent_handoff\"\n  }, ... }"
```

### C. Non-product request stayed in customer-support path
Source: ADKAgents/payload_general.json

```json
"result": "{\n  \"banking_advisor_agent\": {\n    \"customer_name\": \"James Walker\",\n    \"customer_request\": \"What is my customer segment and life stage?\",\n    \"detected_intent\": \"customer_context\",\n    \"route_used\": \"advisor_context_tools\"\n  }, ... }"
```

## 3) Code Evidence Map
- App defaults to customer support agent directory:
  - ADKAgents/main.py:16-18
- Custom UI chat proxy forwards to /run:
  - ADKAgents/main.py:110-135
- Customer support imports product recommendation entrypoint:
  - ADKAgents/common/cortex_customersupport/agent.py:8
- Router and route labels:
  - ADKAgents/common/cortex_customersupport/agent.py:355-386
- Product route calls product recommendation function:
  - ADKAgents/common/cortex_customersupport/agent.py:278
- Product recommendation logic and agent identity:
  - ADKAgents/common/cortex_productRemommendations/agent.py:136
  - ADKAgents/common/cortex_productRemommendations/agent.py:236
- BigQuery-first loading in data layer:
  - ADKAgents/common/banking_data.py:17-20
  - ADKAgents/common/banking_data.py:84-96
  - ADKAgents/common/banking_data.py:109-272

## 4) Repeatable Validation Checklist (Demo/Audit)
Run from ADKAgents in PowerShell.

### Step 1: Confirm app health
```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
```
Expected: status = ok.

### Step 2: Confirm BigQuery-backed configuration and loaded records
```powershell
uv run python -c "import common.banking_data as b; print('project', b.PROJECT_ID); print('bq_dataset', b.BQ_DATASET); print('product_dataset', b.PRODUCT_ADVISER_DATASET); print('customers', len(b.CUSTOMERS)); print('accounts', len(b.ACCOUNTS)); print('transactions', len(b.TRANSACTIONS)); print('products', len(b.PRODUCTS))"
```
Expected: non-empty project/dataset names and non-zero counts.

### Step 3: Create session and test product-routing prompt
```powershell
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/ui/session
$body = @{ appName=$session.appName; userId=$session.userId; sessionId=$session.sessionId; text='For James Walker, what account is best for me?' } | ConvertTo-Json -Depth 8
$resp = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/ui/chat -ContentType 'application/json' -Body $body
$resp | ConvertTo-Json -Depth 20
```
Expected proof fields in payload:
- functionCall.name = route_customer_request
- result contains detected_intent = product_recommendation
- result contains route_used = product_agent_handoff

### Step 4: Test non-product prompt
```powershell
$body = @{ appName=$session.appName; userId=$session.userId; sessionId=$session.sessionId; text='For James Walker, what is my customer segment and life stage?' } | ConvertTo-Json -Depth 8
$resp = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8080/ui/chat -ContentType 'application/json' -Body $body
$resp | ConvertTo-Json -Depth 20
```
Expected proof fields in payload:
- result contains detected_intent = customer_context
- result contains route_used = advisor_context_tools

### Step 5: Archive evidence artifacts
- Save responses to files as done in:
  - ADKAgents/payload_account.json
  - ADKAgents/payload_transactions.json
  - ADKAgents/payload_product.json
  - ADKAgents/payload_general.json

## Audit Conclusion Template
Use this sentence in audits:
"Validated that user prompts enter cortex_customersupport_agent, are routed by route_customer_request, invoke product recommendation path for product/account/transaction intents, and use BigQuery-backed datasets through common/banking_data.py loaders."
