//! zip321-oracle: one ZIP 321 URI per line on stdin, one JSON line per URI on stdout.
//!
//! {"ok":true,"memo_padded":true,"payments":[{"index","address","amount_zat","memo_hex","label","message"}]}
//! {"ok":false,"error":"<Debug of zip321::Zip321Error>"}
//!
//! The crate stores a memo as 512 padded bytes; trailing zero bytes are trimmed here
//! and "memo_padded":true is set, so callers compare memos with trailing zeros removed.

use std::io::{self, BufRead, Write};

use zip321::TransactionRequest;

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{x:02x}")).collect()
}

/// A JSON string literal.
fn js(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    o.push('"');
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn opt(s: Option<String>) -> String {
    s.map_or_else(|| "null".to_string(), |v| js(&v))
}

fn one(uri: &str) -> String {
    match TransactionRequest::from_uri(uri) {
        Ok(req) => {
            let payments: Vec<String> = req
                .payments()
                .iter()
                .map(|(i, p)| {
                    let memo = p.memo().map(|m| {
                        let s = m.as_slice();
                        let end = s.iter().rposition(|&b| b != 0).map_or(0, |e| e + 1);
                        hex(&s[..end])
                    });
                    format!(
                        "{{\"index\":{i},\"address\":{},\"amount_zat\":{},\"memo_hex\":{},\"label\":{},\"message\":{}}}",
                        js(&p.recipient_address().encode()),
                        opt(p.amount().map(|a| u64::from(a).to_string())),
                        opt(memo),
                        opt(p.label().cloned()),
                        opt(p.message().cloned()),
                    )
                })
                .collect();
            format!("{{\"ok\":true,\"memo_padded\":true,\"payments\":[{}]}}", payments.join(","))
        }
        Err(e) => {
            let msg: String = format!("{e:?}").chars().take(200).collect();
            format!("{{\"ok\":false,\"error\":{}}}", js(&msg))
        }
    }
}

fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    let stdin = io::stdin();
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    for line in stdin.lock().lines() {
        let line = line.expect("stdin is UTF-8");
        let uri = line.trim_end_matches('\r');
        let v = std::panic::catch_unwind(|| one(uri))
            .unwrap_or_else(|_| "{\"crash\":\"panic in zip321::TransactionRequest::from_uri\"}".to_string());
        writeln!(out, "{v}").unwrap();
    }
}
