"""Conversational interface (Chinese + English).

Rule-based intent parsing — no API key needed. When the LLM advisor is
available it polishes free-form answers; facts always come from chain state.
"""
import re

import llm


def _fmt_usd(x):
    return f"${x:,.2f}"


def build_context(status):
    return (
        f"WHSK price ${status['price']:.4f} (24h change {status.get('change_24h_pct', 0):+.2f}%). "
        f"Signal: {status['signal']['action']} — {status['signal'].get('reason', '')}. "
        f"Vault: {status['balances']['USDT']:.2f} USDT + {status['balances']['WHSK']:.2f} WHSK "
        f"(total {_fmt_usd(status['value_usd'])}). "
        f"Position P&L: {status.get('position_pnl_pct', 0):+.2f}%. "
        f"Trades so far: {status['trade_count']}."
    )


def handle(message, status, actions):
    """actions: dict with callables pause(), resume(), set_risk(level)."""
    msg = message.strip().lower()
    ctx = build_context(status)

    if re.search(r"(help|帮助|怎么用|指令|能做|命令)", msg):
        return (
            "我可以帮你：\n"
            "• 问「持仓」/「余额」：看金库里有多少钱\n"
            "• 问「盈亏」：看当前仓位赚了还是亏了\n"
            "• 问「行情」/「价格」/「信号」：看 WHSK 现价和交易信号\n"
            "• 问「交易记录」：看最近成交\n"
            "• 说「暂停」/「恢复」：让智能体停下来或继续跑\n"
            "• 说「风险低/中/高」：调整仓位大小"
        )
    if re.search(r"(持仓|余额|有多少钱|balance|position|holdings)", msg):
        return (
            f"金库现在有 {status['balances']['USDT']:.2f} USDT 和 "
            f"{status['balances']['WHSK']:.2f} WHSK，总值 {_fmt_usd(status['value_usd'])}。"
        )
    if re.search(r"(盈亏|赚|亏|pnl|profit|return)", msg):
        pnl = status.get("position_pnl_pct", 0)
        word = "赚" if pnl >= 0 else "亏"
        return f"当前仓位{word}了 {abs(pnl):.2f}%（相对建仓价）。总共成交 {status['trade_count']} 笔。"
    if re.search(r"(行情|价格|信号|price|signal|走势|涨|跌)", msg):
        s = status["signal"]
        return (
            f"WHSK 现价 ${status['price']:.4f}，24 小时变化 {status.get('change_24h_pct', 0):+.2f}%。\n"
            f"当前信号：{s['action']} —— {s.get('reason', '')}"
        )
    if re.search(r"(记录|历史|成交|交易|trades|history)", msg):
        trades = status.get("recent_trades", [])
        if not trades:
            return "还没有成交记录。"
        lines = ["最近成交："]
        for t in trades[-5:]:
            lines.append(
                f"• {t['token_in']} → {t['token_out']}：{t['amount_in']} → {t['amount_out']}"
            )
        return "\n".join(lines)
    if re.search(r"(暂停|停|pause|stop|halt)", msg):
        actions["pause"]()
        return "已暂停，智能体不会再开新仓。金库里的钱还在，随时可以恢复。"
    if re.search(r"(恢复|继续|resume|继续跑|启动)", msg):
        actions["resume"]()
        return "已恢复，智能体继续按信号跑。"
    if re.search(r"风险低|低风险|保守", msg):
        actions["set_risk"]("low")
        return "已切到低风险：每笔最多用 10% 的仓位。"
    if re.search(r"风险高|高风险|激进", msg):
        actions["set_risk"]("high")
        return "已切到高风险：每笔最多用 40% 的仓位。注意回撤会变大。"
    if re.search(r"风险中|中等风险", msg):
        actions["set_risk"]("medium")
        return "已切回中等风险：每笔用 25% 的仓位。"

    # free-form: ask the LLM, fall back to a helpful pointer
    answer = llm.answer_question(message, ctx)
    if answer:
        return answer
    return "我没太听懂。你可以问我：持仓、盈亏、行情、交易记录，或者说暂停/恢复。输入「帮助」看全部指令。"
