"""Compare typography without changing captured or quoted evidence."""

_QUOTES = str.maketrans({'‘': "'", '’': "'", '“': '"', '”': '"'})


def contains_quote(text, quote):
    if not isinstance(quote, str) or not quote.strip():
        return False
    normalize = lambda value: ' '.join(value.translate(_QUOTES).split())
    return normalize(quote) in normalize(text)
