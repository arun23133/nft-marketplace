"""CLI: python3 -m src.cli demo|split|auction"""
from __future__ import annotations
import argparse, json, logging, sys, time
from src.fees import break_even_price, compare_venues, split_sale
from src.marketplace import NFT, Marketplace, rarity_scores

def demo_marketplace():
    """Clearly-labelled demo data."""
    market = Marketplace(fee_bps=250, royalty_bps_by_collection={"Demo Apes": 500})
    nfts = [NFT(i, "Demo Apes", f"0xDemoSeller{i % 3}", name=f"Demo Ape #{i}",
                traits={"background": ["blue", "gold", "green"][i % 3],
                        "eyes": "laser" if i == 7 else "normal"})
            for i in range(1, 11)]
    for i, nft in enumerate(nfts[:6]):
        market.list_nft(nft, 1.0 + i * 0.25)
    return market, nfts

def main(argv=None):
    p = argparse.ArgumentParser(description="NFT marketplace engine (demo data labelled).")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    s = sub.add_parser("split"); s.add_argument("--price", type=float, default=2.5)
    s.add_argument("--royalty-bps", type=int, default=500); s.add_argument("--fee-bps", type=int, default=250)
    sub.add_parser("auction")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    try:
        if args.cmd == "split":
            split = split_sale(args.price, args.royalty_bps, args.fee_bps)
            print(json.dumps({"seller": split.seller, "royalty": split.royalty,
                              "marketplace_fee": split.marketplace_fee,
                              "break_even_for_price_as_cost": break_even_price(args.price, args.royalty_bps, args.fee_bps),
                              "venue_comparison": compare_venues(args.price,
                                  {"this_marketplace": (args.royalty_bps, args.fee_bps),
                                   "zero_fee_venue": (args.royalty_bps, 0)})}, indent=2))
        elif args.cmd == "auction":
            market, nfts = demo_marketplace()
            now = time.time()
            auction = market.create_auction(nfts[7], 2.0, 3600, now=now)
            market.bid(auction.auction_id, "0xDemoBidder1", 2.0, now=now)
            market.bid(auction.auction_id, "0xDemoBidder2", 2.5, now=now)
            print("DEMO auction settled:", market.settle_auction(auction.auction_id, now=now + 3601))
            print("Dutch price midway:", Marketplace.dutch_price(5, 1, now, now + 3600, now + 1800))
        else:
            market, nfts = demo_marketplace()
            print("DEMO DATA - illustrative listings, not real NFTs or sales.\n")
            listing = market.search(collection="Demo Apes")[0]
            print("Cheapest listing:", listing.nft.name, listing.price, "ETH (demo)")
            print("Sale:", market.buy(listing.listing_id, "0xDemoBuyer"))
            offer = market.make_offer(nfts[8], "0xDemoBuyer", 1.8)
            print("Offer accepted:", market.accept_offer(offer.offer_id, nfts[8].owner))
            print(json.dumps(market.collection_stats("Demo Apes", total_supply=100), indent=2))
            print("Rarity ranks:", rarity_scores(nfts)["rank"])
            print("Activity events:", len(market.activity))
    except (ValueError, KeyError, PermissionError) as exc:
        print(f"error: {exc}", file=sys.stderr); return 2
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
