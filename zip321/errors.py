"""Error codes. The same codes are used by the JavaScript port in web/zip321.js."""

from __future__ import annotations

# code -> plain-English explanation (shown by the CLI; the web page has kk/ru/en)
EXPLAIN: dict[str, str] = {
    "NOT_ZCASH_URI": "The text does not start with 'zcash:'.",
    "AUTHORITY_NOT_ALLOWED": "ZIP 321 links are written 'zcash:ADDRESS', never 'zcash://ADDRESS'.",
    "EMPTY_REQUEST": "There is nothing after 'zcash:' - no address and no parameters.",
    "INVALID_CHARACTER": "The link contains a character that is not allowed here (for example a space, '#', '/' or '=' inside a value).",
    "PERCENT_NOT_ALLOWED": "Percent-encoding (%xx) is only allowed in label, message and unknown parameters, not in addresses, amounts, memos or parameter names.",
    "INVALID_PERCENT_ENCODING": "A '%' is not followed by two hexadecimal digits.",
    "INVALID_UTF8": "A label or message does not decode to valid UTF-8 text.",
    "INVALID_PARAM_NAME": "A parameter name is malformed. Names start with a letter and may contain letters, digits, '+' and '-'.",
    "INVALID_PARAM_INDEX": "A payment index after the dot must be 1 to 9999 without leading zeros (for example amount.1, not amount.0 or amount.01).",
    "VALUELESS_PARAM": "A payment parameter (address, amount, memo, label, message, req-asset) is present without '=value'.",
    "DUPLICATE_PARAM": "The same parameter appears twice for the same payment (an address in the path counts as 'address').",
    "UNKNOWN_REQUIRED_PARAM": "The link has a 'req-' parameter this parser does not understand, so the whole link must be rejected.",
    "MISSING_ADDRESS": "A payment has an amount, memo or other parameter but no address with the same index.",
    "NO_PAYMENTS": "The link contains no payment at all.",
    "EMPTY_ADDRESS": "An address parameter is present but empty.",
    "ADDRESS_SYNTAX": "An address may contain only letters and digits.",
    "INVALID_ADDRESS": "The address is not a valid Zcash address (wrong prefix, length or checksum - often a typo).",
    "SPROUT_NOT_ALLOWED": "Sprout addresses (zc..., zt...) cannot receive payments from a payment request.",
    "NETWORK_MISMATCH": "The address is for a different network (mainnet vs testnet) than expected.",
    "MIXED_NETWORKS": "The link mixes mainnet and testnet addresses; they cannot be paid in one transaction.",
    "INVALID_AMOUNT": "The amount must be digits with an optional '.' and 1-8 decimals (no commas, no '.5', no '5.').",
    "AMOUNT_TOO_MANY_DECIMALS": "The amount has more than 8 digits after the dot (1 zatoshi = 0.00000001 ZEC).",
    "AMOUNT_TOO_LARGE": "The amount is more than 21,000,000 ZEC, the total supply.",
    "INVALID_MEMO": "The memo must be base64url without padding (letters, digits, '-' and '_'; no '+', '/' or '=').",
    "MEMO_TOO_LONG": "The decoded memo is longer than 512 bytes.",
    "MEMO_ON_TRANSPARENT": "A memo was attached to a transparent address. Transparent addresses cannot receive memos.",
    "AMOUNT_WITH_ASSET": "A payment has both 'amount' and 'req-asset'; they are mutually exclusive.",
    "INVALID_ASSET": "The req-asset value is not a valid base64url custom-asset encoding.",
    "ASSET_UNSUPPORTED_VERSION": "The req-asset value uses an encoding version this parser does not know.",
    "ASSET_REQUIRES_ORCHARD": "Custom assets can only be paid to a Unified Address that has an Orchard receiver.",
}

CODES = frozenset(EXPLAIN)


class Zip321Error(ValueError):
    """A ZIP 321 URI (or a payment to be encoded) is invalid.

    ``code`` is one of :data:`CODES`; ``detail`` is a short technical reason;
    ``param`` is the offending parameter (if any).
    """

    def __init__(self, code: str, detail: str = "", param: str | None = None):
        assert code in CODES, code
        self.code = code
        self.detail = detail
        self.param = param or None  # an empty name ("&=x") is reported as no parameter, as in web/zip321.js
        msg = code + (f" ({param})" if param else "") + (f": {detail}" if detail else "")
        super().__init__(msg)

    @property
    def explanation(self) -> str:
        return EXPLAIN[self.code]
