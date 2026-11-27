// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Test.sol";
import "../src/MilkFrogVault.sol";

/// @notice Fork tests against REAL HSK Chain mainnet state (HSKSwap pools).
///          Run: forge test --fork-url https://mainnet.hsk.xyz --fork-block-number 30680863 -vv
contract MilkFrogVaultTest is Test {
    // HSK Chain mainnet (chain 177), verified 2026-11-24
    address constant ROUTER = 0x2c16f75b95Cf1390c328aB70e2CEE7f4b80bD8F3;
    address constant FACTORY = 0x972cA9D1662F5e029cD18327D29026532E84c742;
    address constant USDT = 0xF1B50eD67A9e2CC94Ad3c477779E2d4cBfFf9029; // 6 decimals
    address constant WHSK = 0xB210D2120d57b758EE163cFfb43e73728c471Cf1; // 18 decimals
    address constant POOL_USDT_WHSK = 0x4ff515761864e7838B0AdB8b5b2B8B7A068905dC;
    uint24 constant FEE = 3000;

    MilkFrogVault vault;
    address owner = address(this);
    address agent = address(0xA6E17);
    address stranger = address(0xBAD);

    function setUp() public {
        vault = new MilkFrogVault(FACTORY, owner, agent);
        vault.setAllowed(USDT, true);
        vault.setAllowed(WHSK, true);
        vault.setLimits(USDT, 1_000 * 1e6, 10_000 * 1e6);
        vault.setLimits(WHSK, 1_000 ether, 10_000 ether);
        // fund owner with 10,000 USDT and deposit 1,000 USDT
        deal(USDT, owner, 10_000 * 1e6);
        IERC20(USDT).approve(address(vault), 1_000 * 1e6);
        vault.deposit(USDT, 1_000 * 1e6);
    }

    function _swapAsAgent(address tokenIn, address tokenOut, uint256 amountIn) internal returns (uint256) {
        uint256 expected = vault.expectedOut(tokenIn, tokenOut, FEE, amountIn);
        uint256 minOut = (expected * 99) / 100; // 1% tolerance, matches vault maxSlippageBps
        vm.prank(agent);
        return vault.executeSwap(tokenIn, tokenOut, FEE, amountIn, minOut, 0);
    }

    function testSwapUsdtToWhsk() public {
        uint256 out = _swapAsAgent(USDT, WHSK, 100 * 1e6);
        assertGt(out, 0, "no WHSK received");
        assertGt(IERC20(WHSK).balanceOf(address(vault)), 0, "vault holds no WHSK");
        assertEq(vault.tradeCount(), 1, "trade not recorded");
        MilkFrogVault.Trade memory t = vault.getTrade(0);
        assertEq(t.amountIn, 100 * 1e6);
        assertEq(t.amountOut, out);
    }

    function testReverseSwapWhskToUsdt() public {
        _swapAsAgent(USDT, WHSK, 100 * 1e6);
        vm.warp(block.timestamp + 6 minutes);
        uint256 whskBal = IERC20(WHSK).balanceOf(address(vault));
        uint256 out = _swapAsAgent(WHSK, USDT, whskBal / 2);
        assertGt(out, 0, "no USDT received back");
        assertEq(vault.tradeCount(), 2);
    }

    function testOnlyAgentCanSwap() public {
        vm.prank(stranger);
        vm.expectRevert(MilkFrogVault.NotAgent.selector);
        vault.executeSwap(USDT, WHSK, FEE, 10 * 1e6, 1, 0);
    }

    function testTradeSizeCap() public {
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.AmountTooLarge.selector);
        vault.executeSwap(USDT, WHSK, FEE, 2_000 * 1e6, 1, 0); // cap is 1,000 USDT
    }

    function testDisallowedToken() public {
        address random = address(0x1234);
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.TokenNotAllowed.selector);
        vault.executeSwap(random, WHSK, FEE, 10, 1, 0);
    }

    function testSlippageGuardRejectsZeroMinOut() public {
        // agent must pass a minOut at least as good as the on-chain spot check
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.SlippageTooHigh.selector);
        vault.executeSwap(USDT, WHSK, FEE, 100 * 1e6, 0, 0);
    }

    function testCooldown() public {
        _swapAsAgent(USDT, WHSK, 10 * 1e6);
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.CooldownActive.selector);
        vault.executeSwap(USDT, WHSK, FEE, 10 * 1e6, 1, 0);
        vm.warp(block.timestamp + 6 minutes);
        _swapAsAgent(USDT, WHSK, 10 * 1e6); // works after cooldown
        assertEq(vault.tradeCount(), 2);
    }

    function testDailyCap() public {
        vault.setLimits(USDT, 1_000 * 1e6, 50 * 1e6); // daily cap 50 USDT
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.DailyCapExceeded.selector);
        vault.executeSwap(USDT, WHSK, FEE, 100 * 1e6, 1, 0);
    }

    function testPauseBlocksSwapsButNotWithdraw() public {
        vault.setPaused(true);
        vm.prank(agent);
        vm.expectRevert(MilkFrogVault.IsPaused.selector);
        vault.executeSwap(USDT, WHSK, FEE, 10 * 1e6, 1, 0);
        // owner can still rescue funds
        vault.withdraw(USDT, 100 * 1e6, owner);
        assertEq(IERC20(USDT).balanceOf(owner), 9_000 * 1e6 + 100 * 1e6);
    }

    function testPoolSpotPriceSane() public {
        // USDT/WHSK spot: 1 WHSK should be worth roughly 0.05–2 USDT
        uint256 expected = vault.expectedOut(WHSK, USDT, FEE, 1 ether);
        assertGt(expected, 0.05 * 1e6, "WHSK worthless?");
        assertLt(expected, 2 * 1e6, "WHSK absurdly expensive?");
    }

    function testFakeCallbackReverts() public {
        // A random caller cannot trigger the swap callback to drain funds.
        vm.prank(stranger);
        vm.expectRevert(MilkFrogVault.BadCallback.selector);
        vault.uniswapV3SwapCallback(int256(10 * 1e6), 0, abi.encode(USDT, WHSK, FEE));
    }
}
