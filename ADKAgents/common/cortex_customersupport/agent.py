import json

from google.adk.agents.llm_agent import LlmAgent
from google.adk.tools import FunctionTool

from common.banking_data import build_customer_context, list_customers_summary
from common.cortex_client import build_cortex_litellm_model
from common.cortex_productRemommendations.agent import product_agent_recommend_from_context


def _extract_preferences(customer_request: str) -> dict[str, object]:
    request = customer_request.lower()
    return {
        "wants_savings_product": "saving" in request or "savings" in request,
        "wants_good_interest_rate": "interest" in request or "rate" in request,
        "wants_flexible_access": "flexible" in request or "access" in request,
        "wants_no_monthly_fees": "no monthly fees" in request or ("no" in request and "fees" in request),
        "raw_request": customer_request,
    }


def _classify_customer_intent(customer_request: str) -> str:
    request = customer_request.lower().strip()

    portfolio_keywords = {
        "all customers",
        "all bank customers",
        "portfolio",
        "customer base",
        "bank customers",
        "across customers",
        "all profiles",
    }
    product_keywords = {
        "best product",
        "recommend",
        "recommendation",
        "product",
        "account",
        "accounts",
        "transaction",
        "transactions",
        "savings account",
        "account should i get",
        "which account",
        "which product",
        "best savings",
        "interest rate",
    }
    finance_keywords = {
        "finances",
        "financial position",
        "balance",
        "balances",
        "spending",
        "savings behaviour",
        "cashflow",
        "salary",
        "liquidity",
        "overview",
        "summary",
    }
    context_keywords = {
        "profile",
        "life stage",
        "segment",
        "account mix",
        "customer context",
        "about me",
        "who am i",
    }

    if any(keyword in request for keyword in portfolio_keywords):
        return "customer_portfolio"
    if any(keyword in request for keyword in product_keywords):
        return "product_recommendation"
    if any(keyword in request for keyword in finance_keywords):
        return "financial_overview"
    if any(keyword in request for keyword in context_keywords):
        return "customer_context"
    return "general"


def _customer_context_or_error(customer_name: str) -> tuple[dict[str, object] | None, str | None]:
    if not customer_name.strip():
        return None, "Please provide a customer name from the synthetic dataset."

    customer_context = build_customer_context(customer_name)
    if not customer_context:
        return None, f"Customer not found: {customer_name}. Use list_sample_customers to view available names."
    return customer_context, None


def list_sample_customers() -> str:
    """List the synthetic customers available to the banking advisor agent."""
    customers = list_customers_summary()
    if not customers:
        return "No customer data available."
    return json.dumps({"available_customers": customers}, indent=2)


def get_customer_portfolio_overview() -> str:
    """Return a high-level portfolio view across all synthetic bank customers."""
    customers = list_customers_summary()
    if not customers:
        return "No customer data available."

    portfolio = []
    premier_count = 0
    total_balances = 0.0
    total_income = 0.0
    for customer in customers:
        customer_context = build_customer_context(customer["customer_name"])
        if not customer_context:
            continue

        profile = customer_context["customer_profile"]
        insights = customer_context["customer_insights"]
        if profile["premier_opportunity"]:
            premier_count += 1
        total_balances += float(profile["total_balance"])
        total_income += float(profile["annual_income"])

        portfolio.append(
            {
                "customer_name": customer["customer_name"],
                "segment": profile["segment"],
                "life_stage": profile["life_stage"],
                "total_balance": profile["total_balance"],
                "savings_ratio": insights["savings_ratio"],
                "premier_opportunity": profile["premier_opportunity"],
            }
        )

    portfolio.sort(key=lambda item: item["total_balance"], reverse=True)
    total_customers = len(portfolio)
    return json.dumps(
        {
            "banking_advisor_agent": {
                "question_type": "customer_portfolio_overview",
                "portfolio_summary": {
                    "total_customers": total_customers,
                    "premier_opportunities": premier_count,
                    "average_balance": round(total_balances / total_customers, 2) if total_customers else 0.0,
                    "average_income": round(total_income / total_customers, 2) if total_customers else 0.0,
                },
                "customers": portfolio,
            }
        },
        indent=2,
    )


def capture_customer_needs(customer_name: str, customer_request: str) -> str:
    """Capture a customer's stated banking needs and structure them for downstream steps."""
    if not customer_name.strip():
        return "Please provide a customer name from the synthetic dataset."
    if not customer_request.strip():
        return "Please provide the customer's product request."

    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "intent": _classify_customer_intent(customer_request),
                "captured_preferences": _extract_preferences(customer_request),
            }
        },
        indent=2,
    )


def get_customer_chat_context(customer_name: str) -> str:
    """Return a high-level customer context summary for banker or analyst use."""
    customer_context, error = _customer_context_or_error(customer_name)
    if error:
        return error

    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]
    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "view_mode": "customer_context",
                "customer_context": {
                    "life_stage": profile["life_stage"],
                    "segment": profile["segment"],
                    "account_mix": profile["account_mix"],
                    "total_balance": profile["total_balance"],
                    "liquid_balance": profile["liquid_balance"],
                    "premier_opportunity": profile["premier_opportunity"],
                    "savings_ratio": insights["savings_ratio"],
                    "financial_signals": insights["financial_signals"],
                },
            }
        },
        indent=2,
    )


def get_customer_financial_overview(customer_name: str) -> str:
    """Return a direct financial overview without invoking product recommendation logic."""
    customer_context, error = _customer_context_or_error(customer_name)
    if error:
        return error

    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]
    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "question_type": "financial_overview",
                "customer_finances": {
                    "life_stage": profile["life_stage"],
                    "segment": profile["segment"],
                    "account_mix": profile["account_mix"],
                    "total_balance": profile["total_balance"],
                    "liquid_balance": profile["liquid_balance"],
                    "monthly_salary_inflow": insights["monthly_salary_inflow"],
                    "average_monthly_spend": insights["average_monthly_spend"],
                    "average_monthly_savings_transfer": insights["average_monthly_savings_transfer"],
                    "savings_ratio": insights["savings_ratio"],
                    "liquidity_cover_months": insights["liquidity_cover_months"],
                    "spending_patterns": insights["spending_patterns"],
                    "financial_signals": insights["financial_signals"],
                    "opportunities": insights["opportunities"],
                    "premier_opportunity": profile["premier_opportunity"],
                },
                "advisor_summary": (
                    f"{customer_name} has total balances of {profile['total_balance']}, liquid balances of {profile['liquid_balance']}, "
                    f"a savings ratio of {insights['savings_ratio']}, and currently shows {insights['financial_signals'][0].lower()}"
                ),
            }
        },
        indent=2,
    )


def customer_profile_to_product_handoff(customer_name: str, customer_request: str) -> str:
    """Use customer records and transaction insights first, then call the product agent only for product matching."""
    customer_context, error = _customer_context_or_error(customer_name)
    if error:
        return error
    if not customer_request.strip():
        return "Please provide the customer's product request."

    recommendation_payload = json.loads(
        product_agent_recommend_from_context(json.dumps(customer_context), customer_request)
    )
    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "captured_preferences": _extract_preferences(customer_request),
                "handoff_summary": (
                    "Banking advisor agent used customer records and transaction insights first, then called the product agent "
                    "only for product matching."
                ),
            },
            "customer_agent": customer_context["customer_profile"],
            "customer_insights": customer_context["customer_insights"],
            "product_recommendation_agent": recommendation_payload,
        },
        indent=2,
    )


def generate_customer_recommendation_response(customer_name: str, customer_request: str) -> str:
    """Generate an advisor-style recommendation response after calling the product agent with customer insights."""
    customer_context, error = _customer_context_or_error(customer_name)
    if error:
        return error
    if not customer_request.strip():
        return "Please provide the customer's product request."

    recommendations = json.loads(product_agent_recommend_from_context(json.dumps(customer_context), customer_request))
    top_products = recommendations["product_agent"]["recommended_products"]
    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]

    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "customer_request": customer_request,
                "recommended_products": top_products,
                "advisor_recommendation": (
                    f"The strongest option for {customer_name} is {top_products[0]['product_name']} because it aligns with "
                    f"the customer's savings position, access needs, and fee expectations."
                    if top_products
                    else "No eligible products were found for this request."
                ),
            },
            "experience_agent": {
                "customer_name": customer_name,
                "customer_request": customer_request,
                "personalised_message": (
                    f"For {customer_name}, prioritise products that match a {profile['life_stage']} customer with "
                    f"{insights['savings_ratio']} savings behaviour and a total balance of {profile['total_balance']}."
                ),
                "next_best_actions": [
                    f"Lead with {top_products[0]['product_name']} as the strongest fit." if top_products else "Explain that no eligible products were found.",
                    "Explain how the recommendation fits the customer's balances and savings behaviour.",
                    "Offer a follow-up action such as opening the product or reviewing savings goals.",
                ],
            },
        },
        indent=2,
    )


def recommend_best_product_for_current_savings(customer_name: str) -> str:
    """Recommend the best product for a customer based on current savings and balances."""
    customer_context, error = _customer_context_or_error(customer_name)
    if error:
        return error

    request = (
        "What is the best savings product I can get based on my current savings, current balance, need for good interest, "
        "easy access to money, and no unnecessary monthly fees?"
    )
    recommendations_output = product_agent_recommend_from_context(json.dumps(customer_context), request)
    recommendations = json.loads(recommendations_output)["product_agent"]["recommended_products"]
    top_product = recommendations[0] if recommendations else None
    profile = customer_context["customer_profile"]
    insights = customer_context["customer_insights"]

    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "question": "What is the best product I can get based on my current savings?",
                "current_customer_snapshot": {
                    "life_stage": profile["life_stage"],
                    "total_balance": profile["total_balance"],
                    "liquid_balance": profile["liquid_balance"],
                    "savings_ratio": insights["savings_ratio"],
                    "premier_opportunity": profile["premier_opportunity"],
                },
                "best_product": top_product,
                "advisor_recommendation": (
                    f"Based on the current savings position, the best fit for {customer_name} is {top_product['product_name']}. "
                    f"It suits the customer's balance position, savings behaviour, and preference for accessible value."
                    if top_product
                    else "I could not find an eligible product based on the current savings profile."
                ),
            }
        },
        indent=2,
    )


def route_customer_request(customer_name: str, customer_request: str) -> str:
    """Classify a customer request and route it to the appropriate advisor or product flow."""
    if not customer_request.strip():
        return "Please provide the customer's question or request."

    intent = _classify_customer_intent(customer_request)
    if intent == "customer_portfolio":
        routed_output = get_customer_portfolio_overview()
    elif not customer_name.strip():
        return "Please provide a customer name from the synthetic dataset for customer-specific questions."
    elif intent == "financial_overview":
        routed_output = get_customer_financial_overview(customer_name)
    elif intent == "customer_context":
        routed_output = get_customer_chat_context(customer_name)
    elif intent == "product_recommendation":
        routed_output = generate_customer_recommendation_response(customer_name, customer_request)
    else:
        routed_output = get_customer_chat_context(customer_name)

    return json.dumps(
        {
            "banking_advisor_agent": {
                "customer_name": customer_name,
                "customer_request": customer_request,
                "detected_intent": intent,
                "route_used": {
                    "customer_portfolio": "advisor_portfolio_tools",
                    "financial_overview": "advisor_finance_tools",
                    "customer_context": "advisor_context_tools",
                    "product_recommendation": "product_agent_handoff",
                    "general": "advisor_direct_response",
                }[intent],
            },
            "routed_response": json.loads(routed_output) if routed_output.startswith("{") else routed_output,
        },
        indent=2,
    )


list_customers_tool = FunctionTool(list_sample_customers)
portfolio_overview_tool = FunctionTool(get_customer_portfolio_overview)
capture_needs_tool = FunctionTool(capture_customer_needs)
customer_context_tool = FunctionTool(get_customer_chat_context)
financial_overview_tool = FunctionTool(get_customer_financial_overview)
handoff_tool = FunctionTool(customer_profile_to_product_handoff)
recommendation_response_tool = FunctionTool(generate_customer_recommendation_response)
savings_recommendation_tool = FunctionTool(recommend_best_product_for_current_savings)
request_router_tool = FunctionTool(route_customer_request)

root_agent = LlmAgent(
    name="cortex_customersupport_agent",
    model=build_cortex_litellm_model(),
    instruction=(
        "You are a generic retail banking advisor and insights agent. "
        "You can discuss any customer in the bank dataset, provide customer-level or portfolio-level insights, and request product recommendations when needed.\n\n"
        "Your responsibilities are:\n"
        "- For any customer question, use the request router tool to classify and route before answering\n"
        "- Use customer records and transaction insights directly for portfolio and finance questions when routed there\n"
        "- Call the product recommendation agent when requests mention accounts, transactions, products, or explicit recommendations\n"
        "- When calling the product recommendation agent, pass customer profile and customer insights as the handoff context\n"
        "- Return clear banker-friendly answers with transparent reasoning\n\n"
        "Always use the request router tool first for customer-specific requests.\n\n"
        "If the user asks about all customers, portfolio opportunities, or broad bank-customer insights, use your own portfolio tools. "
        "If the user asks about a single customer's finances, balances, spending, or savings behaviour, answer directly from your own tools. "
        "Do not call the product recommendation agent for those questions unless account, transaction, or product guidance is requested.\n\n"
        "If the user asks for the best product, best savings account, or any recommendation for a customer, first use the customer context you already know, "
        "then call the product agent with that insight context and present the result in banker-friendly language."
    ),
    tools=[
        list_customers_tool,
        request_router_tool,
    ],
)