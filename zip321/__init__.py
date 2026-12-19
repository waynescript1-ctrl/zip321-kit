"""zip321 - strict ZIP 321 (Zcash payment request URI) parser, builder and conformance kit."""

from .address import AddressInfo, decode_address
from .errors import CODES, EXPLAIN, Zip321Error
from .uri import (
    Asset,
    Payment,
    PaymentRequest,
    build,
    decode_memo,
    encode_memo,
    format_amount,
    parse,
    parse_amount,
    validate,
)

__version__ = "0.1.0"

__all__ = [
    "AddressInfo",
    "Asset",
    "CODES",
    "EXPLAIN",
    "Payment",
    "PaymentRequest",
    "Zip321Error",
    "build",
    "decode_address",
    "decode_memo",
    "encode_memo",
    "format_amount",
    "parse",
    "parse_amount",
    "validate",
]
