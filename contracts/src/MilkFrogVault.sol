// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title MilkFrogVault — guard-railed vault for an AI trading agent on HSKSwap
/// @notice The vault holds funds and swaps DIRECTLY against HSKSwap (Uniswap V3)
///         pools — no router middleman. Only the designated `agent` (an off-chain
///         bot) may trigger swaps, and every swap is checked ON-CHAIN against:
///         - an allowlist of tokens (no random token can be touched),
///         - a per-trade size cap,
///         - a per-token daily volume cap,
///         - a per-day trade count cap,
///         - a cooldown between trades,
///         - a slippage bound vs the pool's current spot price (read from slot0),
///         - a global pause switch.
///         The owner (human) can deposit, withdraw, change limits, replace the
///         agent and pause everything at any time. A stolen agent key can never
///         drain the vault: the worst case is one capped trade per cooldown.
///         Note: we call the pool directly because the HSKSwap router contract
///         reverts with empty data on a mainnet fork (see docs/ROUTER_NOTE.md).
interface IERC20 {
    function balanceOf(address account) external view returns (uint256);
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
    function approve(address spender, uint256 amount) external returns (bool);
}

interface IUniswapV3Factory {
    function getPool(address tokenA, address tokenB, uint24 fee) external view returns (address pool);
}

interface IUniswapV3Pool {
    function slot0()
        external
        view
        returns (
            uint160 sqrtPriceX96,
            int24 tick,
            uint16 observationIndex,
            uint16 observationCardinality,
            uint16 observationCardinalityNext,
            uint8 feeProtocol,
            bool unlocked
        );
    function swap(
        address recipient,
        bool zeroForOne,
        int256 amountSpecified,
        uint160 sqrtPriceLimitX96,
        bytes calldata data
    ) external returns (int256 amount0, int256 amount1);
    function token0() external view returns (address);
    function token1() external view returns (address);
}

/// @dev Minimal FullMath-style mulDiv with a 512-bit intermediate.
library FullMath {
    /// @notice Calculates floor(a*b/denominator) with full precision.
    function mulDiv(uint256 a, uint256 b, uint256 denominator) internal pure returns (uint256 result) {
        unchecked {
            uint256 prod0;
            uint256 prod1;
            assembly {
                let mm := mulmod(a, b, not(0))
                prod0 := mul(a, b)
                prod1 := sub(sub(mm, prod0), lt(mm, prod0))
            }
            if (prod1 == 0) {
                return prod0 / denominator;
            }
            require(denominator > prod1, "FullMath: overflow");
            uint256 remainder;
            assembly {
                remainder := mulmod(a, b, denominator)
                prod1 := sub(prod1, gt(remainder, prod0))
                prod0 := sub(prod0, remainder)
            }
            uint256 twos = denominator & (~denominator + 1);
            assembly {
                denominator := div(denominator, twos)
                prod0 := div(prod0, twos)
                twos := add(div(sub(0, twos), twos), 1)
            }
            prod0 |= prod1 * twos;
            uint256 inverse = (3 * denominator) ^ 2;
            inverse *= 2 - denominator * inverse;
            inverse *= 2 - denominator * inverse;
            inverse *= 2 - denominator * inverse;
            inverse *= 2 - denominator * inverse;
            inverse *= 2 - denominator * inverse;
            inverse *= 2 - denominator * inverse;
            result = prod0 * inverse;
        }
    }
}

contract MilkFrogVault {
    using FullMath for uint256;

    address public immutable factory;
    address public owner;
    address public agent;
    bool public paused;

    uint256 public constant BPS = 10_000;
    uint256 public maxSlippageBps = 100; // 1%
    uint256 public minTradeInterval = 5 minutes;
    uint256 public lastTradeAt;
    uint256 public maxTradesPerDay = 48;

    mapping(address => bool) public allowedToken;
    mapping(address => uint256) public maxTradeAmount; // per token, raw units
    mapping(address => uint256) public dailyCap; // per token, raw units
    mapping(address => mapping(uint256 => uint256)) public dailyVolume; // token => day => volume
    mapping(address => mapping(uint256 => uint256)) public dailyTradeCount;

    struct Trade {
        uint64 timestamp;
        address tokenIn;
        address tokenOut;
        uint24 fee;
        uint256 amountIn;
        uint256 amountOut;
    }
    Trade[100] public tradeRing;
    uint256 public tradeCount;

    event Deposited(address indexed token, address indexed from, uint256 amount);
    event Withdrawn(address indexed token, address indexed to, uint256 amount);
    event TradeExecuted(
        uint256 indexed id,
        address indexed tokenIn,
        address indexed tokenOut,
        uint256 amountIn,
        uint256 amountOut
    );
    event AgentSet(address indexed agent);
    event LimitsSet(address indexed token, uint256 maxTradeAmount, uint256 dailyCap);
    event Paused(bool paused);

    error NotOwner();
    error NotAgent();
    error IsPaused();
    error TokenNotAllowed();
    error AmountTooLarge();
    error DailyCapExceeded();
    error TooManyTradesToday();
    error CooldownActive();
    error SlippageTooHigh();
    error PoolNotFound();
    error BadPrice();
    error BadCallback();

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }
    modifier onlyAgent() {
        if (msg.sender != agent) revert NotAgent();
        _;
    }

    constructor(address _factory, address _owner, address _agent) {
        factory = _factory;
        owner = _owner;
        agent = _agent;
    }

    receive() external payable {}

    // ---------- owner controls ----------
    function setAgent(address _agent) external onlyOwner {
        agent = _agent;
        emit AgentSet(_agent);
    }

    function transferOwnership(address _owner) external onlyOwner {
        owner = _owner;
    }

    function setAllowed(address token, bool allowed) external onlyOwner {
        allowedToken[token] = allowed;
    }

    function setLimits(address token, uint256 _maxTradeAmount, uint256 _dailyCap) external onlyOwner {
        maxTradeAmount[token] = _maxTradeAmount;
        dailyCap[token] = _dailyCap;
        emit LimitsSet(token, _maxTradeAmount, _dailyCap);
    }

    function setRisk(uint256 _maxSlippageBps, uint256 _minTradeInterval, uint256 _maxTradesPerDay) external onlyOwner {
        require(_maxSlippageBps <= 1000, "slippage too high");
        maxSlippageBps = _maxSlippageBps;
        minTradeInterval = _minTradeInterval;
        maxTradesPerDay = _maxTradesPerDay;
    }

    function setPaused(bool _paused) external onlyOwner {
        paused = _paused;
        emit Paused(_paused);
    }

    // ---------- funds ----------
    function deposit(address token, uint256 amount) external {
        require(allowedToken[token], "token not allowed");
        require(IERC20(token).transferFrom(msg.sender, address(this), amount), "transfer failed");
        emit Deposited(token, msg.sender, amount);
    }

    function withdraw(address token, uint256 amount, address to) external onlyOwner {
        require(IERC20(token).transfer(to, amount), "transfer failed");
        emit Withdrawn(token, to, amount);
    }

    function withdrawNative(uint256 amount, address to) external onlyOwner {
        (bool ok, ) = to.call{value: amount}("");
        require(ok, "native transfer failed");
    }

    function balanceOf(address token) external view returns (uint256) {
        return IERC20(token).balanceOf(address(this));
    }

    // ---------- trading ----------
    /// @notice Agent-only swap directly against the HSKSwap pool, with on-chain guards.
    /// @dev The spot-price check reads the pool's slot0 and bounds the received
    ///      amount against it, so a stale or manipulated `amountOutMinimum`
    ///      from the agent cannot silently dump the vault at a bad price.
    function executeSwap(
        address tokenIn,
        address tokenOut,
        uint24 fee,
        uint256 amountIn,
        uint256 amountOutMinimum,
        uint160 sqrtPriceLimitX96
    ) external onlyAgent returns (uint256 amountOut) {
        (address pool, uint256 minOutBySpot) = _checkTrade(tokenIn, tokenOut, fee, amountIn, amountOutMinimum);
        bool zeroForOne = tokenIn < tokenOut;
        // A 0 limit means "no limit": the pool itself rejects 0 (SPL), so
        // translate it to the extreme tick boundary like the router does.
        uint160 priceLimit = sqrtPriceLimitX96;
        if (priceLimit == 0) {
            priceLimit = zeroForOne
                ? 4295128740 // TickMath.MIN_SQRT_RATIO + 1
                : 1461446703485210103287273052203988822378723970341; // MAX_SQRT_RATIO - 1
        }
        (int256 amount0, int256 amount1) = IUniswapV3Pool(pool).swap(
            address(this),
            zeroForOne,
            int256(amountIn),
            priceLimit,
            abi.encode(tokenIn, tokenOut, fee)
        );
        // amountOut is the negative delta of tokenOut
        amountOut = tokenOut == IUniswapV3Pool(pool).token0()
            ? uint256(-amount0)
            : uint256(-amount1);
        require(amountOut >= minOutBySpot, "bad fill");
        require(amountOut >= amountOutMinimum, "below agent minOut");
        _recordTrade(tokenIn, amountIn);
        uint256 id = tradeCount++;
        tradeRing[id % 100] = Trade({
            timestamp: uint64(block.timestamp),
            tokenIn: tokenIn,
            tokenOut: tokenOut,
            fee: fee,
            amountIn: amountIn,
            amountOut: amountOut
        });
        emit TradeExecuted(id, tokenIn, tokenOut, amountIn, amountOut);
    }

    /// @dev All pre-swap guards. Returns the pool and the spot-implied minimum out.
    function _checkTrade(
        address tokenIn,
        address tokenOut,
        uint24 fee,
        uint256 amountIn,
        uint256 amountOutMinimum
    ) internal returns (address pool, uint256 minOutBySpot) {
        if (paused) revert IsPaused();
        if (!allowedToken[tokenIn] || !allowedToken[tokenOut]) revert TokenNotAllowed();
        if (amountIn == 0 || amountIn > maxTradeAmount[tokenIn]) revert AmountTooLarge();
        if (block.timestamp < lastTradeAt + minTradeInterval) revert CooldownActive();
        uint256 day = block.timestamp / 1 days;
        if (dailyTradeCount[tokenIn][day] >= maxTradesPerDay) revert TooManyTradesToday();
        if (dailyVolume[tokenIn][day] + amountIn > dailyCap[tokenIn]) revert DailyCapExceeded();
        pool = IUniswapV3Factory(factory).getPool(tokenIn, tokenOut, fee);
        if (pool == address(0)) revert PoolNotFound();
        (uint160 sqrtPriceX96, , , , , , ) = IUniswapV3Pool(pool).slot0();
        if (sqrtPriceX96 == 0) revert BadPrice();
        uint256 spotExpected = _expectedOut(tokenIn, tokenOut, amountIn, sqrtPriceX96);
        minOutBySpot = (spotExpected * (BPS - maxSlippageBps)) / BPS;
        if (amountOutMinimum < minOutBySpot) revert SlippageTooHigh();
    }

    function _recordTrade(address tokenIn, uint256 amountIn) internal {
        uint256 day = block.timestamp / 1 days;
        dailyVolume[tokenIn][day] += amountIn;
        dailyTradeCount[tokenIn][day] += 1;
        lastTradeAt = block.timestamp;
    }

    /// @notice Uniswap V3 swap callback: pay the pool exactly what it asks for.
    /// @dev Only a pool registered in the factory for the stated pair/fee may
    ///      call this, and it may only ask for the input token of that pair.
    function uniswapV3SwapCallback(int256 amount0Delta, int256 amount1Delta, bytes calldata data) external {
        (address tokenIn, address tokenOut, uint24 fee) = abi.decode(data, (address, address, uint24));
        address pool = IUniswapV3Factory(factory).getPool(tokenIn, tokenOut, fee);
        if (msg.sender != pool) revert BadCallback();
        address token0 = IUniswapV3Pool(pool).token0();
        if (amount0Delta > 0) {
            require(tokenIn == token0, "callback token mismatch");
            require(IERC20(token0).transfer(msg.sender, uint256(amount0Delta)), "pay failed");
        } else if (amount1Delta > 0) {
            require(tokenIn != token0, "callback token mismatch");
            address token1 = IUniswapV3Pool(pool).token1();
            require(IERC20(token1).transfer(msg.sender, uint256(amount1Delta)), "pay failed");
        }
    }

    /// @notice Spot-price-implied output for `amountIn`, using pool slot0.
    /// @dev price = (sqrtPriceX96 / 2^96)^2 in raw token units. Computed in two
    ///      mulDiv steps to avoid overflow and keep precision.
    function _expectedOut(
        address tokenIn,
        address tokenOut,
        uint256 amountIn,
        uint160 sqrtPriceX96
    ) internal pure returns (uint256) {
        uint256 q = uint256(sqrtPriceX96);
        uint256 q96 = 1 << 96;
        if (tokenIn < tokenOut) {
            // tokenIn == token0: out = amountIn * q^2 / 2^192
            uint256 tmp = FullMath.mulDiv(amountIn, q, q96);
            return FullMath.mulDiv(tmp, q, q96);
        } else {
            // tokenIn == token1: out = amountIn * 2^192 / q^2
            uint256 tmp = FullMath.mulDiv(amountIn, q96, q);
            return FullMath.mulDiv(tmp, q96, q);
        }
    }

    /// @notice Off-chain helper: expected output for a swap at current spot.
    function expectedOut(address tokenIn, address tokenOut, uint24 fee, uint256 amountIn)
        external
        view
        returns (uint256)
    {
        address pool = IUniswapV3Factory(factory).getPool(tokenIn, tokenOut, fee);
        if (pool == address(0)) revert PoolNotFound();
        (uint160 sqrtPriceX96, , , , , , ) = IUniswapV3Pool(pool).slot0();
        if (sqrtPriceX96 == 0) revert BadPrice();
        return _expectedOut(tokenIn, tokenOut, amountIn, sqrtPriceX96);
    }

    function getTrade(uint256 id) external view returns (Trade memory) {
        require(id < tradeCount, "no such trade");
        return tradeRing[id % 100];
    }
}
