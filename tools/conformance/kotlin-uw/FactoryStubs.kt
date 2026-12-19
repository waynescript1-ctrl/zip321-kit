// App-side stand-ins, see Stubs.kt.

@file:JvmName("FactoryStubs")

package io.horizontalsystems.walletkit.core.factories

import io.horizontalsystems.marketkit.models.BlockchainType

val BlockchainType.uriScheme: String?
    get() = when (this) {
        BlockchainType.Zcash -> "zcash"
        BlockchainType.Ethereum -> "ethereum"
        else -> null
    }

// The app prefixes the address with the scheme for zcash ("zcash:ADDR");
// the adapter strips it again.
val BlockchainType.removeScheme: Boolean
    get() = this == BlockchainType.Ethereum
