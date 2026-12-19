//! Conformance adapter for the `zip321` crate (librustzcash).
//!
//!     cargo build --release --manifest-path tools/conformance/rust/Cargo.toml
//!     python -m zip321 conformance -- tools/conformance/rust/target/release/zip321-conformance-adapter
//!
//! Reads one URI on stdin, calls `TransactionRequest::from_uri` and prints one
//! JSON line in the zip321-kit adapter protocol. The crate has no network
//! parameter and no `req-asset` support; both show up as real differences.

use std::io::Read;

use serde_json::{json, Value};
use zip321::{TransactionRequest, Zip321Error};

fn code(err: &Zip321Error) -> &'static str {
    // Approximate mapping to zip321-kit codes. Error codes are informational
    // in the conformance report; only accept/reject and payment fields count.
    match err {
        Zip321Error::InvalidBase64(_) => "INVALID_MEMO",
        Zip321Error::MemoBytesError(_) => "MEMO_TOO_LONG",
        Zip321Error::TooManyPayments(_) => "INVALID_PARAM_INDEX",
        Zip321Error::DuplicateParameter(_, _) => "DUPLICATE_PARAM",
        Zip321Error::TransparentMemo(_) => "MEMO_ON_TRANSPARENT",
        Zip321Error::ZeroValuedTransparentOutput(_) => "INVALID_AMOUNT",
        Zip321Error::SproutRecipient(_) => "SPROUT_NOT_ALLOWED",
        Zip321Error::RecipientMissing(_) => "MISSING_ADDRESS",
        Zip321Error::ParseError(_) => "PARSE_ERROR",
        _ => "OTHER",
    }
}

fn main() {
    let mut raw = Vec::new();
    std::io::stdin().read_to_end(&mut raw).expect("stdin");
    let uri = String::from_utf8_lossy(&raw);
    let uri = uri.trim_end_matches(['\r', '\n']);

    let out: Value = match TransactionRequest::from_uri(uri) {
        Err(e) => json!({"ok": false, "error": code(&e), "detail": format!("{e:?}")}),
        Ok(req) => {
            let payments: Vec<Value> = req
                .payments()
                .iter()
                .map(|(i, p)| {
                    json!({
                        "index": i,
                        "address": p.recipient_address().encode(),
                        "amount_zat": p.amount().map(|a| a.into_u64().to_string()),
                        // MemoBytes::as_slice drops trailing zero bytes (no vector ends in 0x00)
                        "memo_hex": p.memo().map(|m| hex(m.as_slice())),
                        "label": p.label(),
                        "message": p.message(),
                    })
                })
                .collect();
            if payments.is_empty() {
                // The crate accepts "zcash:" with no payment; the protocol needs a verdict.
                json!({"ok": true, "payments": []})
            } else {
                json!({"ok": true, "payments": payments})
            }
        }
    };
    println!("{out}");
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}
