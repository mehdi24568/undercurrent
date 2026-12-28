# Cross-market data model

Undercurrent treats tokenised instruments as part of the same financial picture as loans and bonds. This document explains what is modelled, what is read from a public ledger, and what is deliberately *not* concluded from it.

## 1. The problem it solves

A bank may hold a bond and also a token that mirrors that bond. It may hold a tokenised fund whose pool contains its own borrowers. It may depend on a stablecoin for redemptions. Without a shared model, the first case is counted twice, the second is missed and the third is invisible.

In the sample data, the digital-asset book has a carrying amount of 98.8m and an EAD of 97.2m. The 1.6m difference is a token that mirrors a bond already in the book. Of the 23 identified borrowers in the tokenised credit pool, 19 are already in the bank's book.

## 2. Two worlds that never mix

| | The bank's digital-asset book | Public tokens |
|---|---|---|
| Data | Synthetic, on a fictional ledger with addresses written `demo:…` | Real contracts on Ethereum mainnet |
| Held by the demo bank | Yes (fictional) | No |
| In exposure figures | Yes, by the same ledger rules as everything else | **Never** |
| Purpose | Show how tokens fit into connected exposure | Exercise the model on real infrastructure |

## 3. Five distinctions

1. **A token is not its underlying asset.** `represents` links the two, and only one is counted.
2. **An address is not a company.** An attribution is a separate claim with its own method, evidence, confidence and date.
3. **A transfer is not proof of a change of owner.** Tokens can move between accounts of one custodian.
4. **A contract balance is not proof of an enforceable claim.** That depends on legal documents.
5. **A supply figure covers one network only.**

## 4. Evidence classes

Every relationship and address carries one class:

| Class | Meaning |
|---|---|
| `observed_onchain` | Read from a ledger at a stated block. True as a ledger fact; says nothing about legal rights |
| `verified_legal` | Backed by a contract, a registry entry or our own system of record |
| `third_party_attribution` | Published or reported by someone else, such as an issuer's website |
| `model_inference` | Produced by a matching or statistical model |
| `uncertain` | Plausible, not established |
| `unsupported` | Often repeated, but no source we read supports it. Recorded so nobody adds it later by mistake |

Each record also has method, confidence, verification status, evidence reference, observation date and validity period.

## 5. Tables

| Table | Content |
|---|---|
| `instrument` | Bond, derivative netting set, letter of credit, tokenised bond, tokenised fund, stablecoin. `represents_instrument_id` links a mirror token to the original |
| `instrument_position` | Our holding per quarter: nominal, currency, FX rate, carrying amount |
| `pool_constituent` | What a tokenised pool holds: borrower name as reported, linked entity, par, mark, non-accrual |
| `chain_address` | Network, address, kind (token, price, redemption, protocol, wallet), attribution and its evidence class |
| `chain_observation` | One value read at one block: raw reply, decoded value, function called, block number, hash and time, node, live or recorded |
| `relationship_record` | Token issuer, underlying asset, settlement asset, reserve bank, wallet attribution, collateral dependency, token holding |

## 6. Reading a public ledger

Code: `backend/undercurrent/onchain/`.

**What is read.** Five contracts: four tokenised US Treasury and money-market funds, and one stablecoin. For each: name, symbol, decimals and total supply. Where the issuer publishes a compatible contract, also the price and the cash held for redemptions.

| Token | Address taken from | Not established from the pages read |
|---|---|---|
| USTB | [Superstate, smart contracts](https://docs.superstate.com/investors/smart-contracts), [USTB](https://docs.superstate.com/ustb) | Legal name of the issuing entity |
| USYC | [Circle, USYC contracts](https://developers.circle.com/tokenized/usyc/smart-contracts) | Legal issuer and holder rights |
| OUSG | [Ondo, addresses](https://docs.ondo.finance/addresses), [OUSG overview](https://docs.ondo.finance/qualified-access-products/ousg/overview) | Price (the oracle uses its own interface), named underlying funds |
| BUIDL | [Press release, 13 November 2024](https://www.prnewswire.com/news-releases/blackrock-launches-new-buidl-share-classes-across-multiple-blockchains-to-expand-access-and-potential-of-buidl-ecosystem-302304035.html) | Price, supply on other networks |
| USDC | [Circle, USDC contracts](https://developers.circle.com/stablecoins/usdc-contract-addresses) | Reserves (published off-chain), supply on other networks |

Pages were read on 27 December 2026. Token holders are not identified for any of them. Listing a token is not a recommendation.

**How it is read.** Every value in one reading comes from the same [finalised block](https://ethereum.org/developers/docs/apis/json-rpc/), which will not be reorganised. The raw reply is kept.

**What the client can do.** Four JSON-RPC methods: `eth_chainId`, `eth_getBlockByNumber`, `eth_getCode` and `eth_call`. Every other method is refused in code, so it cannot sign, send, trade or hold keys. It uses HTTPS with verified certificates and accepts at most 512 KB per reply.

**When it runs.** Only when someone presses *Read the current state*. The page says beforehand what the node operator can see: your network address and which public contracts were read. The request contains no data about you, the bank or its borrowers. Each reading is written to the audit log. Readings run one at a time and at least 15 seconds apart.

**The node.** By default `ethereum-rpc.publicnode.com`: free, no account, shared, without a service guarantee. Its [terms](https://www.publicnode.com/terms) allow automated and production use but not resale of the feed. You can point `UC_CHAIN_RPC_URL` at your own node, or set `UC_CHAIN_LIVE=false`.

**Without a network.** A real reading ships with the product: block 26,724,134, 27 December 2026, 20:45 UTC, 29 calls. It is labelled *recorded*, never *live*. Tests use recorded replies, so they need no connection.

### Example from the recorded reading

| Token | Supply on Ethereum | Price | Note |
|---|---|---|---|
| USTB | 47,989,506.57 | 11.3297 (continuous) and 11.3251 (second oracle, about 25 hours old) | Implied value 543.7m USD. The redemption contract holds 8.5m USDC, or 1.57% of that value |
| USYC | 15,482,488.98 | 1.1481 | |
| OUSG | 1,001,074.36 | not read | |
| BUIDL | 158,979,493.62 | not published on the page read | Ethereum only |
| USDC | 46,979,464,736.21 | — | Ethereum only |

### Checks

Three stated conventions, chosen by us: a price should be at most 96 hours old, two prices for one token should agree within 0.5%, and a redemption contract that could pay less than 5% of the tokens at once is marked. In this reading USTB is marked for the third. That describes one contract at one moment. Other ways to redeem may exist, and it is not a judgement about the fund.

## 7. Known gaps

* One network, five contracts, no transaction or holder analysis.
* No protocol lending positions for real tokens. In the sample, protocol collateral dependencies are illustrative.
* Issuer pages can be wrong or change. At the time of reading, one issuer's page listed an address on another network that is identical to its Ethereum price contract, which may be an editing mistake. We use only the Ethereum addresses, and checked that code exists at each.
* Legal status, holder rights and reserves need documents, which this version does not read.
