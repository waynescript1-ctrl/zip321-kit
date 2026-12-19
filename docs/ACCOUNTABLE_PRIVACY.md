# Accountable privacy

*«Оң қолың бергенді сол қолың білмесін.»* Let not your left hand know what your right hand gives.
*«Адамшылықтың алды — махаббат, ғадаләт, сезім.»* The beginning of being human is love, justice, feeling.
(Kazakh proverb; Abai, Qara sözder, Word 45; translations ours.)

## The problem we start from

Most of the world hears "private money" and thinks "something to hide". Exchanges delist privacy coins,
regulators treat them as a risk, and charities and grant programs are afraid to touch them. At the same
time, ordinary people have lost trust in funds and collections: money disappears and there is no report.

Both problems have the same root: we are told to choose between privacy and accountability.

## What Zcash makes possible

Zcash is the one network where the choice is not needed. A shielded payment hides who paid and how much;
a viewing key lets its owner show exactly the payments they choose, to whom they choose, without giving
anyone the power to spend. Privacy is the default; disclosure is a decision of the owner, and it is
checked by mathematics, not promised by an operator.

We call this **accountable privacy**: people stay private, and what must be accountable can be proven.

## One idea, five tools

| Where money or a record goes wrong | What stays private | What anyone can check | Tool |
|---|---|---|---|
| a payment link is malformed or misleading | the payer | that the link means exactly what it says, before paying | [zip321-kit](https://github.com/waynescript1-ctrl/zip321-kit) |
| a wallet shows a payment request a shop or fund cannot read in its own language and currency | the payer | that the request carries the right amount and memo, in tenge terms | [Unstoppable KZ](https://github.com/waynescript1-ctrl/unstoppable-kazakhstan) |
| a payment goes to a look-alike name | the payer | that the name resolves to the address its public profile pins | [Zingo × ZNS](https://github.com/waynescript1-ctrl/zingo-zns-profile) |
| a fund's money disappears; one person decides | each donor and each vote | every coin in, every coin out, every decision and its rule | [Ashyq Qor](https://github.com/waynescript1-ctrl/ashyq-qor) |
| a document is changed after the fact | the document itself | that this exact document existed at this block, and who sealed it | [Mör](https://github.com/waynescript1-ctrl/mor) |
| an AI service is paid but nobody sees the books | the buyer | every payment received and every cent spent on the model | [Ashyq Qor paid reports](https://github.com/waynescript1-ctrl/ashyq-qor/blob/main/docs/OVERPAY.md) |

The same principles run through all five (the paid reports are part of Ashyq Qor):

1. **Private by default.** Nothing about a person is published unless that person or the owner decides.
2. **Proof, not trust.** Every public claim comes with something anyone can recompute: a txid, a viewing key, a hash, a test vector.
3. **Open formats over our code.** Memo formats and test vectors are written so any wallet or organization can adopt them without our software.
4. **Plain words.** The people who need this most do not know what a blockchain is. Every screen and report says what happened in their language (kk / ru / en).
5. **Honest limits.** What is not done, or only ran on testnet, is said so.

## Why it matters for Zcash

If privacy is only about hiding, Zcash stays on the defensive. If privacy can be accountable, Zcash becomes
the network that charities, grant programs, cooperatives and public bodies can actually use: the givers keep
their dignity, the public keeps its right to check. That is a future worth building, and these tools are the
first working pieces of it.
