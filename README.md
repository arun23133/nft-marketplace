# NFT Marketplace

**A complete NFT marketplace toolkit for Web3 product teams — non-custodial listings, escrowed offers and auctions with EIP-2981 royalties, mirrored by a tested off-chain engine.**

A complete NFT marketplace toolkit: non-custodial listings, escrowed
offers and English auctions with EIP-2981 royalties in dependency-free
Solidity, a tested Python marketplace engine (listings/auctions/offers/
analytics/rarity) with CLI, and a demo web UI.

> ⚠️ **Unaudited, testnet/educational use only.** Do not list valuable NFTs
> or handle real funds without a security audit. Demo listings/data are
> illustrative and labelled; no real collection, sales or users claimed.

## Problem

NFT marketplaces look simple until royalties, stale listings, escrow and
payout safety interact: a seller transfers the NFT after listing, a royalty
+ fee exceeds the price, or push-payments to a reverting receiver brick a
sale. This kit implements the safe version explicitly — non-custodial
listings that revert safely when stale, escrowed offers/auctions, capped
fees, EIP-2981 royalties via `try/catch`, and pull-pattern payouts — with
the fee/auction maths mirrored and tested in Python.

## Features

**Solidity (`^0.8.20`, no external dependencies)**
- `SimpleCollection.sol` — ERC-721 style: capped mint, batch mint (≤20),
  mint pause, per-wallet mint cap, base-URI `tokenURI`, approvals,
  `safeTransferFrom` receiver check, ERC-165, EIP-2981 royalties (≤20%,
  owner-updatable), two-step ownership, remaining-supply view.
- `NFTMarketplace.sol` — non-custodial fixed-price listings with optional
  expiry, price updates, cancel, buy with overpayment refund; **escrowed
  offers** (make/accept/cancel); royalty via EIP-2981 `try/catch`, fee
  capped at 10%, royalty+fee never exceeds price, pull-pattern payouts,
  pause, reentrancy guard, two-step ownership.
- `AuctionHouse.sol` — English auctions with NFT escrow, reserve price,
  +5% minimum increments, outbid pull-refunds, cancel-before-bids,
  settlement with royalty/fee split, pause, reentrancy guard.

**Python (stdlib only) + frontend**
- `src/marketplace.py` — in-memory engine: listings (expiry, duplicate and
  stale-listing guards), English auctions, Dutch price curve, offer
  management (best offer, accept closes listing, expiry), search/filter/
  sort, floor-price tracking + history, collection stats (volume, average/
  median/highest sale, listed %, unique buyers), trait rarity scoring,
  activity log.
- `src/fees.py` — sale split mirror, gas-adjusted proceeds, break-even
  price, tiered royalties, venue comparison.
- `src/cli.py` — `demo`, `split`, `auction` subcommands.
- `frontend/` — static demo UI: collection/price filters, floor stats,
  seller-proceeds calculator (sample listings, no wallet).
- `examples/` — sale-split + demo flow script, sample ERC-721 metadata.

## Quickstart

```bash
git clone https://github.com/arun23133/nft-marketplace.git
cd nft-marketplace
python3 -m src.cli demo
python3 -m src.cli split --price 2.5
python3 -m src.cli auction
python3 examples/example_sale_split.py
python3 -m unittest discover -s tests -v
open frontend/index.html   # macOS; on Linux/Windows use: python3 -m http.server -d frontend 8000
```

Contracts (testnet): deploy `SimpleCollection`, mint, deploy
`NFTMarketplace(feeRecipient, 250)` and/or `AuctionHouse(feeRecipient, 250)`,
approve the marketplace/auction house on the collection, then list /
make offers / create auctions; payees collect via `withdraw()`. Contracts
compile cleanly with solc 0.8.26 (optimizer enabled, no warnings); that is
not an audit.

## Architecture

```
seller ─approve─▶ SimpleCollection (ERC-721 + EIP-2981)
  ├─list/offer-accept─▶ NFTMarketplace ─buy/accept─ buyer (ETH escrow for offers)
  └─escrow NFT───────▶ AuctionHouse ─bids (ETH escrow)─▶ settle → winner
proceeds: seller / royalty / fee → pendingWithdrawals → withdraw() (pull)
off-chain mirror: marketplace.py + fees.py + frontend demo
```

Decisions: listings are non-custodial (NFT stays with seller until sale);
auctions escrow the NFT so winners cannot be rugged; state is marked
inactive/settled before external calls; stale listings revert safely.

## Limitations (honest)

- Contracts are **unaudited** (compile-checked with solc 0.8.26,
  optimizer on) — test on a testnet; do not list valuable NFTs without
  an audit.
- ERC-721 only (no ERC-1155 yet); no event indexer or wallet-connected
  frontend — the web UI is a static demo with sample listings.
- The Python engine is an off-chain mirror for maths/analytics, not a
  replacement for on-chain settlement.
- Demo collection/listings are illustrative; no real sales or users claimed.

## Roadmap

- [ ] Foundry tests (list/buy/offer/auction, stale listing, royalty split)
- [ ] ERC-1155 support and collection-wide offers
- [ ] Event indexer + wallet-connected frontend

## Contributing

Keep contracts dependency-free, mirror fee maths in `src/fees.py` with
tests, keep unaudited warnings intact.

## License

MIT — see [LICENSE](LICENSE).
