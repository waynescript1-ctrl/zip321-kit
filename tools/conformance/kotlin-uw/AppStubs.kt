// App-side stand-ins, see Stubs.kt.

@file:JvmName("AppStubs")

package io.horizontalsystems.walletkit.core

import io.horizontalsystems.marketkit.models.BlockchainType
import io.horizontalsystems.walletkit.core.utils.AddressUriResult

interface IAddressParser {
    fun parse(addressUri: String): AddressUriResult
}

val BlockchainType.Companion.supported: List<BlockchainType>
    get() = listOf(BlockchainType.Ethereum, BlockchainType.Zcash)

val Long.blockchainTypeFromChainId: BlockchainType?
    get() = if (this == 1L) BlockchainType.Ethereum else null
