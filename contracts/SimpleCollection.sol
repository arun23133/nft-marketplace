// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

interface IERC721Receiver {
    function onERC721Received(address operator, address from, uint256 tokenId, bytes calldata data)
        external
        returns (bytes4);
}

/// @title SimpleCollection
/// @notice Minimal ERC-721 style NFT collection: capped supply, paid mint,
///         per-token URI, approvals and safe transfers.
/// @dev UNAUDITED - testnet / educational use only. Implements the core
///      ERC-721 surface marketplaces rely on (ownerOf, transferFrom,
///      approve, setApprovalForAll, tokenURI, supportsInterface) plus
///      EIP-2981 royaltyInfo so NFTMarketplace can pay creator royalties.
contract SimpleCollection {
    string public name;
    string public symbol;
    string public baseURI;
    uint256 public immutable maxSupply;
    uint256 public mintPriceWei;
    address public owner;
    address public royaltyReceiver;
    uint256 public royaltyBps; // basis points, e.g. 500 = 5%

    uint256 public totalMinted;
    bool public mintPaused;
    address public pendingOwner;
    uint256 public maxPerWallet; // 0 = unlimited
    mapping(uint256 => address) private _owners;
    mapping(address => uint256) public balanceOf;
    mapping(address => uint256) public mintedPerWallet;
    mapping(uint256 => address) public getApproved;
    mapping(address => mapping(address => bool)) public isApprovedForAll;

    event Transfer(address indexed from, address indexed to, uint256 indexed tokenId);
    event Approval(address indexed owner_, address indexed approved, uint256 indexed tokenId);
    event ApprovalForAll(address indexed owner_, address indexed operator, bool approved);
    event MintPaused(bool paused);
    event RoyaltyUpdated(address receiver, uint256 royaltyBps);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    error NotOwner();
    error SoldOut();
    error WrongPayment();
    error NonexistentToken();
    error NotTokenOwner();
    error NotApproved();
    error ZeroAddress();
    error UnsafeRecipient();
    error RoyaltyTooHigh();
    error WithdrawFailed();
    error MintIsPaused();
    error WalletMintLimit();
    error BatchTooLarge();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    constructor(
        string memory name_,
        string memory symbol_,
        string memory baseURI_,
        uint256 maxSupply_,
        uint256 mintPriceWei_,
        address royaltyReceiver_,
        uint256 royaltyBps_
    ) {
        if (royaltyBps_ > 2000) revert RoyaltyTooHigh(); // cap royalties at 20%
        if (maxSupply_ == 0) revert SoldOut();
        name = name_;
        symbol = symbol_;
        baseURI = baseURI_;
        maxSupply = maxSupply_;
        mintPriceWei = mintPriceWei_;
        owner = msg.sender;
        royaltyReceiver = royaltyReceiver_ == address(0) ? msg.sender : royaltyReceiver_;
        royaltyBps = royaltyBps_;
    }

    // ------------------------------------------------------------------
    // Minting
    // ------------------------------------------------------------------

    /// @notice Mint the next token id to the caller. Exact payment required.
    function mint() external payable returns (uint256 tokenId) {
        return _mintOne();
    }

    /// @notice Mint up to 20 at once; exact total payment required.
    function mintBatch(uint256 count) external payable returns (uint256 firstTokenId) {
        if (count == 0 || count > 20) revert BatchTooLarge();
        if (msg.value != mintPriceWei * count) revert WrongPayment();
        firstTokenId = totalMinted + 1;
        for (uint256 i = 0; i < count; i++) _mintOneInternal();
    }

    function _mintOne() internal returns (uint256 tokenId) {
        if (msg.value != mintPriceWei) revert WrongPayment();
        return _mintOneInternal();
    }
    function _mintOneInternal() internal returns (uint256 tokenId) {
        if (mintPaused) revert MintIsPaused();
        if (totalMinted >= maxSupply) revert SoldOut();
        // Cap on cumulative mints, not current balance: transferring tokens
        // away must not reset the per-wallet mint allowance.
        if (maxPerWallet != 0 && mintedPerWallet[msg.sender] >= maxPerWallet) revert WalletMintLimit();
        tokenId = ++totalMinted; // ids start at 1
        mintedPerWallet[msg.sender] += 1;
        _owners[tokenId] = msg.sender;
        balanceOf[msg.sender] += 1;
        emit Transfer(address(0), msg.sender, tokenId);
    }
    function setMintPaused(bool paused_) external onlyOwner {
        mintPaused = paused_; emit MintPaused(paused_);
    }
    event MaxPerWalletUpdated(uint256 maxPerWallet);
    function setMaxPerWallet(uint256 max_) external onlyOwner {
        maxPerWallet = max_; emit MaxPerWalletUpdated(max_);
    }
    function setRoyalty(address receiver, uint256 royaltyBps_) external onlyOwner {
        if (royaltyBps_ > 2000) revert RoyaltyTooHigh();
        if (receiver != address(0)) royaltyReceiver = receiver;
        royaltyBps = royaltyBps_;
        emit RoyaltyUpdated(royaltyReceiver, royaltyBps);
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
    function remainingSupply() external view returns (uint256) {
        return maxSupply - totalMinted;
    }

    event MintPriceUpdated(uint256 mintPriceWei);
    event BaseURIUpdated(string baseURI);
    event Withdrawn(address indexed to, uint256 amount);
    function setMintPrice(uint256 priceWei) external onlyOwner {
        mintPriceWei = priceWei; emit MintPriceUpdated(priceWei);
    }

    function setBaseURI(string calldata baseURI_) external onlyOwner {
        baseURI = baseURI_; emit BaseURIUpdated(baseURI_);
    }

    function withdraw() external onlyOwner {
        uint256 amount = address(this).balance;
        (bool ok,) = owner.call{value: amount}("");
        if (!ok) revert WithdrawFailed();
        emit Withdrawn(owner, amount);
    }

    // ------------------------------------------------------------------
    // ERC-721 core
    // ------------------------------------------------------------------

    function ownerOf(uint256 tokenId) public view returns (address) {
        address tokenOwner = _owners[tokenId];
        if (tokenOwner == address(0)) revert NonexistentToken();
        return tokenOwner;
    }

    function tokenURI(uint256 tokenId) external view returns (string memory) {
        ownerOf(tokenId); // reverts for nonexistent tokens
        return string(abi.encodePacked(baseURI, _toString(tokenId), ".json"));
    }

    function approve(address to, uint256 tokenId) external {
        address tokenOwner = ownerOf(tokenId);
        if (msg.sender != tokenOwner && !isApprovedForAll[tokenOwner][msg.sender]) {
            revert NotApproved();
        }
        getApproved[tokenId] = to;
        emit Approval(tokenOwner, to, tokenId);
    }

    function setApprovalForAll(address operator, bool approved) external {
        if (operator == address(0)) revert ZeroAddress();
        isApprovedForAll[msg.sender][operator] = approved;
        emit ApprovalForAll(msg.sender, operator, approved);
    }

    function transferFrom(address from, address to, uint256 tokenId) public {
        if (ownerOf(tokenId) != from) revert NotTokenOwner();
        if (
            msg.sender != from && getApproved[tokenId] != msg.sender
                && !isApprovedForAll[from][msg.sender]
        ) revert NotApproved();
        if (to == address(0)) revert ZeroAddress();
        getApproved[tokenId] = address(0);
        balanceOf[from] -= 1;
        balanceOf[to] += 1;
        _owners[tokenId] = to;
        emit Transfer(from, to, tokenId);
    }

    function safeTransferFrom(address from, address to, uint256 tokenId) external {
        safeTransferFrom(from, to, tokenId, "");
    }

    function safeTransferFrom(address from, address to, uint256 tokenId, bytes memory data)
        public
    {
        transferFrom(from, to, tokenId);
        if (to.code.length > 0) {
            bytes4 result = IERC721Receiver(to).onERC721Received(msg.sender, from, tokenId, data);
            if (result != IERC721Receiver.onERC721Received.selector) revert UnsafeRecipient();
        }
    }

    // ------------------------------------------------------------------
    // EIP-2981 royalties + ERC-165
    // ------------------------------------------------------------------

    function royaltyInfo(uint256, uint256 salePrice)
        external
        view
        returns (address receiver, uint256 royaltyAmount)
    {
        return (royaltyReceiver, (salePrice * royaltyBps) / 10_000);
    }

    function supportsInterface(bytes4 interfaceId) external pure returns (bool) {
        return interfaceId == 0x01ffc9a7 // ERC-165
            || interfaceId == 0x80ac58cd // ERC-721
            || interfaceId == 0x5b5e139f // ERC-721 Metadata
            || interfaceId == 0x2a55205a; // EIP-2981
    }

    function _toString(uint256 value) internal pure returns (string memory) {
        if (value == 0) return "0";
        uint256 digits;
        uint256 temp = value;
        while (temp != 0) {
            digits++;
            temp /= 10;
        }
        bytes memory buffer = new bytes(digits);
        while (value != 0) {
            digits--;
            buffer[digits] = bytes1(uint8(48 + (value % 10)));
            value /= 10;
        }
        return string(buffer);
    }
}
