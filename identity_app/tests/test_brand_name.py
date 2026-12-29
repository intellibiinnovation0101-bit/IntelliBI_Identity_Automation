"""28-Dec-2026: people are shown with the company name spelt IntelliBI."""
from identity.brand import brand_name
from identity.employees import clean_name


def test_names_from_the_master_use_the_brand_spelling():
    assert clean_name("  Intellibi   Director ") == "IntelliBI Director"
    assert clean_name("Neha Tambole") == "Neha Tambole"
    assert brand_name("info@intellibiinnovationstechnologies.in") == "info@intellibiinnovationstechnologies.in"
