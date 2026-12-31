"""Demo marketplace flow. Run: python3 examples/example_sale_split.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src.cli import demo_marketplace  # noqa: E402
from src.fees import break_even_price, split_sale  # noqa: E402

if __name__ == "__main__":
    print("DEMO DATA - illustrative only.\n")
    print("Split of 2.5 ETH (5% royalty, 2.5% fee):", split_sale(2.5, 500, 250))
    print("Break-even for 1 ETH cost basis:", round(break_even_price(1.0, 500, 250), 4), "ETH")
    market, nfts = demo_marketplace()
    print("Floor:", market.floor_price("Demo Apes"))
    print("Stats:", market.collection_stats("Demo Apes", total_supply=100))
