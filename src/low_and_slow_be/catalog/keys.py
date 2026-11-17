"""Name keys: how the catalog decides two names are the same, and how search matches them."""

import unicodedata


def name_key(text: str) -> str:
    """Duplicate-rule key: NFKC, casefolded, whitespace removed. Accents are kept."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return "".join(ch for ch in folded if not ch.isspace())


def search_key(text: str) -> str:
    """Search key: `name_key` with accents dropped."""
    decomposed = unicodedata.normalize("NFKD", name_key(text))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))
