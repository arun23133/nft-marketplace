// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IAuction721 {
    function ownerOf(uint256 tokenId) external view returns (address);
    function transferFrom(address from, address to, uint256 tokenId) external;
}
interface IAuction2981 {
    function royaltyInfo(uint256 tokenId, uint256 salePrice)
        external view returns (address receiver, uint256 royaltyAmount);
}

/// @title AuctionHouse
/// @notice English auctions with NFT escrow: seller deposits the NFT,
///         bidders escrow ETH, outbid bidders pull refunds, winner claims
///         the NFT at settlement; royalty + fee split like the marketplace.
/// @dev UNAUDITED - testnet / educational use only.
contract AuctionHouse {
    struct Auction {
        address seller; address nft; uint256 tokenId;
        uint256 reserveWei; uint64 endsAt;
        address highestBidder; uint256 highestBidWei;
        bool settled; bool cancelled;
    }
    address public owner;
    address public feeRecipient;
    uint256 public feeBps; // max 1000
    bool public paused;
    Auction[] public auctions;
    mapping(address => uint256) public pendingWithdrawals;
    uint256 private _lock = 1;

    event AuctionCreated(uint256 indexed auctionId, address indexed seller, address nft,
        uint256 tokenId, uint256 reserveWei, uint64 endsAt);
    event BidPlaced(uint256 indexed auctionId, address indexed bidder, uint256 amountWei);
    event AuctionSettled(uint256 indexed auctionId, address indexed winner, uint256 amountWei);
    event AuctionCancelled(uint256 indexed auctionId);
    event Withdrawn(address indexed account, uint256 amount);
    event Paused(bool paused);

    error NotOwner(); error ContractPaused(); error ZeroPrice(); error InvalidDuration();
    error NotTokenOwner(); error AuctionInactive(); error AuctionEnded(); error AuctionRunning();
    error BidTooLow(); error SellerCannotBid(); error NotSeller(); error HasBids();
    error FeeTooHigh(); error FeesExceedPrice(); error NothingToWithdraw();
    error WithdrawFailed(); error Reentrant();

    modifier onlyOwner() { if (msg.sender != owner) revert NotOwner(); _; }
    modifier nonReentrant() {
        if (_lock != 1) revert Reentrant(); _lock = 2; _; _lock = 1;
    }
    constructor(address feeRecipient_, uint256 feeBps_) {
        if (feeBps_ > 1000) revert FeeTooHigh();
        owner = msg.sender;
        feeRecipient = feeRecipient_ == address(0) ? msg.sender : feeRecipient_;
        feeBps = feeBps_;
    }
    function setPaused(bool paused_) external onlyOwner { paused = paused_; emit Paused(paused_); }
    event FeeUpdated(uint256 feeBps, address feeRecipient);
    function setFee(uint256 feeBps_, address feeRecipient_) external onlyOwner {
        if (feeBps_ > 1000) revert FeeTooHigh();
        feeBps = feeBps_;
        if (feeRecipient_ != address(0)) feeRecipient = feeRecipient_;
        emit FeeUpdated(feeBps, feeRecipient);
    }

    /// @notice Create an auction; NFT is escrowed here (approve first).
    function createAuction(address nft, uint256 tokenId, uint256 reserveWei, uint64 durationSeconds)
        external nonReentrant returns (uint256 auctionId)
    {
        if (paused) revert ContractPaused();
        if (reserveWei == 0) revert ZeroPrice();
        if (durationSeconds == 0) revert InvalidDuration();
        if (IAuction721(nft).ownerOf(tokenId) != msg.sender) revert NotTokenOwner();
        IAuction721(nft).transferFrom(msg.sender, address(this), tokenId);
        auctions.push(Auction(msg.sender, nft, tokenId, reserveWei,
            uint64(block.timestamp) + durationSeconds, address(0), 0, false, false));
        auctionId = auctions.length - 1;
        emit AuctionCreated(auctionId, msg.sender, nft, tokenId, reserveWei,
            auctions[auctionId].endsAt);
    }

    function bid(uint256 auctionId) external payable nonReentrant {
        if (paused) revert ContractPaused();
        Auction storage a = auctions[auctionId];
        if (a.settled || a.cancelled) revert AuctionInactive();
        if (block.timestamp > a.endsAt) revert AuctionEnded();
        if (msg.sender == a.seller) revert SellerCannotBid();
        uint256 increment = (a.highestBidWei * 5) / 100;
        if (increment == 0) increment = 1; // tiny bids must still progress
        uint256 minimum = a.highestBidWei == 0
            ? a.reserveWei
            : a.highestBidWei + increment; // +5% increments (min 1 wei)
        if (msg.value < minimum) revert BidTooLow();
        if (a.highestBidder != address(0)) {
            pendingWithdrawals[a.highestBidder] += a.highestBidWei; // pull refund
        }
        a.highestBidder = msg.sender;
        a.highestBidWei = msg.value;
        emit BidPlaced(auctionId, msg.sender, msg.value);
    }

    function settle(uint256 auctionId) external nonReentrant {
        Auction storage a = auctions[auctionId];
        if (a.settled || a.cancelled) revert AuctionInactive();
        if (block.timestamp <= a.endsAt) revert AuctionRunning();
        a.settled = true;
        if (a.highestBidder == address(0)) {
            IAuction721(a.nft).transferFrom(address(this), a.seller, a.tokenId);
            emit AuctionSettled(auctionId, address(0), 0);
            return;
        }
        uint256 price = a.highestBidWei;
        (address royaltyReceiver, uint256 royalty) = _royalty(a.nft, a.tokenId, price);
        uint256 fee = (price * feeBps) / 10_000;
        // Cap (never revert): a collection that raises royalties after bids
        // must not be able to brick settlement and lock NFT + ETH forever.
        if (royalty + fee > price) royalty = price - fee;
        pendingWithdrawals[a.seller] += price - royalty - fee;
        if (royalty > 0) pendingWithdrawals[royaltyReceiver] += royalty;
        if (fee > 0) pendingWithdrawals[feeRecipient] += fee;
        IAuction721(a.nft).transferFrom(address(this), a.highestBidder, a.tokenId);
        emit AuctionSettled(auctionId, a.highestBidder, price);
    }

    function cancel(uint256 auctionId) external nonReentrant {
        Auction storage a = auctions[auctionId];
        if (a.seller != msg.sender) revert NotSeller();
        if (a.settled || a.cancelled) revert AuctionInactive();
        if (a.highestBidder != address(0)) revert HasBids();
        a.cancelled = true;
        IAuction721(a.nft).transferFrom(address(this), a.seller, a.tokenId);
        emit AuctionCancelled(auctionId);
    }

    function withdraw() external nonReentrant {
        uint256 amount = pendingWithdrawals[msg.sender];
        if (amount == 0) revert NothingToWithdraw();
        pendingWithdrawals[msg.sender] = 0;
        (bool ok,) = msg.sender.call{value: amount}("");
        if (!ok) revert WithdrawFailed();
        emit Withdrawn(msg.sender, amount);
    }
    function auctionCount() external view returns (uint256) { return auctions.length; }
    function _royalty(address nft, uint256 tokenId, uint256 price)
        internal view returns (address, uint256)
    {
        try IAuction2981(nft).royaltyInfo(tokenId, price) returns (address r, uint256 amt) {
            if (r == address(0)) return (address(0), 0);
            return (r, amt);
        } catch { return (address(0), 0); }
    }
}
