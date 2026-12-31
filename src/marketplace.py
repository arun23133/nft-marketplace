"""In-memory NFT marketplace engine (off-chain model / demo backend).

Listings, English + Dutch auctions, offers, collection stats, floor-price
history, rarity scoring and activity log. This is a logic model for demos
and tests - settlement belongs in the Solidity contracts. Demo data must
be labelled as such by callers.
"""
from __future__ import annotations
import logging, statistics, time
from dataclasses import dataclass, field
from src.fees import split_sale, _finite
logger = logging.getLogger(__name__)

@dataclass
class NFT:
    token_id: int
    collection: str
    owner: str
    name: str = ""
    traits: dict = field(default_factory=dict)
    def __post_init__(self):
        if self.token_id < 0 or not self.collection.strip() or not self.owner.strip():
            raise ValueError("token_id >= 0, collection and owner are required")

@dataclass
class Listing:
    listing_id: int; nft: NFT; seller: str; price: float
    expires_at: float | None = None; active: bool = True

@dataclass
class Auction:
    auction_id: int; nft: NFT; seller: str; reserve_price: float
    ends_at: float; highest_bid: float = 0.0; highest_bidder: str | None = None
    min_increment_pct: float = 5.0; settled: bool = False; cancelled: bool = False
    bids: list = field(default_factory=list)

@dataclass
class Offer:
    offer_id: int; nft: NFT; buyer: str; amount: float
    expires_at: float | None = None; status: str = "open"  # open/accepted/rejected/expired/cancelled

class Marketplace:
    def __init__(self, fee_bps: int = 250, royalty_bps_by_collection: dict | None = None):
        if isinstance(fee_bps, bool) or int(fee_bps) != fee_bps or not 0 <= fee_bps <= 1000:
            raise ValueError("fee_bps must be a whole number 0-1000")
        self.fee_bps = int(fee_bps)
        self.royalties = dict(royalty_bps_by_collection or {})
        for _c, _r in self.royalties.items():
            if isinstance(_r, bool) or int(_r) != _r or not 0 <= _r <= 2000:
                raise ValueError(f"royalty_bps for {_c!r} must be a whole number 0-2000")
        self.listings: dict[int, Listing] = {}
        self.auctions: dict[int, Auction] = {}
        self.offers: dict[int, Offer] = {}
        self.sales: list[dict] = []
        self.activity: list[dict] = []
        self.floor_history: dict[str, list[dict]] = {}
        self._ids = {"listing": 0, "auction": 0, "offer": 0}

    def _next(self, kind): self._ids[kind] += 1; return self._ids[kind]
    def _log(self, kind, **data):
        self.activity.append({"type": kind, "at": time.time(), **data})
        logger.info("%s %s", kind, data)
    def _record_floor(self, collection):
        floor = self.floor_price(collection)
        if floor is not None:
            self.floor_history.setdefault(collection, []).append(
                {"at": time.time(), "floor": floor})

    def _same_nft(self, a: NFT, b: NFT) -> bool:
        return a is b or (a.collection == b.collection and a.token_id == b.token_id)

    # ---- fixed-price listings ----
    def list_nft(self, nft: NFT, price: float, expires_at=None) -> Listing:
        price = _finite("price", price)
        if price <= 0: raise ValueError("price must be positive")
        if any(l.active and self._same_nft(l.nft, nft) for l in self.listings.values()):
            raise ValueError("NFT already has an active listing")
        if any(not a.settled and not a.cancelled and self._same_nft(a.nft, nft)
               for a in self.auctions.values()):
            raise ValueError("NFT is in an open auction; cannot also list it")
        listing = Listing(self._next("listing"), nft, nft.owner, float(price), expires_at)
        self.listings[listing.listing_id] = listing
        self._log("listed", listing_id=listing.listing_id, price=price, collection=nft.collection)
        self._record_floor(nft.collection)
        return listing
    def cancel_listing(self, listing_id: int, caller: str) -> None:
        listing = self._get_listing(listing_id)
        if listing.seller != caller: raise PermissionError("only seller can cancel")
        listing.active = False; self._log("listing_cancelled", listing_id=listing_id)
        self._record_floor(listing.nft.collection)
    def update_price(self, listing_id: int, caller: str, price: float) -> Listing:
        listing = self._get_listing(listing_id)
        if listing.seller != caller: raise PermissionError("only seller can update price")
        price = _finite("price", price)
        if price <= 0: raise ValueError("price must be positive")
        listing.price = float(price); self._record_floor(listing.nft.collection)
        return listing
    def buy(self, listing_id: int, buyer: str, now=None) -> dict:
        listing = self._get_listing(listing_id)
        if buyer == listing.seller: raise ValueError("seller cannot buy own listing")
        if listing.expires_at and (now or time.time()) > listing.expires_at:
            listing.active = False; raise ValueError("listing has expired")
        return self._settle(listing.nft, listing.seller, buyer, listing.price,
                            listing=listing)
    def _get_listing(self, listing_id):
        listing = self.listings.get(listing_id)
        if listing is None or not listing.active: raise KeyError(f"no active listing {listing_id}")
        return listing

    # ---- auctions ----
    def create_auction(self, nft: NFT, reserve_price: float, duration_seconds: float,
                       now=None, min_increment_pct=5.0) -> Auction:
        reserve_price = _finite("reserve_price", reserve_price)
        duration_seconds = _finite("duration_seconds", duration_seconds)
        min_increment_pct = _finite("min_increment_pct", min_increment_pct)
        if reserve_price <= 0 or duration_seconds <= 0: raise ValueError("reserve/duration must be positive")
        if min_increment_pct < 0: raise ValueError("min_increment_pct cannot be negative")
        if any(l.active and self._same_nft(l.nft, nft) for l in self.listings.values()):
            raise ValueError("NFT has an active listing; cannot also auction it")
        if any(not a.settled and not a.cancelled and self._same_nft(a.nft, nft)
               for a in self.auctions.values()):
            raise ValueError("NFT already has an open auction")
        auction = Auction(self._next("auction"), nft, nft.owner, float(reserve_price),
                          (now or time.time()) + duration_seconds,
                          min_increment_pct=min_increment_pct)
        self.auctions[auction.auction_id] = auction
        self._log("auction_created", auction_id=auction.auction_id, reserve=reserve_price)
        return auction
    def bid(self, auction_id: int, bidder: str, amount: float, now=None) -> Auction:
        auction = self.auctions.get(auction_id)
        if auction is None or auction.settled or auction.cancelled:
            raise KeyError(f"no open auction {auction_id}")
        if (now or time.time()) > auction.ends_at: raise ValueError("auction has ended")
        amount = _finite("amount", amount)
        if not str(bidder).strip(): raise ValueError("bidder is required")
        if bidder == auction.seller: raise ValueError("seller cannot bid on own auction")
        minimum = auction.reserve_price if auction.highest_bid == 0 else \
            auction.highest_bid * (1 + auction.min_increment_pct / 100)
        if amount < minimum: raise ValueError(f"bid must be at least {minimum:.6f}")
        auction.highest_bid, auction.highest_bidder = float(amount), bidder
        auction.bids.append({"bidder": bidder, "amount": float(amount), "at": now or time.time()})
        self._log("bid", auction_id=auction_id, bidder=bidder, amount=amount)
        return auction
    def settle_auction(self, auction_id: int, now=None) -> dict:
        auction = self.auctions.get(auction_id)
        if auction is None or auction.settled or auction.cancelled:
            raise KeyError(f"no open auction {auction_id}")
        if (now or time.time()) < auction.ends_at: raise ValueError("auction still running")
        if auction.highest_bidder is None:
            auction.settled = True
            self._log("auction_unsold", auction_id=auction_id)
            return {"sold": False, "auction_id": auction_id}
        # Settle first: marking settled before a stale-ownership failure
        # would strand the winner with no NFT and no retry path.
        result = self._settle(auction.nft, auction.seller, auction.highest_bidder,
                              auction.highest_bid)
        auction.settled = True
        return {"sold": True, "auction_id": auction_id, **result}
    def cancel_auction(self, auction_id: int, caller: str) -> None:
        auction = self.auctions.get(auction_id)
        if auction is None: raise KeyError(f"no auction {auction_id}")
        if auction.seller != caller: raise PermissionError("only seller can cancel")
        if auction.settled or auction.cancelled: raise ValueError("auction is already closed")
        if auction.bids: raise ValueError("cannot cancel an auction with bids")
        auction.cancelled = True

    @staticmethod
    def dutch_price(start_price, floor_price, started_at, ends_at, now):
        """Linearly decaying Dutch-auction price, clamped to [floor, start]."""
        start_price, floor_price = _finite("start_price", start_price), _finite("floor_price", floor_price)
        if start_price < floor_price or floor_price <= 0: raise ValueError("invalid Dutch prices")
        if ends_at <= started_at: raise ValueError("ends_at must be after started_at")
        frac = min(max((now - started_at) / (ends_at - started_at), 0.0), 1.0)
        return start_price + (floor_price - start_price) * frac

    # ---- offers ----
    def make_offer(self, nft: NFT, buyer: str, amount: float, expires_at=None) -> Offer:
        amount = _finite("amount", amount)
        if amount <= 0: raise ValueError("offer amount must be positive")
        if buyer == nft.owner: raise ValueError("owner cannot offer on own NFT")
        offer = Offer(self._next("offer"), nft, buyer, float(amount), expires_at)
        self.offers[offer.offer_id] = offer
        self._log("offer_made", offer_id=offer.offer_id, buyer=buyer, amount=amount)
        return offer
    def accept_offer(self, offer_id: int, caller: str, now=None) -> dict:
        offer = self.offers.get(offer_id)
        if offer is None or offer.status != "open": raise KeyError(f"no open offer {offer_id}")
        if offer.nft.owner != caller: raise PermissionError("only NFT owner can accept")
        if offer.expires_at and (now or time.time()) > offer.expires_at:
            offer.status = "expired"; raise ValueError("offer has expired")
        # Settle first so a stale-ownership failure leaves the offer open
        # (cancellable) instead of consumed with no sale.
        result = self._settle(offer.nft, caller, offer.buyer, offer.amount)
        offer.status = "accepted"
        for listing in self.listings.values():
            if listing.active and self._same_nft(listing.nft, offer.nft): listing.active = False
        return result
    def reject_offer(self, offer_id: int, caller: str) -> None:
        offer = self.offers.get(offer_id)
        if offer is None or offer.status != "open": raise KeyError(f"no open offer {offer_id}")
        if offer.nft.owner != caller: raise PermissionError("only NFT owner can reject")
        offer.status = "rejected"
    def cancel_offer(self, offer_id: int, caller: str) -> None:
        offer = self.offers.get(offer_id)
        if offer is None or offer.status != "open": raise KeyError(f"no open offer {offer_id}")
        if offer.buyer != caller: raise PermissionError("only buyer can cancel own offer")
        offer.status = "cancelled"
    def best_offer(self, nft: NFT, now=None):
        now = now or time.time()
        open_offers = [o for o in self.offers.values()
                       if self._same_nft(o.nft, nft) and o.status == "open"
                       and not (o.expires_at and now > o.expires_at)]
        return max(open_offers, key=lambda o: o.amount) if open_offers else None

    def _settle(self, nft, seller, buyer, price, listing=None):
        if nft.owner != seller: raise ValueError("seller no longer owns this NFT (stale listing)")
        split = split_sale(price, self.royalties.get(nft.collection, 0), self.fee_bps)
        if listing: listing.active = False
        nft.owner = buyer
        sale = {"collection": nft.collection, "token_id": nft.token_id, "seller": seller,
                "buyer": buyer, "price": price, "seller_proceeds": split.seller,
                "royalty": split.royalty, "marketplace_fee": split.marketplace_fee,
                "at": time.time()}
        self.sales.append(sale); self._log("sold", **{k: sale[k] for k in
            ("collection", "token_id", "buyer", "price")})
        self._record_floor(nft.collection)
        return sale

    # ---- discovery & analytics ----
    def search(self, collection=None, max_price=None, trait=None, sort="price_asc", now=None):
        if sort not in ("price_asc", "price_desc"):
            raise ValueError("sort must be price_asc or price_desc")
        if trait and "=" not in trait:
            raise ValueError("trait filter must be key=value")
        now = now or time.time()
        rows = [l for l in self.listings.values()
                if l.active and not (l.expires_at and now > l.expires_at)]
        if collection: rows = [l for l in rows if l.nft.collection == collection]
        if max_price is not None: rows = [l for l in rows if l.price <= max_price]
        if trait:
            key, _, value = trait.partition("=")
            rows = [l for l in rows if str(l.nft.traits.get(key)) == value]
        rows.sort(key=lambda l: l.price, reverse=(sort == "price_desc"))
        return rows
    def floor_price(self, collection, now=None):
        now = now or time.time()
        prices = [l.price for l in self.listings.values()
                  if l.active and l.nft.collection == collection
                  and not (l.expires_at and now > l.expires_at)]
        return min(prices) if prices else None
    def collection_stats(self, collection, total_supply=None):
        sales = [s for s in self.sales if s["collection"] == collection]
        listed = [l for l in self.listings.values() if l.active and l.nft.collection == collection]
        prices = [s["price"] for s in sales]
        return {"collection": collection, "floor_price": self.floor_price(collection),
                "listed_count": len(listed),
                "listed_pct": round(len(listed)/total_supply*100, 2) if total_supply else None,
                "sales_count": len(sales), "volume": round(sum(prices), 6),
                "average_sale_price": round(statistics.mean(prices), 6) if prices else None,
                "median_sale_price": round(statistics.median(prices), 6) if prices else None,
                "highest_sale": max(prices) if prices else None,
                "unique_buyers": len({s["buyer"] for s in sales}),
                "floor_history_points": len(self.floor_history.get(collection, []))}

def rarity_scores(nfts: list[NFT]) -> dict:
    """Trait-frequency rarity: rarer trait values score higher (sum of 1/freq)."""
    if not nfts: raise ValueError("nfts cannot be empty")
    if len({(n.collection, n.token_id) for n in nfts}) != len(nfts):
        raise ValueError("duplicate token_id in rarity input")
    from collections import Counter
    counters: dict[str, Counter] = {}
    for nft in nfts:
        for k, v in nft.traits.items():
            counters.setdefault(k, Counter())[str(v)] += 1
    scores = {}
    for nft in nfts:
        score = sum(len(nfts) / counters[k][str(v)] for k, v in nft.traits.items())
        scores[nft.token_id] = round(score, 4)
    ranked = sorted(scores, key=lambda t: -scores[t])
    return {"scores": scores, "rank": {t: i + 1 for i, t in enumerate(ranked)}}
