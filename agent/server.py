"""Dashboard + chat API (Flask). Shows vault state, price, signal, trades,
and a chat box that talks to the agent (agent/chat.py).

Usage:
    python server.py            # http://127.0.0.1:5000
"""
import json
import os

from flask import Flask, jsonify, render_template_string, request

import market
import strategy as strat
from config import NETWORK, STATE_DIR, VAULT_ADDRESS
from executor import load_vault, read_trade_log, vault_value_usd
from risk import RiskManager
from state import State
import chat as chatmod
from run import build_status, current_risk_fraction

app = Flask(__name__)

HTML = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>MilkFrog Trader — HSK Chain</title>
<style>
body{font-family:system-ui,sans-serif;max-width:720px;margin:2em auto;padding:0 1em;color:#222}
h1{font-size:1.4em} .card{border:1px solid #ddd;border-radius:10px;padding:1em;margin:1em 0}
.big{font-size:1.8em;font-weight:700} .muted{color:#666;font-size:.9em}
table{width:100%;border-collapse:collapse} td,th{border-bottom:1px solid #eee;padding:.4em;text-align:left}
#chatlog{height:220px;overflow:auto;border:1px solid #ddd;border-radius:8px;padding:.6em;margin-bottom:.5em}
input[type=text]{width:75%;padding:.5em} button{padding:.5em 1em}
</style></head>
<body>
<h1>🐸 MilkFrog Trader <span class="muted">— HSK Chain · {{ network }}</span></h1>
<div class="card">
  <div class="muted">WHSK 现价 (USDT/WHSK)</div>
  <div class="big" id="price">…</div>
  <div class="muted" id="change"></div>
  <div>信号：<b id="signal">…</b> <span class="muted" id="reason"></span></div>
</div>
<div class="card">
  <div class="muted">金库总值</div>
  <div class="big" id="value">…</div>
  <div class="muted" id="balances"></div>
  <div>仓位盈亏：<b id="pnl">…</b> · 成交 <span id="trades">…</span> 笔</div>
</div>
<div class="card">
  <h3>最近成交</h3>
  <table id="tradeTable"><tr><th>时间</th><th>方向</th><th>数量</th></tr></table>
</div>
<div class="card">
  <h3>和智能体对话</h3>
  <div id="chatlog"></div>
  <input type="text" id="msg" placeholder="比如：持仓、盈亏、行情、暂停…">
  <button onclick="send()">发送</button>
</div>
<script>
async function refresh(){
  const r = await fetch('/api/status'); const s = await r.json();
  document.getElementById('price').textContent = '$' + s.price.toFixed(4);
  document.getElementById('change').textContent = '24h ' + (s.change_24h_pct>=0?'+':'') + s.change_24h_pct.toFixed(2) + '%';
  document.getElementById('signal').textContent = s.signal.action;
  document.getElementById('reason').textContent = s.signal.reason || '';
  document.getElementById('value').textContent = '$' + s.value_usd.toFixed(2);
  document.getElementById('balances').textContent = s.balances.USDT.toFixed(2) + ' USDT + ' + s.balances.WHSK.toFixed(2) + ' WHSK';
  document.getElementById('pnl').textContent = (s.position_pnl_pct>=0?'+':'') + s.position_pnl_pct.toFixed(2) + '%';
  document.getElementById('trades').textContent = s.trade_count;
  const tb = document.getElementById('tradeTable');
  tb.innerHTML = '<tr><th>时间</th><th>方向</th><th>数量</th></tr>';
  (s.recent_trades||[]).slice(-5).reverse().forEach(t=>{
    const tr = document.createElement('tr');
    tr.innerHTML = '<td>'+new Date(t.time*1000).toLocaleString()+'</td><td>'+t.token_in+' → '+t.token_out+'</td><td>'+t.amount_in.toFixed(2)+' → '+t.amount_out.toFixed(4)+'</td>';
    tb.appendChild(tr);
  });
}
async function send(){
  const inp = document.getElementById('msg'); const text = inp.value.trim(); if(!text) return;
  const log = document.getElementById('chatlog');
  log.innerHTML += '<div><b>你：</b> ' + text + '</div>'; inp.value='';
  const r = await fetch('/api/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message: text})});
  const d = await r.json();
  log.innerHTML += '<div><b>🐸：</b> ' + d.reply.replace(/\\n/g,'<br>') + '</div>';
  log.scrollTop = log.scrollHeight;
}
document.getElementById('msg').addEventListener('keydown', e=>{ if(e.key==='Enter') send(); });
refresh(); setInterval(refresh, 30000);
</script></body></html>
"""


def get_status():
    w3 = market.connect()
    vault = load_vault(w3)
    state = State()
    price, _ = market.get_spot_price(w3)
    series = market.fetch_swap_history(limit=1000)
    hourly = market.hourly_closes(series)
    signal = strat.compute_signal(hourly, price, entry_price=state.data.get("entry_price"))
    return build_status(w3, vault, price, hourly, signal, state)


@app.route("/")
def index():
    return render_template_string(HTML, network=NETWORK)


@app.route("/api/status")
def api_status():
    try:
        return jsonify(get_status())
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/chat", methods=["POST"])
def api_chat():
    message = request.json.get("message", "")
    risk = RiskManager()

    def set_risk(level):
        with open(os.path.join(STATE_DIR, "risk_level.json"), "w") as f:
            json.dump({"level": level}, f)

    actions = {
        "pause": lambda: risk.set_paused(True),
        "resume": lambda: risk.set_paused(False),
        "set_risk": set_risk,
    }
    try:
        status = get_status()
    except Exception as e:
        return jsonify({"reply": f"暂时读不到链上数据：{e}"})
    return jsonify({"reply": chatmod.handle(message, status, actions)})


if __name__ == "__main__":
    print(f"Vault: {VAULT_ADDRESS or '(not deployed yet — set VAULT_ADDRESS)'}")
    app.run(host="127.0.0.1", port=5000)
