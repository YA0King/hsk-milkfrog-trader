# Router note: why the vault swaps against the pool directly

## Finding

On a mainnet fork (block 30589351), calling HSKSwap's `SwapRouter02`
(`0x2c16f75b95Cf1390c328aB70e2CEE7f4b80bD8F3`) `exactInputSingle` reverts
with **empty revert data (0 bytes)** after ~23k gas — no sub-calls, no
reason string. The same failure happens when calling the router directly
from a test contract, so it is not our vault's fault.

What we ruled out before concluding this:

- **Wrong selector** — `cast keccak` confirms
  `exactInputSingle((address,address,uint24,address,uint256,uint256,uint160))`
  = `0x04e45aaf`, and the router's dispatcher does contain that selector.
  (Note: `cast sig` on the same string wrongly returned `0x414bf389` —
  do not trust it for tuple signatures.)
- **Pool problem** — `cast call` on the pool's `slot0()` returns normally;
  the pool is healthy.
- **Deadline** — the fork block's timestamp is in the expected range and the
  deadline used was `timestamp + 300`.

## The router is not a standard Uniswap SwapRouter02

Its dispatcher also exposes V2-style `swapTokensForExactTokens`
(`0x42712a67`) and a `mint` (`0x11ed56c9`, position-manager style) — it is a
custom all-in-one router. Its `slot 0` reads back as `0xffff…ffff` through
the public RPC, which is not a plausible storage value, so we cannot even
verify its internal state. The empty revert has no diagnosable cause from
the outside.

## What we do instead

`MilkFrogVault.executeSwap` calls `pool.swap(...)` directly and pays the
pool in `uniswapV3SwapCallback`. The callback verifies that `msg.sender` is
the pool registered in the factory for that (tokenIn, tokenOut, fee) pair,
and only pays the input token — a fake callback from any other caller
reverts (`BadCallback`, covered by `testFakeCallbackReverts`).

One more pool quirk we hit and fixed: the pool rejects
`sqrtPriceLimitX96 == 0` with `SPL` ("sqrt price limit") — the 0-means-no-limit
convenience lives in the router, not the pool. The vault translates a 0
limit to `MIN_SQRT_RATIO + 1` / `MAX_SQRT_RATIO - 1` depending on direction.

## Verification

`forge test --fork-url https://mainnet.hsk.xyz --fork-block-number 30589351`
— **11/11 pass**, including two real swaps against the live USDT/WHSK pool
(USDT→WHSK and WHSK→USDT) and the fake-callback rejection.
