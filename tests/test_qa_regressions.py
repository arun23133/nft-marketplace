import time, unittest
from src.marketplace import NFT, Marketplace

class TestQARegressions(unittest.TestCase):
    def test_duplicate_listing_same_token_different_object(self):
        m = Marketplace()
        m.list_nft(NFT(1, "C", "seller"), 1.0)
        with self.assertRaises(ValueError):
            m.list_nft(NFT(1, "C", "seller"), 2.0)
    def test_listing_and_auction_cannot_coexist(self):
        m = Marketplace(); nft = NFT(1, "C", "seller")
        m.list_nft(nft, 1.0)
        with self.assertRaises(ValueError):
            m.create_auction(nft, 1.0, 3600)
    def test_nan_price_and_bid_rejected(self):
        m = Marketplace(); nft = NFT(1, "C", "seller")
        with self.assertRaises(ValueError):
            m.list_nft(nft, float("nan"))
        a = m.create_auction(nft, 1.0, 3600)
        with self.assertRaises(ValueError):
            m.bid(a.auction_id, "bidder", float("nan"))
    def test_expired_listing_not_floor(self):
        m = Marketplace()
        m.list_nft(NFT(1, "C", "seller"), 1.0, expires_at=time.time() - 10)
        m.list_nft(NFT(2, "C", "seller"), 5.0)
        self.assertEqual(m.floor_price("C"), 5.0)
    def test_stale_auction_settle_not_marked_settled(self):
        m = Marketplace(); nft = NFT(1, "C", "seller")
        a = m.create_auction(nft, 1.0, 10, now=1000)
        m.bid(a.auction_id, "bidder", 2.0, now=1000)
        nft.owner = "someone-else"
        with self.assertRaises(ValueError):
            m.settle_auction(a.auction_id, now=2000)
        self.assertFalse(a.settled)
if __name__ == "__main__":
    unittest.main()
