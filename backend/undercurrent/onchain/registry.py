"""The public contracts we read, and exactly which published statement supports each fact about them.

Addresses were copied from pages published by the issuers on the date in ``READ_ON``. Facts are paraphrased from those
pages. Anything the pages do not state is recorded as unknown or *unsupported*; it is not filled in from memory.

None of these instruments is held by, or linked to, the fictional bank in the demonstration data. They are here so that
the cross-market model can be exercised on real infrastructure. Listing an instrument is not a recommendation.
"""

from __future__ import annotations

READ_ON = "2026-12-27"
NETWORK = dict(key="ethereum", chain_id=1, label="Ethereum mainnet")
USDC = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"

SRC = {
    "circle_usdc": dict(label="Circle: USDC contract addresses", url="https://developers.circle.com/stablecoins/usdc-contract-addresses"),
    "circle_usyc": dict(label="Circle: USYC contract addresses", url="https://developers.circle.com/tokenized/usyc/smart-contracts"),
    "superstate_contracts": dict(label="Superstate: smart contracts", url="https://docs.superstate.com/investors/smart-contracts"),
    "superstate_ustb": dict(label="Superstate: USTB", url="https://docs.superstate.com/ustb"),
    "ondo_addresses": dict(label="Ondo: addresses", url="https://docs.ondo.finance/addresses"),
    "ondo_ousg": dict(label="Ondo: OUSG overview", url="https://docs.ondo.finance/qualified-access-products/ousg/overview"),
    "buidl_release": dict(label="Press release on BUIDL share classes, 13 November 2024",
                          url="https://www.prnewswire.com/news-releases/blackrock-launches-new-buidl-share-classes-across-multiple-blockchains-to-expand-access-and-potential-of-buidl-ecosystem-302304035.html"),
}


def _fact(text: str, cls: str, source: str) -> dict:
    return dict(statement=text, claim_class=cls, source=source, **SRC[source], read_on=READ_ON)


TOKENS = [
    dict(key="USTB", address="0x43415eB6ff9DB7E26A15b704e7A3eDCe97d31C4e", symbol="USTB", decimals=6, kind="tokenised_fund", label="Invesco Short Duration US Government Securities Fund (USTB)",
         address_source="superstate_contracts",
         prices=[dict(key="continuous", address="0xe4fa682f94610ccd170680cc3b045d77d9e528a8", label="Superstate continuous price oracle", source="superstate_contracts"),
                 dict(key="chainlink", address="0x289B5036cd942e619E1Ee48670F98d214E745AAC", label="Chainlink USTB oracle", source="superstate_contracts")],
         liquidity=dict(address="0x4c21b7577c8fe8b0b0669165ee7c8f67fa1454cf", asset=USDC, asset_symbol="USDC", asset_decimals=6, label="USTB redemption contract", source="superstate_contracts"),
         facts=[_fact("Fund shares are issued as USTB tokens on several networks or held in book-entry form.", "third_party_attribution", "superstate_ustb"),
                _fact("The fund invests in short-duration US Treasury bills.", "third_party_attribution", "superstate_ustb"),
                _fact("Tokens move only between addresses on an allowlist, which investors join after identity checks and an investment agreement.", "third_party_attribution", "superstate_contracts"),
                _fact("The redemption contract holds USDC so that holders can redeem in one transaction. A redemption fails if the contract holds too little USDC.", "third_party_attribution", "superstate_contracts")],
         unknown=["Legal name of the issuing entity (not on the pages read)", "Identity of token holders"]),
    dict(key="USYC", address="0x136471a34f6ef19fE571EFFC1CA711fdb8E49f2b", symbol="USYC", decimals=6, kind="tokenised_fund", label="US Yield Coin (USYC)", address_source="circle_usyc",
         prices=[dict(key="issuer", address="0x74f2199AEb743f68f05943e5715A33EaF2b61f53", label="USYC oracle", source="circle_usyc")], liquidity=None,
         facts=[_fact("The issuer publishes separate contracts for the token, its price oracle, access control and subscriptions in USDC.", "third_party_attribution", "circle_usyc")],
         unknown=["Legal issuer and holder rights (not on the page read)", "Identity of token holders"]),
    dict(key="OUSG", address="0x1B19C19393e2d034D8Ff31ff34c81252FcBbee92", symbol="OUSG", decimals=18, kind="tokenised_fund", label="Ondo Short-Term US Government Bond Fund (OUSG)", address_source="ondo_addresses",
         prices=[], liquidity=None,
         facts=[_fact("Backed by short-term US Treasuries and agency securities, held through funds run by large asset managers, plus bank deposits and USDC for liquidity.", "third_party_attribution", "ondo_ousg"),
                _fact("Only onboarded investors who qualify for the issuer's restricted funds may invest.", "third_party_attribution", "ondo_ousg"),
                _fact("Which specific tokenised funds sit underneath is often repeated elsewhere, but the overview page does not name them, so no link is recorded.", "unsupported", "ondo_ousg")],
         unknown=["Price: the issuer's oracle uses its own interface, which this adapter does not read", "Named underlying funds", "Identity of token holders"]),
    dict(key="BUIDL", address="0x7712c34205737192402172409a8F7ccef8aA2AEc", symbol="BUIDL", decimals=6, kind="tokenised_fund", label="BlackRock USD Institutional Digital Liquidity Fund (BUIDL)", address_source="buidl_release",
         prices=[], liquidity=None,
         facts=[_fact("Launched on Ethereum; other share classes use other networks, so this supply is only the Ethereum part.", "third_party_attribution", "buidl_release"),
                _fact("Interests are offered privately to qualifying investors, with an initial minimum of 5 million US dollars.", "third_party_attribution", "buidl_release")],
         unknown=["Price: no price contract is published on the page read", "Supply on other networks (not read)", "Identity of token holders"]),
    dict(key="USDC", address=USDC, symbol="USDC", decimals=6, kind="stablecoin", label="USD Coin (USDC)", address_source="circle_usdc", prices=[], liquidity=None,
         facts=[_fact("The address is the issuer's own listing for Ethereum mainnet.", "third_party_attribution", "circle_usdc")],
         unknown=["Reserve composition (published off-chain, not read here)", "Supply on other networks (not read)"]),
]

# dependencies that the sources above support, plus the one we refuse to assert
DEPENDENCIES = [
    dict(rel_type="settlement_asset", source="USTB", target="USDC", claim_class="third_party_attribution", method="Issuer documentation: instant redemptions pay out in USDC", document="superstate_contracts", confidence=0.95),
    dict(rel_type="settlement_asset", source="USYC", target="USDC", claim_class="third_party_attribution", method="Issuer documentation labels the subscription contract as USDC-based", document="circle_usyc", confidence=0.9),
]
