from app import taxonomy


def test_every_category_has_subcategories():
    for key in taxonomy.TAXONOMY:
        assert taxonomy.subcategories(key), f"{key} has no subcategories"


def test_valid_pair():
    assert taxonomy.is_valid("consumer_products", "outdoor_sports")


def test_mismatched_pair_rejected():
    assert not taxonomy.is_valid("consumer_products", "payments")


def test_unknown_category_rejected():
    assert not taxonomy.is_valid("aerospace", None)


def test_category_without_subcategory_is_valid():
    assert taxonomy.is_valid("fintech", None)


def test_describe_renders_both_labels():
    assert taxonomy.describe("fintech", "payments") == "FinTech / Payments"


def test_describe_falls_back_to_category_label():
    assert taxonomy.describe("fintech", "nonexistent") == "FinTech"
