// Entity stand-in, see Stubs.kt. Same public shape as the app's
// io.horizontalsystems.walletkit.entities.AddressUri as used by the parser.

package io.horizontalsystems.walletkit.entities

import java.math.BigDecimal

class AddressUri(
    val scheme: String,
) {
    var address: String = ""

    var parameters: MutableMap<Field, String> = mutableMapOf()
    var unhandledParameters: MutableMap<String, String> = mutableMapOf()

    inline fun <reified T> value(field: Field): T? {
        val value: Any? = when (T::class) {
            String::class -> parameters[field]
            BigDecimal::class -> parameters[field]?.toBigDecimalOrNull()
            Int::class -> parameters[field]?.toInt()
            else -> null
        }

        @Suppress("UNCHECKED_CAST")
        return value as? T
    }

    enum class Field(val value: String) {
        Amount("amount"),
        Value("value"),
        TxAmount("tx_amount"),
        TxDescription("tx_description"),
        Memo("memo"),
        Label("label"),
        Message("message"),
        BlockchainUid("blockchain_uid"),
        TokenUid("token_uid");
    }
}
