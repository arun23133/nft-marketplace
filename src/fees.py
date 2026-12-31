"""Sale-proceeds split maths mirroring NFTMarketplace.sol, plus helpers."""
from __future__ import annotations
from dataclasses import dataclass
import math
def _finite(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


@dataclass
class SaleSplit:
    seller: float; royalty: float; marketplace_fee: float

def split_sale(price, royalty_bps=0, fee_bps=250):
    price = _finite("price", price)
    royalty_bps, fee_bps = _finite("royalty_bps", royalty_bps), _finite("fee_bps", fee_bps)
    if price <= 0: raise ValueError("price must be positive")
    if not 0 <= royalty_bps <= 2000: raise ValueError("royalty_bps must be between 0 and 2000 (collection cap)")
    if not 0 <= fee_bps <= 1000: raise ValueError("fee_bps must be between 0 and 1000 (marketplace cap)")
    royalty = price * royalty_bps / 10_000
    fee = price * fee_bps / 10_000
    return SaleSplit(seller=price - royalty - fee, royalty=royalty, marketplace_fee=fee)

def seller_net_after_gas(price, royalty_bps=0, fee_bps=250, gas_cost=0.0):
    gas_cost = _finite("gas_cost", gas_cost)
    if gas_cost < 0: raise ValueError("gas_cost cannot be negative")
    return split_sale(price, royalty_bps, fee_bps).seller - gas_cost

def break_even_price(cost_basis, royalty_bps=0, fee_bps=250, gas_cost=0.0):
    """Sale price needed for seller proceeds to cover cost basis + gas."""
    cost_basis, gas_cost = _finite("cost_basis", cost_basis), _finite("gas_cost", gas_cost)
    if cost_basis < 0 or gas_cost < 0: raise ValueError("costs cannot be negative")
    keep = 1 - (royalty_bps + fee_bps) / 10_000
    if keep <= 0: raise ValueError("royalty + fee consume the whole price")
    return (cost_basis + gas_cost) / keep

def royalty_tier(price, tiers=((1.0, 1000), (10.0, 500), (float("inf"), 250))):
    """Tiered royalty bps by price band: [(max_price, bps), ...]."""
    price = _finite("price", price)
    if price <= 0: raise ValueError("price must be positive")
    if not tiers: raise ValueError("tiers cannot be empty")
    for max_price, bps in tiers:
        if not (0 <= bps <= 10000): raise ValueError("tier bps must be 0..10000")
        if price <= max_price: return bps
    return tiers[-1][1]

def compare_venues(price, venues):
    """venues: {name: (royalty_bps, fee_bps)} -> seller proceeds per venue."""
    return {name: round(split_sale(price, r, f).seller, 6)
            for name, (r, f) in venues.items()}
