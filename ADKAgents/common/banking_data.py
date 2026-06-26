import csv
import datetime
import decimal
import logging
import os
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv
from google.cloud import bigquery
from pydantic import BaseModel

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent

load_dotenv(PROJECT_ROOT / "bank_agent" / ".env")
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


def _load_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        logger.warning("CSV file not found at %s", path)
        return []

    try:
        with open(path, "r", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    except Exception as exc:
        logger.error("Failed to load CSV %s: %s", path, exc)
        return []


def _bq_client() -> bigquery.Client:
    return bigquery.Client(project=PROJECT_ID if PROJECT_ID else None)


def _normalize_value(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    if isinstance(value, decimal.Decimal):
        return float(value)
    return value


def _load_from_bq(sql: str) -> list[dict]:
    try:
        rows = _bq_client().query(sql).result()
        return [
            {key: _normalize_value(value) for key, value in dict(row.items()).items()}
            for row in rows
        ]
    except Exception as exc:
        logger.warning("BigQuery load failed, falling back to CSV: %s", exc)
        return []


def load_customers() -> list[CustomerRecord]:
    dataset = PRODUCT_ADVISER_DATASET or BQ_DATASET
    if dataset:
        rows = _load_from_bq(f"""
            SELECT
              customer_id,
              customer_name,
              age,
              city,
              occupation,
              annual_income,
              risk_appetite,
              relationship_tenure_years,
              segment
            FROM `{dataset}.customers`
        """)
        if rows:
            return [CustomerRecord(**row) for row in rows]

    rows = _load_csv(PROJECT_ROOT / "data" / "customers.csv")
    return [
        CustomerRecord(
            customer_id=row["customer_id"],
            customer_name=row["customer_name"],
            age=int(row["age"]),
            city=row["city"],
            occupation=row["occupation"],
            annual_income=float(row["annual_income"]),
            risk_appetite=row["risk_appetite"],
            relationship_tenure_years=int(row["relationship_tenure_years"]),
            segment=row["segment"],
        )
        for row in rows
    ]


def load_accounts() -> list[AccountRecord]:
    dataset = PRODUCT_ADVISER_DATASET or BQ_DATASET
    if dataset:
        rows = _load_from_bq(f"""
            SELECT
              account_id,
              customer_id,
              account_type,
              balance,
              monthly_fee,
              interest_rate,
              status,
              opened_date
            FROM `{dataset}.accounts`
        """)
        if rows:
            return [AccountRecord(**row) for row in rows]

    rows = _load_csv(PROJECT_ROOT / "data" / "accounts.csv")
    return [
        AccountRecord(
            account_id=row["account_id"],
            customer_id=row["customer_id"],
            account_type=row["account_type"],
            balance=float(row["balance"]),
            monthly_fee=float(row["monthly_fee"]),
            interest_rate=float(row["interest_rate"]),
            status=row["status"],
            opened_date=row["opened_date"],
        )
        for row in rows
    ]


def load_transactions() -> list[TransactionRecord]:
    dataset = PRODUCT_ADVISER_DATASET or BQ_DATASET
    if dataset:
        rows = _load_from_bq(f"""
            SELECT
              transaction_id,
              customer_id,
              account_id,
              transaction_date,
              description,
              category,
              amount,
              direction
            FROM `{dataset}.transactions`
        """)
        if rows:
            return [TransactionRecord(**row) for row in rows]

    rows = _load_csv(PROJECT_ROOT / "data" / "transactions.csv")
    return [
        TransactionRecord(
            transaction_id=row["transaction_id"],
            customer_id=row["customer_id"],
            account_id=row["account_id"],
            transaction_date=row["transaction_date"],
            description=row["description"],
            category=row["category"],
            amount=float(row["amount"]),
            direction=row["direction"],
        )
        for row in rows
    ]


def load_products() -> list[ProductRecord]:
    dataset = PRODUCT_ADVISER_DATASET
    if dataset:
        rows = _load_from_bq(f"""
            SELECT
                p.product_id,
                p.product_name,
                LOWER(REPLACE(p.product_type, ' ', '_')) AS product_type,
                COALESCE(CAST(p.apr AS FLOAT64), 0.0) AS interest_rate,
                CAST(p.monthly_fee AS FLOAT64) AS monthly_fee,
                CASE
                    WHEN LOWER(p.product_type) LIKE '%savings%' OR LOWER(p.product_type) LIKE '%isa%' THEN 'instant_access'
                    WHEN LOWER(p.product_type) LIKE '%mortgage%' THEN 'long_term'
                    WHEN LOWER(p.product_type) LIKE '%credit%' THEN 'revolving'
                    ELSE 'instant_access'
                END AS access_type,
                CAST(p.minimum_deposit AS FLOAT64) AS min_balance,
                COALESCE(r.min_income, 0.0) AS min_income,
                FALSE AS requires_premier,
                COALESCE(r.benefits, 'General banking value') AS benefits,
                CASE
                    WHEN p.risk_level = 'Low' THEN 'Conservative savers'
                    WHEN p.risk_level = 'Medium' THEN 'Balanced customers'
                    ELSE 'Growth-oriented customers'
                END AS ideal_for
            FROM `{dataset}.product_catalog` p
            LEFT JOIN (
                SELECT
                    product_id,
                    MAX(IF(condition_name = 'salary_inflow_monthly', threshold_value, NULL)) AS min_income,
                    STRING_AGG(rationale, '|' ORDER BY recommendation_score DESC) AS benefits
                FROM `{dataset}.advisory_rules`
                GROUP BY product_id
            ) r ON r.product_id = p.product_id
        """)
        if rows:
            return [ProductRecord(**row) for row in rows]

    rows = _load_csv(PROJECT_ROOT / "data" / "products.csv")
    return [
        ProductRecord(
            product_id=row["product_id"],
            product_name=row["product_name"],
            product_type=row["product_type"],
            interest_rate=float(row["interest_rate"]),
            monthly_fee=float(row["monthly_fee"]),
            access_type=row["access_type"],
            min_balance=float(row["min_balance"]),
            min_income=float(row["min_income"]),
            requires_premier=row["requires_premier"].strip().lower() == "true",
            benefits=row["benefits"],
            ideal_for=row["ideal_for"],
        )
        for row in rows
    ]


CUSTOMERS = load_customers()
ACCOUNTS = load_accounts()
TRANSACTIONS = load_transactions()
PRODUCTS = load_products()


def find_customer(customer_name: str) -> CustomerRecord | None:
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


def life_stage(age: int) -> str:
    if age < 30:
        return "early career"
    if age < 45:
        return "established professional"
    if age < 60:
        return "mid-life wealth builder"
    return "pre-retirement"


def customer_accounts(customer_id: str) -> list[AccountRecord]:
    return [account for account in ACCOUNTS if account.customer_id == customer_id and account.status == "active"]


def customer_transactions(customer_id: str) -> list[TransactionRecord]:
    return [transaction for transaction in TRANSACTIONS if transaction.customer_id == customer_id]


def monthly_income(transactions: list[TransactionRecord]) -> float:
    salary_credits = [tx.amount for tx in transactions if tx.direction == "credit" and tx.category == "salary"]
    return sum(salary_credits) / len(salary_credits) if salary_credits else 0.0


def monthly_spend(transactions: list[TransactionRecord]) -> float:
    debit_amounts = [abs(tx.amount) for tx in transactions if tx.direction == "debit"]
    return sum(debit_amounts) / 3 if debit_amounts else 0.0


def savings_contribution(transactions: list[TransactionRecord]) -> float:
    savings_transfers = [
        abs(tx.amount) for tx in transactions if tx.direction == "debit" and tx.category == "savings_transfer"
    ]
    return sum(savings_transfers) / 3 if savings_transfers else 0.0


def spend_by_category(transactions: list[TransactionRecord]) -> dict[str, float]:
    spend = defaultdict(float)
    for tx in transactions:
        if tx.direction == "debit":
            spend[tx.category] += abs(tx.amount)
    return dict(sorted(spend.items(), key=lambda item: item[1], reverse=True))


def total_balance(accounts: list[AccountRecord]) -> float:
    return sum(account.balance for account in accounts)


def liquid_balance(accounts: list[AccountRecord]) -> float:
    liquid_types = {"current_account", "savings_account", "offset_account"}
    return sum(account.balance for account in accounts if account.account_type in liquid_types)


def premier_opportunity(customer: CustomerRecord, accounts: list[AccountRecord]) -> bool:
    return customer.annual_income >= 100000 or total_balance(accounts) >= 75000


def profile_payload(customer: CustomerRecord) -> dict[str, object]:
    accounts = customer_accounts(customer.customer_id)
    account_mix = Counter(account.account_type for account in accounts)
    return {
        "customer_id": customer.customer_id,
        "customer_name": customer.customer_name,
        "city": customer.city,
        "occupation": customer.occupation,
        "life_stage": life_stage(customer.age),
        "segment": customer.segment,
        "risk_appetite": customer.risk_appetite,
        "relationship_tenure_years": customer.relationship_tenure_years,
        "annual_income": customer.annual_income,
        "active_accounts": len(accounts),
        "account_mix": dict(account_mix),
        "total_balance": round(total_balance(accounts), 2),
        "liquid_balance": round(liquid_balance(accounts), 2),
        "premier_opportunity": premier_opportunity(customer, accounts),
    }


def insight_payload(customer: CustomerRecord) -> dict[str, object]:
    accounts = customer_accounts(customer.customer_id)
    transactions = customer_transactions(customer.customer_id)
    income = monthly_income(transactions)
    spend = monthly_spend(transactions)
    savings = savings_contribution(transactions)
    savings_ratio_value = (savings / income) if income else 0.0
    spend_map = spend_by_category(transactions)
    top_categories = list(spend_map.items())[:3]
    liquidity_cover_months = (liquid_balance(accounts) / spend) if spend else 0.0

    signals = []
    opportunities = []

    if savings_ratio_value >= 0.15:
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

    if premier_opportunity(customer, accounts):
        opportunities.append("Customer meets a premier or relationship-managed proposition threshold.")

    return {
        "monthly_salary_inflow": round(income, 2),
        "average_monthly_spend": round(spend, 2),
        "average_monthly_savings_transfer": round(savings, 2),
        "savings_ratio": f"{savings_ratio_value * 100:.1f}%",
        "liquidity_cover_months": round(liquidity_cover_months, 1),
        "spending_patterns": [
            {"category": category, "amount": round(amount, 2)} for category, amount in top_categories
        ],
        "financial_signals": signals,
        "opportunities": opportunities,
    }


def build_customer_context(customer_name: str) -> dict[str, object] | None:
    customer = find_customer(customer_name)
    if not customer:
        return None

    return {
        "customer_profile": profile_payload(customer),
        "customer_insights": insight_payload(customer),
    }


def list_customers_summary() -> list[dict[str, object]]:
    return [
        {
            "customer_name": customer.customer_name,
            "segment": customer.segment,
            "occupation": customer.occupation,
            "annual_income": customer.annual_income,
            "city": customer.city,
        }
        for customer in CUSTOMERS
    ]