"use strict";
// DEMO marketplace UI - sample listings only, no wallet, no real NFTs/sales.
const DEMO_LISTINGS = [
  { id: 1, name: "Demo Ape #1", collection: "Demo Apes", price: 1.0, trait: "blue" },
  { id: 2, name: "Demo Ape #2", collection: "Demo Apes", price: 1.25, trait: "gold" },
  { id: 3, name: "Demo Ape #3", collection: "Demo Apes", price: 1.5, trait: "green" },
  { id: 4, name: "Demo Pixel #1", collection: "Demo Pixels", price: 0.4, trait: "blue" },
  { id: 5, name: "Demo Pixel #2", collection: "Demo Pixels", price: 0.6, trait: "gold" },
];
function esc(v) { return String(v).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
function splitSale(price, royaltyBps, feeBps) {
  const royalty = price * royaltyBps / 10000;
  const fee = price * feeBps / 10000;
  return { seller: price - royalty - fee, royalty, fee };
}
function floorPrice(listings, collection) {
  const prices = listings.filter(l => l.collection === collection).map(l => l.price);
  return prices.length ? Math.min.apply(null, prices) : null;
}
function filterListings(listings, collection, maxPrice) {
  return listings.filter(l => (!collection || l.collection === collection) &&
    (maxPrice == null || l.price <= maxPrice))
    .sort((a, b) => a.price - b.price);
}
function render() {
  const collection = document.getElementById("collection").value;
  const maxRaw = document.getElementById("maxPrice").value;
  const maxPrice = maxRaw === "" ? null : Number(maxRaw);
  const rows = filterListings(DEMO_LISTINGS, collection, maxPrice);
  document.getElementById("grid").innerHTML = rows.map(l =>
    "<article><h3>" + esc(l.name) + "</h3><p>" + esc(l.collection) + " · " + esc(l.trait) +
    "</p><p><strong>" + l.price.toFixed(2) + " ETH</strong> (demo)</p></article>").join("") ||
    "<p>No demo listings match.</p>";
  const floor = collection ? floorPrice(DEMO_LISTINGS, collection)
    : Math.min.apply(null, DEMO_LISTINGS.map(l => l.price));
  document.getElementById("stats").textContent =
    "Demo floor (" + (collection || "all collections") + "): " + (floor == null ? "n/a" : floor.toFixed(2) + " ETH") +
    " · showing " + rows.length + " demo listings";
}
function calculateSplit() {
  const price = Number(document.getElementById("price").value);
  const out = document.getElementById("splitOut");
  if (!(price > 0)) { out.textContent = "Enter a positive price."; return; }
  const s = splitSale(price, 500, 250);
  out.textContent = "Seller " + s.seller.toFixed(4) + " · royalty " + s.royalty.toFixed(4) +
    " · marketplace fee " + s.fee.toFixed(4) + " (5% royalty, 2.5% fee)";
}
if (typeof document !== "undefined") {
  document.getElementById("collection").addEventListener("change", render);
  document.getElementById("maxPrice").addEventListener("input", render);
  document.getElementById("calc").addEventListener("click", calculateSplit);
  render(); calculateSplit();
}
if (typeof module !== "undefined") module.exports = { splitSale, floorPrice, filterListings, DEMO_LISTINGS };
