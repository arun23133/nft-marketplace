import unittest
from src.fees import (break_even_price, compare_venues, royalty_tier,
                      seller_net_after_gas, split_sale)

class TestFees(unittest.TestCase):
    def test_split(self):
        s = split_sale(2.5, royalty_bps=500, fee_bps=250)
        self.assertAlmostEqual(s.royalty, 0.125)
        self.assertAlmostEqual(s.marketplace_fee, 0.0625)
        self.assertAlmostEqual(s.seller, 2.3125)
        self.assertAlmostEqual(s.seller + s.royalty + s.marketplace_fee, 2.5)
    def test_zero_royalty(self):
        self.assertAlmostEqual(split_sale(1, 0, 250).seller, 0.975)
    def test_caps_and_validation(self):
        with self.assertRaises(ValueError): split_sale(0)
        with self.assertRaises(ValueError): split_sale(1, royalty_bps=2001)
        with self.assertRaises(ValueError): split_sale(1, fee_bps=1001)
    def test_gas_and_break_even(self):
        self.assertAlmostEqual(seller_net_after_gas(2.5, 500, 250, gas_cost=0.01), 2.3025)
        be = break_even_price(1.0, 500, 250)
        self.assertAlmostEqual(split_sale(be, 500, 250).seller, 1.0)
    def test_royalty_tier_and_venues(self):
        self.assertEqual(royalty_tier(0.5), 1000)
        self.assertEqual(royalty_tier(50), 250)
        venues = compare_venues(10, {"a": (500, 250), "b": (500, 0)})
        self.assertGreater(venues["b"], venues["a"])

if __name__ == "__main__":
    unittest.main()
