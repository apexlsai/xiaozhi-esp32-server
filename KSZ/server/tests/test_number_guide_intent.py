from ksz_guide.intent_embedding import extract_number_guide


def test_four_digit_number_is_a_direct_guide_candidate():
    assert extract_number_guide("0012") == "0012"
    assert extract_number_guide("我想了解0012") == "0012"
    assert extract_number_guide("讲解 0012") == "0012"


def test_alias_requires_explicit_guide_intent():
    assert extract_number_guide("编号 AW0012") == "AW0012"
    assert extract_number_guide("我想了解 A-0012") == "A-0012"
    assert extract_number_guide("AW0012") is None
    assert extract_number_guide("12号") is None
