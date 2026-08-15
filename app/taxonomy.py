"""Category taxonomy driving the two dependent dropdowns at signup.

The frontend reads this from GET /taxonomy so the options never drift between
the form and the engine's prompts.
"""

TAXONOMY: dict[str, dict[str, str | list[dict[str, str]]]] = {
    "consumer_products": {
        "label": "Consumer products",
        "subcategories": [
            {"value": "food_beverage", "label": "Food & beverage"},
            {"value": "apparel", "label": "Apparel & accessories"},
            {"value": "outdoor_sports", "label": "Outdoor & sports (skis, bikes, gear)"},
            {"value": "home_goods", "label": "Home goods & furniture"},
            {"value": "beauty", "label": "Beauty & personal care"},
            {"value": "pets", "label": "Pets"},
        ],
    },
    "technology": {
        "label": "Technology",
        "subcategories": [
            {"value": "devtools", "label": "Developer tools"},
            {"value": "hardware", "label": "Hardware & devices"},
            {"value": "ai_ml", "label": "AI / ML"},
            {"value": "security", "label": "Security"},
        ],
    },
    "b2b_saas": {
        "label": "B2B SaaS",
        "subcategories": [
            {"value": "sales_crm", "label": "Sales & CRM"},
            {"value": "marketing", "label": "Marketing"},
            {"value": "hr", "label": "HR & people"},
            {"value": "finance_ops", "label": "Finance & ops"},
            {"value": "analytics", "label": "Analytics & BI"},
        ],
    },
    "fintech": {
        "label": "FinTech",
        "subcategories": [
            {"value": "payments", "label": "Payments"},
            {"value": "lending", "label": "Lending & credit"},
            {"value": "wealth", "label": "Wealth & investing"},
            {"value": "insurance", "label": "Insurance"},
            {"value": "crypto", "label": "Crypto & digital assets"},
        ],
    },
    "healthcare": {
        "label": "Healthcare",
        "subcategories": [
            {"value": "digital_health", "label": "Digital health"},
            {"value": "devices", "label": "Devices & diagnostics"},
            {"value": "wellness", "label": "Wellness & supplements"},
        ],
    },
    "services": {
        "label": "Services",
        "subcategories": [
            {"value": "agency", "label": "Agency & consulting"},
            {"value": "local", "label": "Local services"},
            {"value": "education", "label": "Education & training"},
        ],
    },
}


def categories() -> list[dict[str, str]]:
    return [{"value": k, "label": v["label"]} for k, v in TAXONOMY.items()]


def subcategories(category: str) -> list[dict[str, str]]:
    entry = TAXONOMY.get(category)
    return list(entry["subcategories"]) if entry else []


def is_valid(category: str, subcategory: str | None) -> bool:
    if category not in TAXONOMY:
        return False
    if subcategory is None:
        return True
    return any(s["value"] == subcategory for s in subcategories(category))


def describe(category: str, subcategory: str | None) -> str:
    """Human-readable label pair, used inside engine prompts."""
    entry = TAXONOMY.get(category)
    if not entry:
        return category
    label = str(entry["label"])
    if not subcategory:
        return label
    for sub in subcategories(category):
        if sub["value"] == subcategory:
            return f"{label} / {sub['label']}"
    return label
