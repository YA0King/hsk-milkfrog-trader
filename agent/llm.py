"""Optional LLM advisor (DeepSeek-compatible OpenAI-style API).

The agent works fully without any key: all strategy decisions are rule-based.
When a key is present, the LLM only *explains* decisions and answers chat
questions — it never moves money by itself.
"""
import requests

from config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

SYSTEM = (
    "You are the MilkFrog Trader, a friendly AI trading agent on HSK Chain. "
    "You trade WHSK against USDT on HSKSwap through a guard-railed vault. "
    "Answer briefly, in the user's language (Chinese if the user writes Chinese). "
    "Never invent prices or trades; only use the context given to you."
)


def available():
    return bool(LLM_API_KEY)


def explain_signal(signal, balances, price):
    """One-sentence plain-language explanation of the current signal."""
    if not available():
        return None
    context = (
        f"Current WHSK price: ${price:.4f}. Signal: {signal['action']} "
        f"({signal.get('reason', '')}). Vault balances: {balances}. "
        f"MA gap: {signal.get('ma_gap_pct', 0):.2f}%, z-score: {signal.get('z_score', 0):.2f}."
    )
    return _chat(
        [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": f"Explain this trading signal in one short sentence for a non-expert: {context}",
            },
        ]
    )


def answer_question(question, context):
    if not available():
        return None
    return _chat(
        [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Context: {context}\n\nQuestion: {question}"},
        ]
    )


def _chat(messages):
    try:
        r = requests.post(
            LLM_BASE_URL.rstrip("/") + "/chat/completions",
            headers={
                "Authorization": f"Bearer {LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json={"model": LLM_MODEL, "messages": messages, "temperature": 0.3},
            timeout=30,
        )
        data = r.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        return None
