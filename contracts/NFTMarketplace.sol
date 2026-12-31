// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC721 {
    function ownerOf(uint256 tokenId) external view returns (address);
    function transferFrom(address from, address to, uint256 tokenId) external;
    function getApproved(uint256 tokenId) external view returns (address);
    function isApprovedForAll(address owner, address operator) external view returns (bool);
}

interface IERC2981 {
    function royaltyInfo(uint256 tokenId, uint256 salePrice)
        external
        view
        returns (address receiver, uint256 royaltyAmount);
}

/// @title NFTMarketplace
/// @notice Non-custodial fixed-price marketplace: sellers list NFTs they
///         keep in their own wallet (marketplace only needs approval),
///         buyers pay in ETH, proceeds split between seller, creator
///         royalty (EIP-2981, when the collection supports it) and the
///         marketplace fee.
/// @dev UNAUDITED - testnet / educational use only. Payouts use the pull
///      pattern (pendingWithdrawals + withdraw) so a reverting receiver
///      can never block a sale. A listing can go stale if the seller moves
///      the NFT or revokes approval; buy() re-checks ownership/approval
///      via the transfer itself and reverts safely in that case.
contract NFTMarketplace {
    struct Listing {
        address seller;
        address nft;
        uint256 tokenId;
        uint256 priceWei;
        bool active;
        uint64 expiresAt; // 0 = no expiry
    }
    struct Offer {
        address buyer;
        address nft;
        uint256 tokenId;
        uint256 amountWei; // escrowed in this contract
        uint64 expiresAt;
        bool active;
    }

    address public owner;
    address public feeRecipient;
    uint256 public feeBps; // marketplace fee in basis points, max 1000 (10%)

    Listing[] public listings;
    Offer[] public offers;
    bool public paused;
    address public pendingOwner;
    mapping(address => uint256) public pendingWithdrawals;
    /// @notice keccak256(nft, tokenId) -> listingId + 1 for the active listing.
    mapping(bytes32 => uint256) public activeListingOf;

    uint256 private _lock = 1;

    event Listed(
        uint256 indexed listingId, address indexed seller, address nft, uint256 tokenId, uint256 priceWei
    );
    event PriceUpdated(uint256 indexed listingId, uint256 priceWei);
    event Cancelled(uint256 indexed listingId);
    event Sold(
        uint256 indexed listingId,
        address indexed buyer,
        uint256 priceWei,
        uint256 royaltyWei,
        uint256 feeWei
    );
    event Withdrawn(address indexed account, uint256 amount);
    event FeeUpdated(uint256 feeBps, address feeRecipient);
    event Paused(bool paused);
    event OfferMade(uint256 indexed offerId, address indexed buyer, address nft, uint256 tokenId, uint256 amountWei);
    event OfferAccepted(uint256 indexed offerId, address indexed seller, uint256 amountWei, uint256 royaltyWei, uint256 feeWei);
    event OfferCancelled(uint256 indexed offerId);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    error NotOwner();
    error NotSeller();
    error ListingInactive();
    error NotTokenOwner();
    error MarketplaceNotApproved();
    error ZeroPrice();
    error InsufficientPayment();
    error FeeTooHigh();
    error FeesExceedPrice();
    error NothingToWithdraw();
    error WithdrawFailed();
    error Reentrant();
    error ContractPaused();
    error ListingExpired();
    error OfferInactive();
    error OfferExpired();
    error NotBuyer();
    error ZeroAddress();
    error AlreadyListed();
    error SelfBuy();
    error InvalidExpiry();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    modifier whenNotPaused() {
        if (paused) revert ContractPaused();
        _;
    }
    modifier nonReentrant() {
        if (_lock != 1) revert Reentrant();
        _lock = 2;
        _;
        _lock = 1;
    }

    constructor(address feeRecipient_, uint256 feeBps_) {
        if (feeBps_ > 1000) revert FeeTooHigh();
        owner = msg.sender;
        feeRecipient = feeRecipient_ == address(0) ? msg.sender : feeRecipient_;
        feeBps = feeBps_;
    }

    // ------------------------------------------------------------------
    // Listing lifecycle
    // ------------------------------------------------------------------

    /// @notice List an NFT you own. Approve this marketplace first
    ///         (approve / setApprovalForAll on the collection).
    function list(address nft, uint256 tokenId, uint256 priceWei)
        external
        returns (uint256 listingId)
    {
        return listWithExpiry(nft, tokenId, priceWei, 0);
    }

    function listWithExpiry(address nft, uint256 tokenId, uint256 priceWei, uint64 expiresAt)
        public
        whenNotPaused
        returns (uint256 listingId)
    {
        if (priceWei == 0) revert ZeroPrice();
        if (nft == address(0)) revert ZeroAddress();
        if (expiresAt != 0 && expiresAt <= block.timestamp) revert InvalidExpiry();
        bytes32 key = keccak256(abi.encode(nft, tokenId));
        uint256 existingPlus = activeListingOf[key];
        if (existingPlus != 0) {
            Listing storage old = listings[existingPlus - 1];
            bool oldLive = old.active
                && (old.expiresAt == 0 || block.timestamp <= old.expiresAt);
            if (oldLive) {
                // Stale listing (seller no longer owns it) may be replaced;
                // a live duplicate would confuse buyers and indexers.
                try IERC721(nft).ownerOf(tokenId) returns (address cur) {
                    if (cur == old.seller) revert AlreadyListed();
                } catch {}
                old.active = false;
            }
        }
        IERC721 collection = IERC721(nft);
        if (collection.ownerOf(tokenId) != msg.sender) revert NotTokenOwner();
        if (
            collection.getApproved(tokenId) != address(this)
                && !collection.isApprovedForAll(msg.sender, address(this))
        ) revert MarketplaceNotApproved();

        listings.push(
            Listing({seller: msg.sender, nft: nft, tokenId: tokenId, priceWei: priceWei, active: true, expiresAt: expiresAt})
        );
        listingId = listings.length - 1;
        activeListingOf[key] = listingId + 1;
        emit Listed(listingId, msg.sender, nft, tokenId, priceWei);
    }

    function updatePrice(uint256 listingId, uint256 priceWei) external {
        Listing storage listing = listings[listingId];
        if (!listing.active) revert ListingInactive();
        if (listing.seller != msg.sender) revert NotSeller();
        if (priceWei == 0) revert ZeroPrice();
        listing.priceWei = priceWei;
        emit PriceUpdated(listingId, priceWei);
    }

    function cancel(uint256 listingId) external {
        Listing storage listing = listings[listingId];
        if (!listing.active) revert ListingInactive();
        if (listing.seller != msg.sender) revert NotSeller();
        listing.active = false;
        activeListingOf[keccak256(abi.encode(listing.nft, listing.tokenId))] = 0;
        emit Cancelled(listingId);
    }

    // ------------------------------------------------------------------
    // Buying
    // ------------------------------------------------------------------

    /// @notice Buy a listed NFT. Overpayment is refunded to the buyer.
    function buy(uint256 listingId) external payable nonReentrant whenNotPaused {
        Listing storage listing = listings[listingId];
        if (!listing.active) revert ListingInactive();
        if (listing.expiresAt != 0 && block.timestamp > listing.expiresAt) revert ListingExpired();
        if (msg.value < listing.priceWei) revert InsufficientPayment();
        if (msg.sender == listing.seller) revert SelfBuy();

        uint256 price = listing.priceWei;
        address seller = listing.seller;
        listing.active = false; // effects before interactions
        activeListingOf[keccak256(abi.encode(listing.nft, listing.tokenId))] = 0;

        (address royaltyReceiver, uint256 royalty) = _royalty(listing.nft, listing.tokenId, price);
        uint256 fee = (price * feeBps) / 10_000;
        if (royalty + fee > price) revert FeesExceedPrice();

        pendingWithdrawals[seller] += price - royalty - fee;
        if (royalty > 0) pendingWithdrawals[royaltyReceiver] += royalty;
        if (fee > 0) pendingWithdrawals[feeRecipient] += fee;

        IERC721(listing.nft).transferFrom(seller, msg.sender, listing.tokenId);
        emit Sold(listingId, msg.sender, price, royalty, fee);

        uint256 refund = msg.value - price;
        if (refund > 0) {
            (bool ok,) = msg.sender.call{value: refund}("");
            if (!ok) revert WithdrawFailed();
        }
    }

    /// @notice Collect sale proceeds / royalties / fees owed to you.
    function withdraw() external nonReentrant {
        uint256 amount = pendingWithdrawals[msg.sender];
        if (amount == 0) revert NothingToWithdraw();
        pendingWithdrawals[msg.sender] = 0;
        (bool ok,) = msg.sender.call{value: amount}("");
        if (!ok) revert WithdrawFailed();
        emit Withdrawn(msg.sender, amount);
    }

    // ------------------------------------------------------------------
    // Admin / views
    // ------------------------------------------------------------------

    function setFee(uint256 feeBps_, address feeRecipient_) external onlyOwner {
        if (feeBps_ > 1000) revert FeeTooHigh();
        feeBps = feeBps_;
        if (feeRecipient_ != address(0)) feeRecipient = feeRecipient_;
        emit FeeUpdated(feeBps, feeRecipient);
    }

    function setPaused(bool paused_) external onlyOwner {
        paused = paused_; emit Paused(paused_);
    }
    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
    }
    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert NotOwner();
        emit OwnershipTransferred(owner, pendingOwner);
        owner = pendingOwner; pendingOwner = address(0);
    }

    // ------------------------------------------------------------------
    // Offers (ETH escrowed here until accepted / cancelled / expired)
    // ------------------------------------------------------------------

    function makeOffer(address nft, uint256 tokenId, uint64 expiresAt)
        external payable nonReentrant whenNotPaused returns (uint256 offerId)
    {
        if (msg.value == 0) revert ZeroPrice();
        if (nft == address(0)) revert ZeroAddress();
        if (expiresAt != 0 && expiresAt <= block.timestamp) revert InvalidExpiry();
        offers.push(Offer(msg.sender, nft, tokenId, msg.value, expiresAt, true));
        offerId = offers.length - 1;
        emit OfferMade(offerId, msg.sender, nft, tokenId, msg.value);
    }

    /// @notice NFT owner accepts an offer. Marketplace must be approved on
    ///         the collection (same as listings). Proceeds use pull pattern.
    function acceptOffer(uint256 offerId) external nonReentrant whenNotPaused {
        Offer storage offer = offers[offerId];
        if (!offer.active) revert OfferInactive();
        if (offer.expiresAt != 0 && block.timestamp > offer.expiresAt) revert OfferExpired();
        if (IERC721(offer.nft).ownerOf(offer.tokenId) != msg.sender) revert NotTokenOwner();
        offer.active = false;
        uint256 price = offer.amountWei;
        (address royaltyReceiver, uint256 royalty) = _royalty(offer.nft, offer.tokenId, price);
        uint256 fee = (price * feeBps) / 10_000;
        if (royalty + fee > price) revert FeesExceedPrice();
        pendingWithdrawals[msg.sender] += price - royalty - fee;
        if (royalty > 0) pendingWithdrawals[royaltyReceiver] += royalty;
        if (fee > 0) pendingWithdrawals[feeRecipient] += fee;
        IERC721(offer.nft).transferFrom(msg.sender, offer.buyer, offer.tokenId);
        emit OfferAccepted(offerId, msg.sender, price, royalty, fee);
    }

    function cancelOffer(uint256 offerId) external nonReentrant {
        Offer storage offer = offers[offerId];
        if (!offer.active) revert OfferInactive();
        if (offer.buyer != msg.sender) revert NotBuyer();
        offer.active = false;
        uint256 amount = offer.amountWei;
        (bool ok,) = msg.sender.call{value: amount}("");
        if (!ok) revert WithdrawFailed();
        emit OfferCancelled(offerId);
    }

    function offerCount() external view returns (uint256) { return offers.length; }
    function listingCount() external view returns (uint256) {
        return listings.length;
    }

    function _royalty(address nft, uint256 tokenId, uint256 price)
        internal
        view
        returns (address receiver, uint256 amount)
    {
        try IERC2981(nft).royaltyInfo(tokenId, price) returns (address r, uint256 a) {
            if (r == address(0)) return (address(0), 0);
            return (r, a);
        } catch {
            return (address(0), 0); // collection has no EIP-2981 royalties
        }
    }
}
