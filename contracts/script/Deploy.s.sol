// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import "forge-std/Script.sol";
import "../src/MilkFrogVault.sol";

/// @notice Deploy MilkFrogVault to HSK Chain.
/// Usage:
///   forge script script/Deploy.s.sol --rpc-url $HSK_RPC --broadcast \
///       --private-key $DEPLOYER_KEY
/// Env: FACTORY, OWNER, AGENT, USDT, WHSK, MAX_TRADE_USDT, MAX_TRADE_WHSK
contract Deploy is Script {
    function run() external {
        address factory = vm.envAddress("FACTORY");
        address owner = vm.envAddress("OWNER");
        address agent = vm.envAddress("AGENT");
        address usdt = vm.envAddress("USDT");
        address whsk = vm.envAddress("WHSK");
        uint256 maxTradeUsdt = vm.envUint("MAX_TRADE_USDT");
        uint256 maxTradeWhsk = vm.envUint("MAX_TRADE_WHSK");

        vm.startBroadcast();
        MilkFrogVault vault = new MilkFrogVault(factory, owner, agent);
        vault.setAllowed(usdt, true);
        vault.setAllowed(whsk, true);
        vault.setLimits(usdt, maxTradeUsdt, maxTradeUsdt * 10);
        vault.setLimits(whsk, maxTradeWhsk, maxTradeWhsk * 10);
        vm.stopBroadcast();

        console.log("MilkFrogVault deployed at:", address(vault));
        console.log("owner:", owner);
        console.log("agent:", agent);
    }
}
