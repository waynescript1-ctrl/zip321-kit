"""zip321 - strict ZIP 321 (Zcash payment request URI) parser, builder and conformance kit."""

from .address import AddressInfo, decode_address
from .errors import CODES, EXPLAIN, Zip321Error
from .invoice import InvoiceError, InvoiceReport, check_invoice, load_invoice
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
    "InvoiceError",
    "InvoiceReport",
    "Payment",
    "PaymentRequest",
    "Zip321Error",
    "build",
    "check_invoice",
    "decode_address",
    "decode_memo",
    "encode_memo",
    "format_amount",
    "load_invoice",
    "parse",
    "parse_amount",
    "validate",
]
