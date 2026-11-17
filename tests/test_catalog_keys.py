from low_and_slow_be.catalog.keys import name_key, search_key


def test_name_key_ignores_case_and_spacing():
    assert name_key("  Punta di  Petto ") == name_key("puntadipetto") == "puntadipetto"


def test_name_key_keeps_accents():
    assert name_key("Pétto") != name_key("petto")


def test_search_key_drops_accents():
    assert search_key("PÉTTO") == "petto"
