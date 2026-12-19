// Minimal stand-ins for the parts of the Unstoppable Wallet app that the two
// parser files (AddressUriParser.kt, ZcashRequestUri.kt) import. The parser
// files themselves are compiled unmodified from the wallet checkout; these
// stubs only replace app plumbing that a `zcash:` URI never reaches in a way
// that changes the verdict:
//   - BlockchainType/TokenType (market-kit): only Zcash and an EVM placeholder,
//   - uriScheme/removeScheme/supported (app extensions): zcash scheme only,
//   - AddressUri (entity): the same fields and Field enum as the app's class,
//     without its serialization and EVM helpers.
// See docs/CONFORMANCE.md for what this does and does not cover.

package io.horizontalsystems.marketkit.models

sealed class BlockchainType(val uid: String) {
    object Zcash : BlockchainType("zcash")
    object Ethereum : BlockchainType("ethereum")
    class Unsupported(uid: String) : BlockchainType(uid)

    companion object {
        fun fromUid(uid: String): BlockchainType = when (uid) {
            "zcash" -> Zcash
            "ethereum" -> Ethereum
            else -> Unsupported(uid)
        }
    }
}

class TokenType(val id: String)
