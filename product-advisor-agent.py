import json
import logging
import os
from collections import Counter, defaultdict

from dotenv import load_dotenv
from google.adk.agents.llm_agent import LlmAgent
from google.adk.tools import FunctionTool
from google.cloud import bigquery
from pydantic import BaseModel

from common.cortex_client import build_cortex_litellm_model

logger = logging.getLogger(__name__)

load_dotenv()
PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "")
BQ_DATASET = os.getenv("BQ_DATASET", "")
PRODUCT_ADVISER_DATASET = os.getenv("PRODUCT_ADVISER_DATASET", "")


class CustomerRecord(BaseModel):
    customer_id: str
    customer_name: str
    age: int
    city: str
    occupation: str
    annual_income: float
    risk_appetite: str
    relationship_tenure_years: int
    segment: str


class AccountRecord(BaseModel):
    account_id: str
    customer_id: str
    account_type: str
    balance: float
    monthly_fee: float
    interest_rate: float
    status: str
    opened_date: str


class TransactionRecord(BaseModel):
    transaction_id: str
    customer_id: str
    account_id: str
    transaction_date: str
    description: str
    category: str
    amount: float
    direction: str


class ProductRecord(BaseModel):
    product_id: str
    product_name: str
    product_type: str
    interest_rate: float
    monthly_fee: float
    access_type: str
    min_balance: float
    min_income: float
    requires_premier: bool
    benefits: str
    ideal_for: str


def _bq_client() -> bigquery.Client:
    return bigquery.Client(project=PROJECT_ID if PROJECT_ID else None)


def _load_from_bq(sql: str) -> list[dict]:
    try:
        client = _bq_client()
        rows = client.query(sql).result()
        return [dict(row.items()) for row in rows]
    except Exception as exc:
        logger.error("BigQuery query failed: %s", exc)
        return []


def load_customers() -> list[CustomerRecord]:
        if not BQ_DATASET:
                logger.warning("BQ_DATASET is not set. No customer data loaded.")
                return []

        rows = _load_from_bq(f"""
                SELECT
                    c.customer_id,
                    c.name AS customer_name,
                    CAST(c.age AS INT64) AS age,
                    c.postcode AS city,
                    "Unknown" AS occupation,
                    COALESCE(inc.monthly_salary * 12, 0.0) AS annual_income,
                    "moderate" AS risk_appetite,
                    1 AS relationship_tenure_years,
                    CASE
                        WHEN c.age < 30 THEN "Emerging"
                        WHEN c.age < 45 THEN "Growth"
                        WHEN c.age < 60 THEN "Affluent"
                        ELSE "Retirement"
                    END AS segment
                FROM `{BQ_DATASET}.customers` c
                LEFT JOIN (
                    SELECT
                        a.customer_id,
                        AVG(t.amount) AS monthly_salary
                    FROM `{BQ_DATASET}.accounts` a
                    JOIN `{BQ_DATASET}.transactions` t ON t.account_id = a.account_id
                    WHERE LOWER(t.type) = "credit"
                        AND LOWER(t.description) LIKE "%salary%"
                    GROUP BY a.customer_id
                ) inc ON inc.customer_id = c.customer_id
        """)

        return [CustomerRecord(**row) for row in rows]


def load_accounts() -> list[AccountRecord]:
    if not BQ_DATASET:
        logger.warning("BQ_DATASET is not set. No account data loaded.")
        return []

    rows = _load_from_bq(f"""
        SELECT
          a.account_id,
          a.customer_id,
          LOWER(REPLACE(a.product_type, " ", "_")) AS account_type,
          CAST(a.balance AS FLOAT64) AS balance,
          0.0 AS monthly_fee,
          0.0 AS interest_rate,
          "active" AS status,
          "2024-01-01" AS opened_date
        FROM `{BQ_DATASET}.accounts` a
    """)

    return [AccountRecord(**row) for row in rows]


def load_transactions() -> list[TransactionRecord]:
        if not BQ_DATASET:
                logger.warning("BQ_DATASET is not set. No transaction data loaded.")
                return []

        rows = _load_from_bq(f"""
                SELECT
                    CONCAT(
                        t.account_id, "-",
                        CAST(ROW_NUMBER() OVER (PARTITION BY t.account_id ORDER BY t.date, t.description) AS STRING)
                    ) AS transaction_id,
                    a.customer_id,
                    t.account_id,
                    t.date AS transaction_date,
                    t.description,
                    CASE
                        WHEN LOWER(t.description) LIKE "%salary%" THEN "salary"
                        WHEN LOWER(t.description) LIKE "%rent%" THEN "rent"
                        WHEN LOWER(t.description) LIKE "%supermarket%" THEN "groceries"
                        WHEN LOWER(t.description) LIKE "%gym%" THEN "fitness"
                        WHEN LOWER(t.description) LIKE "%mortgage%" THEN "housing"
                        WHEN LOWER(t.description) LIKE "%transfer%" THEN "savings_transfer"
                        ELSE "other"
                    END AS category,
                    CAST(t.amount AS FLOAT64) AS amount,
                    LOWER(t.type) AS direction
                FROM `{BQ_DATASET}.transactions` t
                JOIN `{BQ_DATASET}.accounts` a ON a.account_id = t.account_id
        """)

        return [TransactionRecord(**row) for row in rows]


def load_products() -> list[ProductRecord]:
        if not PRODUCT_ADVISER_DATASET:
                logger.warning("PRODUCT_ADVISER_DATASET is not set. No product data loaded.")
                return []

        rows = _load_from_bq(f"""
                SELECT
                    p.product_id,
                    p.product_name,
                    LOWER(REPLACE(p.product_type, " ", "_")) AS product_type,
                    COALESCE(CAST(p.apr AS FLOAT64), 0.0) AS interest_rate,
                    CAST(p.monthly_fee AS FLOAT64) AS monthly_fee,
                    CASE
                        WHEN LOWER(p.product_type) LIKE "%savings%" OR LOWER(p.product_type) LIKE "%isa%" THEN "instant_access"
                        WHEN LOWER(p.product_type) LIKE "%mortgage%" THEN "long_term"
                        WHEN LOWER(p.product_type) LIKE "%credit%" THEN "revolving"
                        ELSE "instant_access"
                    END AS access_type,
                    CAST(p.minimum_deposit AS FLOAT64) AS min_balance,
                    COALESCE(r.min_income, 0.0) AS min_income,
                    FALSE AS requires_premier,
                    COALESCE(r.benefits, "General banking value") AS benefits,
                    CASE
                        WHEN p.risk_level = "Low" THEN "Conservative savers"
                        WHEN p.risk_level = "Medium" THEN "Balanced customers"
                        ELSE "Growth-oriented customers"
                    END AS ideal_for
                FROM `{PRODUCT_ADVISER_DATASET}.product_catalog` p
                LEFT JOIN (
                    SELECT
                        product_id,
                        MAX(IF(condition_name = "salary_inflow_monthly", threshold_value, NULL)) AS min_income,
                        STRING_AGG(rationale, "|" ORDER BY recommendation_score DESC) AS benefits
                    FROM `{PRODUCT_ADVISER_DATASET}.advisory_rules`
                    GROUP BY product_id
                ) r ON r.product_id = p.product_id
        """)

        return [ProductRecord(**row) for row in rows]


CUSTOMERS = load_customers()
ACCOUNTS = load_accounts()
TRANSACTIONS = load_transactions()
PRODUCTS = load_products()


def _find_customer(customer_name: str) -> CustomerRecord | None:
    if not customer_name.strip():
        return None

    exact_match = None
    partial_matches = []
    search_name = customer_name.strip().lower()
    for customer in CUSTOMERS:
        name = customer.customer_name.lower()
        if name == search_name:
            exact_match = customer
            break
        if search_name in name:
            partial_matches.append(customer)

    if exact_match:
        return exact_match
    if len(partial_matches) == 1:
        return partial_matches[0]
    return None


def _life_stage(age: int) -> str:
    if age < 30:
        return "early career"
    if age < 45:
        return "established professional"
    if age < 60:
        return "mid-life wealth builder"
    return "pre-retirement"


def _customer_accounts(customer_id: str) -> list[AccountRecord]:
    return [account for account in ACCOUNTS if account.customer_id == customer_id and account.status == "active"]


def _customer_transactions(customer_id: str) -> list[TransactionRecord]:
    return [transaction for transaction in TRANSACTIONS if transaction.customer_id == customer_id]


def _monthly_income(customer_transactions: list[TransactionRecord]) -> float:
    salary_credits = [tx.amount for tx in customer_transactions if tx.direction == "credit" and tx.category == "salary"]
    return sum(salary_credits) / len(salary_credits) if salary_credits else 0.0


def _monthly_spend(customer_transactions: list[TransactionRecord]) -> float:
    debit_amounts = [abs(tx.amount) for tx in customer_transactions if tx.direction == "debit"]
    return sum(debit_amounts) / 3 if debit_amounts else 0.0


def _savings_contribution(customer_transactions: list[TransactionRecord]) -> float:
    savings_transfers = [
        abs(tx.amount) for tx in customer_transactions if tx.direction == "debit" and tx.category == "savings_transfer"
    ]
    return sum(savings_transfers) / 3 if savings_transfers else 0.0


def _spend_by_category(customer_transactions: list[TransactionRecord]) -> dict[str, float]:
    spend = defaultdict(float)
    for tx in customer_transactions:
        if tx.direction == "debit":
            spend[tx.category] += abs(tx.amount)
    return dict(sorted(spend.items(), key=lambda item: item[1], reverse=True))


def _total_balance(customer_accounts: list[AccountRecord]) -> float:
    return sum(account.balance for account in customer_accounts)


def _liquid_balance(customer_accounts: list[AccountRecord]) -> float:
    liquid_types = {"current_account", "savings_account", "offset_account"}
    return sum(account.balance for account in customer_accounts if account.account_type in liquid_types)


def _premier_opportunity(customer: CustomerRecord, customer_accounts: list[AccountRecord]) -> bool:
    return customer.annual_income >= 100000 or _total_balance(customer_accounts) >= 75000


def _profile_payload(customer: CustomerRecord) -> dict[str, object]:
    customer_accounts = _customer_accounts(customer.customer_id)
    total_balance = _total_balance(customer_accounts)
    account_mix = Counter(account.account_type for account in customer_accounts)

    return {
        "customer_id": customer.customer_id,
        "customer_name": customer.customer_name,
        "city": customer.city,
        "occupation": customer.occupation,
        "life_stage": _life_stage(customer.age),
        "segment": customer.segment,
        "risk_appetite": customer.risk_appetite,
        "relationship_tenure_years": customer.relationship_tenure_years,
        "annual_income": customer.annual_income,
        "active_accounts": len(customer_accounts),
        "account_mix": dict(account_mix),
        "total_balance": round(total_balance, 2),
        "liquid_balance": round(_liquid_balance(customer_accounts), 2),
        "premier_opportunity": _premier_opportunity(customer, customer_accounts),
    }


def _insight_payload(customer: CustomerRecord) -> dict[str, object]:
    customer_accounts = _customer_accounts(customer.customer_id)
    customer_transactions = _customer_transactions(customer.customer_id)
    monthly_income = _monthly_income(customer_transactions)
    monthly_spend = _monthly_spend(customer_transactions)
    savings_contribution = _savings_contribution(customer_transactions)
    savings_ratio = (savings_contribution / monthly_income) if monthly_income else 0.0
    spend_map = _spend_by_category(customer_transactions)
    top_categories = list(spend_map.items())[:3]
    liquidity_cover_months = (_liquid_balance(customer_accounts) / monthly_spend) if monthly_spend else 0.0

    signals = []
    opportunities = []

    if savings_ratio >= 0.15:
        signals.append("Strong savings discipline with more than 15% of salary moved into savings.")
    else:
        signals.append("Savings behaviour is below the 15% target, suggesting room for automated savings nudges.")
        opportunities.append("Offer an instant-access saver with goal tracking to increase monthly savings.")

    if liquidity_cover_months >= 6:
        signals.append("Healthy liquidity buffer covering more than six months of spend.")
    elif liquidity_cover_months >= 3:
        signals.append("Reasonable cash buffer, but not yet at a premium emergency-fund position.")
    else:
        signals.append("Low liquid buffer relative to spending, indicating short-term cashflow sensitivity.")
        opportunities.append("Consider a cashflow support product or low-fee buffer product.")

    if top_categories:
        largest_category, largest_amount = top_categories[0]
        signals.append(f"Largest spending category is {largest_category} at {largest_amount:.2f} across the observed period.")

    if _premier_opportunity(customer, customer_accounts):
        opportunities.append("Customer meets a premier or relationship-managed proposition threshold.")

    return {
        "monthly_salary_inflow": round(monthly_income, 2),
        "average_monthly_spend": round(monthly_spend, 2),
        "average_monthly_savings_transfer": round(savings_contribution, 2),
        "savings_ratio": f"{savings_ratio * 100:.1f}%",
        "liquidity_cover_months": round(liquidity_cover_months, 1),
        "spending_patterns": [
            {"category": category, "amount": round(amount, 2)} for category, amount in top_categories
        ],
        "financial_signals": signals,
        "opportunities": opportunities,
    }


def _product_keywords(text: str) -> set[str]:
    words = text.lower().replace(",", " ").replace(".", " ").split()
    return set(words)


def _score_product(
    product: ProductRecord,
    customer: CustomerRecord,
    customer_accounts: list[AccountRecord],
    insights: dict[str, object],
    customer_request: str,
) -> tuple[float, list[str]]:
    total_balance = _total_balance(customer_accounts)
    monthly_income = float(insights["monthly_salary_inflow"])
    liquidity_cover = float(insights["liquidity_cover_months"])
    keywords = _product_keywords(customer_request)
    score = 0.0
    reasons = []

    if monthly_income < product.min_income:
        return -1.0, ["Income does not meet the product threshold."]
    if total_balance < product.min_balance:
        return -1.0, ["Balance does not meet the product threshold."]
    if product.requires_premier and not _premier_opportunity(customer, customer_accounts):
        return -1.0, ["Customer does not currently qualify for the premier proposition."]

    if product.product_type == "savings" and {"saving", "savings", "interest", "rate"} & keywords:
        score += 30
        reasons.append("Matches the customer's savings and rate preferences.")
    if product.access_type == "instant_access" and {"flexible", "access", "money"} & keywords:
        score += 25
        reasons.append("Provides flexible access to funds.")
    if product.monthly_fee == 0 and {"no", "fees", "fee", "monthly"} & keywords:
        score += 20
        reasons.append("No monthly fee aligns with the stated requirement.")
    if product.interest_rate > 0:
        score += product.interest_rate * 8
        reasons.append(f"Offers an interest rate of {product.interest_rate:.2f}%.")
    if product.product_type == "premier" and _premier_opportunity(customer, customer_accounts):
        score += 18
        reasons.append("Customer qualifies for a higher-value relationship proposition.")
    if product.product_type == "overdraft" and liquidity_cover < 3:
        score += 22
        reasons.append("Helps protect the customer from short-term cashflow pressure.")
    if product.product_type == "credit_card" and "travel" in keywords:
        score += 18
        reasons.append("Travel-related benefits match the request.")
    if product.product_type == "current_account" and product.monthly_fee == 0:
        score += 8
        reasons.append("Can reduce day-to-day account servicing costs.")

    if customer.risk_appetite == "conservative" and product.access_type == "fixed_term":
        score += 6
        reasons.append("Suitable for a conservative customer who can lock funds for yield.")

    if not reasons:
        reasons.append("General fit based on eligibility and current banking profile.")
        score += 5

    return score, reasons


def list_sample_customers() -> str:
    """List the synthetic customer profiles available to the product recommendations agent."""
    if not CUSTOMERS:
        return "No customer data available."

    customers = [
        {
            "customer_name": customer.customer_name,
            "segment": customer.segment,
            "occupation": customer.occupation,
            "annual_income": customer.annual_income,
            "city": customer.city,
        }
        for customer in CUSTOMERS
    ]
    return json.dumps({"available_customers": customers}, indent=2)


def customer_agent_assess_profile(customer_name: str) -> str:
    """Assess a customer's profile, balances, segment, and relationship opportunity."""
    customer = _find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."

    return json.dumps({"customer_agent": _profile_payload(customer)}, indent=2)


def insight_agent_analyze_transactions(customer_name: str) -> str:
    """Analyze transaction behaviour, spending patterns, savings signals, and opportunities."""
    customer = _find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."

    return json.dumps({"insight_agent": _insight_payload(customer)}, indent=2)


def product_agent_recommend_products(customer_name: str, customer_request: str = "") -> str:
    """Recommend eligible banking products based on customer profile, transactions, and stated needs."""
    customer = _find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."

    customer_accounts = _customer_accounts(customer.customer_id)
    insights = _insight_payload(customer)
    scored_products = []
    for product in PRODUCTS:
        score, reasons = _score_product(product, customer, customer_accounts, insights, customer_request)
        if score < 0:
            continue
        scored_products.append(
            {
                "product_id": product.product_id,
                "product_name": product.product_name,
                "product_type": product.product_type,
                "score": round(score, 2),
                "interest_rate": product.interest_rate,
                "monthly_fee": product.monthly_fee,
                "access_type": product.access_type,
                "benefits": product.benefits.split("|"),
                "reasons": reasons[:3],
            }
        )

    scored_products.sort(key=lambda item: item["score"], reverse=True)
    return json.dumps(
        {
            "product_agent": {
                "customer_name": customer.customer_name,
                "customer_request": customer_request,
                "recommended_products": scored_products[:3],
            }
        },
        indent=2,
    )


def experience_agent_generate_plan(customer_name: str, customer_request: str = "") -> str:
    """Generate a personalised, customer-facing recommendation summary and next-best actions."""
    customer = _find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."

    profile = _profile_payload(customer)
    insights = _insight_payload(customer)
    recommendations = json.loads(product_agent_recommend_products(customer_name, customer_request))
    top_products = recommendations["product_agent"]["recommended_products"]

    talking_points = [
        f"Position the conversation around {profile['life_stage']} needs and {profile['segment']} servicing expectations.",
        f"Reference the customer's {insights['savings_ratio']} savings ratio and {insights['liquidity_cover_months']} months of liquidity cover.",
    ]
    if profile["premier_opportunity"]:
        talking_points.append("Offer a relationship review because the customer qualifies for a premier-style proposition.")
    if top_products:
        talking_points.append(f"Lead with {top_products[0]['product_name']} as the strongest fit.")

    return json.dumps(
        {
            "experience_agent": {
                "customer_name": customer.customer_name,
                "customer_request": customer_request,
                "personalised_message": (
                    f"For {customer.customer_name}, prioritise products that improve value without adding friction. "
                    f"The customer currently shows {insights['financial_signals'][0].lower()}"
                ),
                "next_best_actions": talking_points,
            }
        },
        indent=2,
    )


def run_product_recommendation_workflow(customer_name: str, customer_request: str = "") -> str:
    """Run the full retail banking recommendation workflow across profiling, insights, products, and experience."""
    customer = _find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."

    profile = _profile_payload(customer)
    insights = _insight_payload(customer)
    customer_accounts = _customer_accounts(customer.customer_id)

    scored_products = []
    for product in PRODUCTS:
        score, reasons = _score_product(product, customer, customer_accounts, insights, customer_request)
        if score < 0:
            continue
        scored_products.append(
            {
                "product_name": product.product_name,
                "product_type": product.product_type,
                "score": round(score, 2),
                "interest_rate": product.interest_rate,
                "monthly_fee": product.monthly_fee,
                "access_type": product.access_type,
                "reasons": reasons[:3],
            }
        )
    scored_products.sort(key=lambda item: item["score"], reverse=True)

    workflow = {
        "workflow": "product_recommendations",
        "customer_request": customer_request,
        "customer_agent": profile,
        "insight_agent": insights,
        "product_agent": {
            "recommended_products": scored_products[:3],
        },
        "experience_agent": {
            "personalised_summary": (
                f"Recommend products that match {customer.customer_name}'s balance position, cashflow habits, and stated needs."
            ),
            "delivery_notes": [
                "Explain why each recommendation is relevant to the customer's recent transaction behaviour.",
                "Lead with fee transparency, access terms, and rate benefits.",
                "Offer a follow-up action such as account opening, savings setup, or relationship review.",
            ],
        },
    }
    return json.dumps(workflow, indent=2)


list_customers_tool = FunctionTool(list_sample_customers)
customer_profile_tool = FunctionTool(customer_agent_assess_profile)
transaction_insights_tool = FunctionTool(insight_agent_analyze_transactions)
product_recommendation_tool = FunctionTool(product_agent_recommend_products)
experience_plan_tool = FunctionTool(experience_agent_generate_plan)
workflow_tool = FunctionTool(run_product_recommendation_workflow)

root_agent = LlmAgent(
    name="cortex_productRecommendations_agent",
    model=build_cortex_litellm_model(),
    instruction=(
        "You are a retail banking product recommendation orchestrator. "
        "Your job is to deliver a personalised customer experience by coordinating four visible specialist roles: "
        "customer agent, insight agent, product agent, and experience agent.\n\n"
        "When the user asks for an end-to-end recommendation, use the run_product_recommendation_workflow tool first. "
        "When the user wants a deeper view, use the specialist tools individually.\n\n"
        "Focus on:\n"
        "- Analysing customer balances, income, and account mix\n"
        "- Generating insights from transaction patterns and savings behaviour\n"
        "- Recommending the best-fit banking products with transparent reasoning\n"
        "- Delivering a personalised customer-facing plan and next-best actions\n\n"
        "Always explain which specialist role produced each insight, highlight eligibility constraints, and keep the output structured."
    ),
    tools=[
        list_customers_tool,
        customer_profile_tool,
        transaction_insights_tool,
        product_recommendation_tool,
        experience_plan_tool,
        workflow_tool,
    ],
)
 