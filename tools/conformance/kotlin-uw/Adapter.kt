// Conformance adapter around Unstoppable Wallet's AddressUriParser.
// Built by tools/conformance/kotlin-uw/build.py; see docs/CONFORMANCE.md.
//
// The wallet parses a payment link into one AddressUri (single payment).
// Its memo is decoded to UTF-8 text with trailing NULs removed, so memo_hex
// is the UTF-8 encoding of that text. Amounts stay in ZEC text; they are
// converted to zatoshi here. Addresses are not validated by this layer.

package zip321kit.uwadapter

import io.horizontalsystems.walletkit.core.utils.AddressUriParser
import io.horizontalsystems.walletkit.core.utils.AddressUriResult
import io.horizontalsystems.walletkit.entities.AddressUri
import java.math.BigDecimal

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

fun main() {
    val uri = System.`in`.readBytes().toString(Charsets.UTF_8).trimEnd('\r', '\n')
    val out = try {
        when (val r = AddressUriParser(null, null).parse(uri)) {
            is AddressUriResult.Uri -> {
                val a = r.addressUri
                val address = a.address.removePrefix("zcash:")
                val amount = a.parameters[AddressUri.Field.Amount]?.let {
                    BigDecimal(it).movePointRight(8).toBigIntegerExact().toString()
                }
                val memo = a.parameters[AddressUri.Field.Memo]?.toByteArray(Charsets.UTF_8)
                    ?.joinToString("") { "%02x".format(it) }
                "{\"ok\": true, \"payments\": [{\"index\": 0, \"address\": ${q(address)}, " +
                    "\"amount_zat\": ${q(amount)}, \"memo_hex\": ${q(memo)}, " +
                    "\"label\": ${q(a.parameters[AddressUri.Field.Label])}, " +
                    "\"message\": ${q(a.parameters[AddressUri.Field.Message])}}]}"
            }
            else -> "{\"ok\": false, \"error\": ${q(r::class.simpleName)}}"
        }
    } catch (e: Throwable) {
        "{\"ok\": false, \"error\": \"CRASH\", \"detail\": ${q(e.toString())}}"
    }
    // UTF-8 regardless of the console code page
    java.io.PrintStream(System.out, true, "UTF-8").println(out)
}
