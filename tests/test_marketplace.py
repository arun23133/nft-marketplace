import time, unittest
from src.cli import demo_marketplace, main as cli_main
from src.marketplace import NFT, Marketplace, rarity_scores

class TestMarketplace(unittest.TestCase):
    def setUp(self):
        self.m = Marketplace(fee_bps=250, royalty_bps_by_collection={"Apes": 500})
        self.nft = NFT(1, "Apes", "0xSeller", traits={"bg": "gold"})
        self.nft2 = NFT(2, "Apes", "0xSeller2", traits={"bg": "blue"})
    def test_list_buy_split_and_ownership(self):
        listing = self.m.list_nft(self.nft, 2.0)
        sale = self.m.buy(listing.listing_id, "0xBuyer")
        self.assertEqual(self.nft.owner, "0xBuyer")
        self.assertAlmostEqual(sale["royalty"], 0.1)
        self.assertAlmostEqual(sale["marketplace_fee"], 0.05)
        self.assertAlmostEqual(sale["seller_proceeds"], 1.85)
        with self.assertRaises(KeyError): self.m.buy(listing.listing_id, "0xOther")
    def test_duplicate_listing_and_cancel_permissions(self):
        listing = self.m.list_nft(self.nft, 1)
        with self.assertRaises(ValueError): self.m.list_nft(self.nft, 2)
        with self.assertRaises(PermissionError): self.m.cancel_listing(listing.listing_id, "0xNope")
        self.m.cancel_listing(listing.listing_id, "0xSeller")
        self.assertIsNone(self.m.floor_price("Apes"))
    def test_expired_listing_and_self_buy(self):
        listing = self.m.list_nft(self.nft, 1, expires_at=100)
        with self.assertRaises(ValueError): self.m.buy(listing.listing_id, "0xSeller")
        with self.assertRaises(ValueError): self.m.buy(listing.listing_id, "0xBuyer", now=101)
    def test_floor_search_stats(self):
        self.m.list_nft(self.nft, 3); l2 = self.m.list_nft(self.nft2, 1.5)
        self.assertEqual(self.m.floor_price("Apes"), 1.5)
        self.assertEqual(self.m.search(collection="Apes", max_price=2)[0].listing_id, l2.listing_id)
        self.assertEqual(len(self.m.search(trait="bg=gold")), 1)
        self.m.buy(l2.listing_id, "0xBuyer")
        stats = self.m.collection_stats("Apes", total_supply=100)
        self.assertEqual(stats["sales_count"], 1); self.assertEqual(stats["floor_price"], 3)
        self.assertGreaterEqual(stats["floor_history_points"], 1)
    def test_auction_flow(self):
        now = time.time()
        auction = self.m.create_auction(self.nft, 1.0, 3600, now=now)
        with self.assertRaises(ValueError): self.m.bid(auction.auction_id, "0xA", 0.5, now=now)
        self.m.bid(auction.auction_id, "0xA", 1.0, now=now)
        with self.assertRaises(ValueError): self.m.bid(auction.auction_id, "0xB", 1.01, now=now)
        self.m.bid(auction.auction_id, "0xB", 1.2, now=now)
        with self.assertRaises(ValueError): self.m.settle_auction(auction.auction_id, now=now)
        result = self.m.settle_auction(auction.auction_id, now=now+3601)
        self.assertTrue(result["sold"]); self.assertEqual(self.nft.owner, "0xB")
    def test_auction_unsold_and_cancel(self):
        now = time.time()
        a = self.m.create_auction(self.nft, 1.0, 10, now=now)
        self.assertFalse(self.m.settle_auction(a.auction_id, now=now+11)["sold"])
        a2 = self.m.create_auction(self.nft2, 1.0, 10, now=now)
        self.m.cancel_auction(a2.auction_id, "0xSeller2")
    def test_dutch_price(self):
        self.assertAlmostEqual(Marketplace.dutch_price(5, 1, 0, 100, 50), 3)
        self.assertAlmostEqual(Marketplace.dutch_price(5, 1, 0, 100, 999), 1)
    def test_offers(self):
        listing = self.m.list_nft(self.nft, 5)
        offer = self.m.make_offer(self.nft, "0xBuyer", 4)
        self.m.make_offer(self.nft, "0xBuyer2", 4.5)
        self.assertEqual(self.m.best_offer(self.nft).amount, 4.5)
        with self.assertRaises(PermissionError): self.m.accept_offer(offer.offer_id, "0xNope")
        sale = self.m.accept_offer(offer.offer_id, "0xSeller")
        self.assertEqual(sale["price"], 4); self.assertFalse(listing.active)
    def test_offer_reject_cancel_expire(self):
        o1 = self.m.make_offer(self.nft, "0xB", 1); self.m.reject_offer(o1.offer_id, "0xSeller")
        o2 = self.m.make_offer(self.nft, "0xB", 1, expires_at=10)
        with self.assertRaises(ValueError): self.m.accept_offer(o2.offer_id, "0xSeller", now=11)
        o3 = self.m.make_offer(self.nft, "0xB", 1); self.m.cancel_offer(o3.offer_id, "0xB")
    def test_rarity(self):
        nfts = [NFT(i, "C", "0xS", traits={"bg": "gold" if i == 1 else "blue"}) for i in range(1, 6)]
        result = rarity_scores(nfts)
        self.assertEqual(result["rank"][1], 1)
    def test_demo_and_cli(self):
        market, nfts = demo_marketplace()
        self.assertEqual(market.floor_price("Demo Apes"), 1.0)
        self.assertEqual(cli_main(["demo"]), 0)
        self.assertEqual(cli_main(["split", "--price", "2.5"]), 0)
        self.assertEqual(cli_main(["auction"]), 0)
        self.assertEqual(cli_main(["split", "--price", "-1"]), 2)

if __name__ == "__main__":
    unittest.main()
