import json
 
from google.adk.agents.llm_agent import LlmAgent
from google.adk.tools import FunctionTool
 
from common.banking_data import (
    PRODUCTS,
    ProductRecord,
    build_customer_context,
    find_customer,
    insight_payload,
    list_customers_summary,
    profile_payload,
)
from common.cortex_client import build_cortex_litellm_model
 
 
def _product_keywords(text: str) -> set[str]:
    words = text.lower().replace(",", " ").replace(".", " ").split()
    return set(words)
 
 
def _score_product(
    product: ProductRecord,
    customer_profile: dict[str, object],
    customer_insights: dict[str, object],
    customer_request: str,
) -> tuple[float, list[str]]:
    customer_total_balance = float(customer_profile["total_balance"])
    monthly_income = float(customer_insights["monthly_salary_inflow"])
    liquidity_cover = float(customer_insights["liquidity_cover_months"])
    keywords = _product_keywords(customer_request)
    score = 0.0
    reasons = []
 
    if monthly_income < product.min_income:
        return -1.0, ["Income does not meet the product threshold."]
    if customer_total_balance < product.min_balance:
        return -1.0, ["Balance does not meet the product threshold."]
    if product.requires_premier and not bool(customer_profile["premier_opportunity"]):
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
    if product.product_type == "premier" and bool(customer_profile["premier_opportunity"]):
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
 
    if customer_profile["risk_appetite"] == "conservative" and product.access_type == "fixed_term":
        score += 6
        reasons.append("Suitable for a conservative customer who can lock funds for yield.")
 
    if not reasons:
        reasons.append("General fit based on eligibility and current banking profile.")
        score += 5
 
    return score, reasons
 
 
def _recommend_products_from_context(customer_context: dict[str, object], customer_request: str) -> dict[str, object]:
    customer_profile = customer_context["customer_profile"]
    customer_insights = customer_context["customer_insights"]
    scored_products = []
 
    for product in PRODUCTS:
        score, reasons = _score_product(product, customer_profile, customer_insights, customer_request)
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
    return {
        "product_agent": {
            "customer_name": customer_profile["customer_name"],
            "customer_request": customer_request,
            "recommended_products": scored_products[:3],
        }
    }
 
 
def list_sample_customers() -> str:
    """List the synthetic customer profiles available to the product recommendations agent."""
    customers = list_customers_summary()
    if not customers:
        return "No customer data available."
    return json.dumps({"available_customers": customers}, indent=2)
 
 
def customer_agent_assess_profile(customer_name: str) -> str:
    """Assess a customer's profile, balances, segment, and relationship opportunity."""
    customer = find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
    return json.dumps({"customer_agent": profile_payload(customer)}, indent=2)
 
 
def insight_agent_analyze_transactions(customer_name: str) -> str:
    """Analyze transaction behaviour, spending patterns, savings signals, and opportunities."""
    customer = find_customer(customer_name)
    if not customer:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
    return json.dumps({"insight_agent": insight_payload(customer)}, indent=2)
 
 
def product_agent_recommend_from_context(customer_context_json: str, customer_request: str = "") -> str:
    """Recommend products from customer profile and insight payloads supplied by the advisor agent."""
    try:
        customer_context = json.loads(customer_context_json)
    except json.JSONDecodeError:
        return "Invalid customer context JSON."
 
    customer_profile = customer_context.get("customer_profile")
    customer_insights = customer_context.get("customer_insights")
    if not customer_profile or not customer_insights:
        return "Customer context must include customer_profile and customer_insights."
 
    return json.dumps(_recommend_products_from_context(customer_context, customer_request), indent=2)
 
 
def product_agent_recommend_products(customer_name: str, customer_request: str = "") -> str:
    """Recommend eligible banking products by customer name."""
    customer_context = build_customer_context(customer_name)
    if not customer_context:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
    return json.dumps(_recommend_products_from_context(customer_context, customer_request), indent=2)
 
 
def experience_agent_generate_plan(customer_name: str, customer_request: str = "") -> str:
    """Generate a personalised recommendation summary and next-best actions."""
    customer_context = build_customer_context(customer_name)
    if not customer_context:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
 
    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]
    recommendations = json.loads(product_agent_recommend_from_context(json.dumps(customer_context), customer_request))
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
                "customer_name": customer_name,
                "customer_request": customer_request,
                "personalised_message": (
                    f"For {customer_name}, prioritise products that improve value without adding friction. "
                    f"The customer currently shows {insights['financial_signals'][0].lower()}"
                ),
                "next_best_actions": talking_points,
            }
        },
        indent=2,
    )
 
 
def run_product_recommendation_workflow(customer_name: str, customer_request: str = "") -> str:
    """Run the full recommendation workflow when only the customer name is provided."""
    customer_context = build_customer_context(customer_name)
    if not customer_context:
        return f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
 
    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]
    product_results = json.loads(product_agent_recommend_from_context(json.dumps(customer_context), customer_request))
 
    return json.dumps(
        {
            "workflow": "product_recommendations",
            "customer_request": customer_request,
            "customer_agent": profile,
            "insight_agent": insights,
            "product_agent": product_results["product_agent"],
            "experience_agent": {
                "personalised_summary": (
                    f"Recommend products that match {customer_name}'s balance position, cashflow habits, and stated needs."
                ),
                "delivery_notes": [
                    "Explain why each recommendation is relevant to the customer's recent transaction behaviour.",
                    "Lead with fee transparency, access terms, and rate benefits.",
                    "Offer a follow-up action such as account opening, savings setup, or relationship review.",
                ],
            },
        },
        indent=2,
    )
 
 
list_customers_tool = FunctionTool(list_sample_customers)
customer_profile_tool = FunctionTool(customer_agent_assess_profile)
transaction_insights_tool = FunctionTool(insight_agent_analyze_transactions)
product_recommendation_tool = FunctionTool(product_agent_recommend_products)
product_context_recommendation_tool = FunctionTool(product_agent_recommend_from_context)
experience_plan_tool = FunctionTool(experience_agent_generate_plan)
workflow_tool = FunctionTool(run_product_recommendation_workflow)
 
root_agent = LlmAgent(
    name="cortex_productRecommendations_agent",
    model=build_cortex_litellm_model(),
    instruction=(
        "You are a retail banking product recommendation specialist. "
        "You should focus on product matching and recommendation logic.\n\n"
        "The customer advisor agent owns customer records, customer details, and transaction insight generation. "
        "When the advisor agent provides customer_profile and customer_insights, use that context to recommend products.\n\n"
        "When answering:\n"
        "- Use the context recommendation tool when customer context is supplied\n"
        "- Use the name-based workflow only when customer context is not already available\n"
        "- Keep the output focused on product fit, eligibility, rates, fees, and access terms\n"
        "- Explain why each product matches the supplied customer insight profile"
    ),
    tools=[
        list_customers_tool,
        customer_profile_tool,
        transaction_insights_tool,
        product_recommendation_tool,
        product_context_recommendation_tool,
        experience_plan_tool,
        workflow_tool,
    ],
)