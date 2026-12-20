// Batch oracle around org.zecdev:zip321 1.0.2 (zcash-kotlin-payment-uri) for
// `python -m zip321 fuzz`: one URI per line on stdin, one JSON line per URI on
// stdout, in one JVM. Same call and network rule as the conformance adapter in
// tools/conformance/kotlin-zecdev. Built by build.py in this folder.
//
// The call is the app's: ZIP321.request(uri, context, validatingRecipients).
// The app passes the SDK's address validator (Rust, through JNI); this adapter
// passes null, so only the library's own prefix-and-length check runs. The
// app's own rule on top (a request with more than one payment is refused) is
// not applied here: this measures the library.
//
// Network context: ZIP321_NETWORK when the vector sets it, else the network of
// the first address in the link (a Zodl testnet build for testnet links, a
// mainnet build otherwise).

package zip321kit.zecdevoracle

import org.zecdev.zip321.ZIP321
import org.zecdev.zip321.model.Payment
import org.zecdev.zip321.parser.ParserContext

private fun q(s: String?): String =
    if (s == null) "null" else buildString {
        append('"')
        for (c in s) when {
            c == '"' -> append("\\\"")
            c == '\\' -> append("\\\\")
            c < ' ' -> append("\\u%04x".format(c.code))
            else -> append(c)
        }
        append('"')
    }

private val TESTNET_FIRST = Regex("""^zcash:(?:\?(?:[^#]*?&)?address(?:\.\d+)?=)?(ztestsapling|utest|textest|tm|t2)""")

private fun context(uri: String): ParserContext = when (System.getenv("ZIP321_NETWORK")) {
    "main" -> ParserContext.MAINNET
    "test" -> ParserContext.TESTNET
    "regtest" -> ParserContext.REGTEST
    else -> if (TESTNET_FIRST.containsMatchIn(uri)) ParserContext.TESTNET else ParserContext.MAINNET
}

private fun payment(i: Int, p: Payment): String =
    "{\"index\": $i, \"address\": ${q(p.recipientAddress.value)}, " +
        "\"amount_zat\": ${q(p.nonNegativeAmount?.toString())}, " +
        "\"memo_hex\": ${q(p.memo?.data?.joinToString("") { "%02x".format(it) })}, " +
        "\"label\": ${q(p.label)}, \"message\": ${q(p.message)}}"

private fun one(uri: String): String = try {
    when (val r = ZIP321.request(uri, context(uri), null)) {
        is ZIP321.ParserResult.Request ->
            "{\"ok\": true, \"payments\": [" +
                r.paymentRequest.payments.mapIndexed { i, p -> payment(i, p) }.joinToString(", ") + "]}"
        is ZIP321.ParserResult.SingleAddress ->
            "{\"ok\": true, \"payments\": [{\"index\": 0, \"address\": ${q(r.singleRecipient.value)}, " +
                "\"amount_zat\": null, \"memo_hex\": null, \"label\": null, \"message\": null}]}"
    }
} catch (e: Exception) {
    "{\"ok\": false, \"error\": ${q(e::class.simpleName ?: "ERROR")}}"
} catch (e: Throwable) {
    "{\"crash\": ${q(e.toString().take(200))}}"
}

fun main() {
    val out = java.io.PrintStream(java.io.BufferedOutputStream(System.out), false, "UTF-8")
    System.`in`.bufferedReader(Charsets.UTF_8).forEachLine { line -> out.println(one(line.trimEnd('\r'))) }
    out.flush()
}
