"""ENSIM Trade Center -- automatic trader.

Signal: mean-reversion around three moving averages (EMA 15, 30 and 60 ticks),
averaged. Each run:
  1. reads the market, my holdings and the organizer's leaderboard;
  2. computes one signal per product (compute_signal);
  3. applies the feasibility rules (never sell more than I hold, budget guard);
  4. writes decision.json + the dashboard files (log, performance, backtest).

Why three EMAs instead of one: the market's hidden cycles do not all have the
same length (on the observed history A repeats every ~48 ticks, B ~96, C ~24).
One window is tuned to one cycle length; the average of three works on all of
them. Tested on 270 simulated markets built with the organizer's own price
formula and random hidden parameters (scripts/robustness.py): it beats
"do nothing" in about 9 markets out of 10, and its worst 10 % of markets are
better than with the single EMA30 I started with.
"""
import json
import os
import sys
import time

import requests

# --- my registration ---------------------------------------------------------
TRADER_ID = os.environ.get("TRADER_ID") or "adamhassen"   # my id in the organizer's registry.json
BASE = "https://raw.githubusercontent.com/exofri/ensim-trade-center/refs/heads/main"
MARKET_URL = os.environ.get("MARKET_URL", f"{BASE}/docs/data/market.json")
HOLDINGS_URL = os.environ.get("HOLDINGS_URL", f"{BASE}/traders/{TRADER_ID}/holdings.json")
LEADERBOARD_URL = os.environ.get("LEADERBOARD_URL", f"{BASE}/docs/data/leaderboard.json")
# -----------------------------------------------------------------------------

MIN_MONEY_RESERVE = 50
EMA_SPANS = (15, 30, 60)   # three "normal value" horizons, in ticks
SCALE = 10.0               # a 10 % gap to the normal value = full signal (±1)
MIN_HISTORY = 10           # below this: no trade
START = {"money": 1000.0, "units": 1000.0}   # what every trader starts with
BASELINES = ["random_trader", "random_buyer", "random_seller"]
OUT = os.environ.get("OUT_DIR", ".")
DATA = os.path.join(OUT, "docs", "data")


def fetch_json(url):
    resp = requests.get(url, proxies={"http": None, "https": None}, timeout=(10, 20))
    resp.raise_for_status()
    return resp.json()


def ema(prices, span):
    alpha = 2 / (span + 1)
    e = prices[0]
    for x in prices[1:]:
        e = alpha * x + (1 - alpha) * e
    return e


def deviations(prices):
    """Relative gap of the last price to each EMA (positive = price is 'expensive')."""
    if len(prices) < MIN_HISTORY:
        return {s: 0.0 for s in EMA_SPANS}
    return {s: (prices[-1] - ema(prices[-3 * s:], s)) / prices[-1] for s in EMA_SPANS}


def compute_signal(prices):
    """
    Price = slow trend + cycle + noise, and the organizer's formula pulls the price
    halfway back to its trend every tick -- so a gap to the normal value is
    temporary. Above the normal value -> sell, below -> buy. Decisions are a FLOW
    (100 x signal units traded every tick), so selling high and buying back lower
    adds up tick after tick.
    Signal = average over the 3 EMAs of clip(-gap x SCALE, -1, 1).
    """
    dev = deviations(prices)
    return sum(max(-1.0, min(1.0, -d * SCALE)) for d in dev.values()) / len(dev)


def apply_feasibility(signal, units_held):
    # I cannot sell more than I hold: the sale is capped.
    if signal < 0:
        return max(signal, -units_held / 100)
    return signal


def apply_budget_guard(raw_signal, money, price, reserve=MIN_MONEY_RESERVE):
    # Provided by the manual: a buy that would spend into the reserve is scaled
    # down, not zeroed; a sell is never touched.
    if raw_signal <= 0:
        return raw_signal
    if money <= reserve:
        return 0.0
    max_affordable_units = (money - reserve) / price
    desired_units = 100 * raw_signal
    if desired_units <= max_affordable_units:
        return raw_signal
    return round(max_affordable_units / 100, 3)


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)


def execute(state, p, signal, price):
    """Same execution rules as the organizer's market_tick.py."""
    money, units = state["money"], state["units"]
    if signal > 0:
        u = min(100 * signal, money / price)
        state["money"] -= u * price
        units[p] += u
    elif signal < 0:
        u = min(100 * -signal, units[p])
        state["money"] += u * price
        units[p] -= u


def backtest(history, products):
    """Replay the strategy on the whole history, starting like every trader
    (1000 cash + 1000 units of each product). Realistic timing: the decision used
    at tick i only knows prices up to tick i-1 (the market reads my file before
    it computes the new price), and is executed at the new price."""
    st = {"money": START["money"], "units": {p: START["units"] for p in products}}
    rows = []
    for i, row in enumerate(history):
        for p in products:
            seen = [r[p] for r in history[:i]]
            s = compute_signal(seen) if seen else 0.0
            s = apply_budget_guard(apply_feasibility(s, st["units"][p]), st["money"], row[p])
            execute(st, p, s, row[p])
        strat = st["money"] + sum(st["units"][p] * row[p] for p in products)
        hold = START["money"] + sum(START["units"] * row[p] for p in products)
        rows.append({"t": row["t"], "strategy": round(strat, 2), "hold": round(hold, 2)})
    return {"start_value": rows[0]["hold"] if rows else None, "rows": rows,
            "note": "decision at tick i uses prices up to i-1, executed at price i"}


def main():
    try:
        market = fetch_json(MARKET_URL)
    except Exception as e:
        # Without prices there is nothing to decide on: keep the last decision
        # (the market keeps reading it) and fail loudly so the workflow shows red.
        sys.exit(f"market feed unavailable ({e}) -- decision.json left unchanged")

    registered = True
    try:
        holdings = fetch_json(HOLDINGS_URL)
    except Exception as e:
        # Not registered by the organizer yet (no holdings file): trade nothing,
        # but still build the dashboard and the backtest.
        print(f"holdings unavailable ({e}) -- not registered yet? writing a hold decision (all 0)")
        registered = False
        holdings = {"money": START["money"], "products": {}}

    products, history = market["products"], market["history"]
    t = history[-1]["t"] if history else 0
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    decision, signals, reasons = {}, {}, []
    for p in products:
        prices = [row[p] for row in history]
        px = prices[-1] if prices else 0
        raw = compute_signal(prices)
        held = holdings["products"].get(p, START["units"])
        final = round(apply_budget_guard(apply_feasibility(raw, held), holdings["money"], px), 3) if registered else 0.0
        decision[p] = final
        dev = deviations(prices)
        signals[p] = {"price": px,
                      "emas": {str(s): round(ema(prices[-3 * s:], s), 4) for s in EMA_SPANS} if prices else {},
                      "deviation_pct": {str(s): round(d * 100, 2) for s, d in dev.items()},
                      "raw": round(raw, 3), "final": final}
        avg_dev = sum(dev.values()) / len(dev)
        word = "au-dessus" if avg_dev > 0 else "en dessous"
        act = "vente" if final < 0 else "achat" if final > 0 else "attente"
        why = f"{p}: prix {px:.3f}, {abs(avg_dev) * 100:.1f}% {word} de sa valeur normale -> {act} {final:+.2f}"
        if not registered:
            why += " (pas encore inscrit : attente)"
        elif final != round(raw, 3):
            why += f" (signal brut {raw:+.2f} limite par stock/budget)"
        reasons.append(why)

    decision["updated_at"] = now
    save(os.path.join(OUT, "decision.json"), decision)

    # --- dashboard files ------------------------------------------------------
    save(os.path.join(DATA, "config.json"), {"trader_id": TRADER_ID, "registered": registered,
                                              "ema_spans": list(EMA_SPANS), "scale": SCALE,
                                              "products": products})
    if registered:
        log = load(os.path.join(DATA, "decision_log.json"), [])
        if not log or log[-1].get("t") != t:
            log.append({"timestamp": now, "t": t, "decision": {p: decision[p] for p in products},
                        "reason": " | ".join(reasons), "money": round(holdings["money"], 2),
                        "units": {p: round(holdings["products"].get(p, 0), 1) for p in products}})
        save(os.path.join(DATA, "decision_log.json"), log[-500:])

        try:
            lb = fetch_json(LEADERBOARD_URL)["leaderboard"]
            values = {r["id"]: r["total_value"] for r in lb}
            rank = next((i + 1 for i, r in enumerate(lb) if r["id"] == TRADER_ID), None)
            perf = load(os.path.join(DATA, "performance.json"), [])
            if not perf or perf[-1].get("t") != t:
                perf.append({"timestamp": now, "t": t, "rank": rank, "n_traders": len(lb),
                             "me": values.get(TRADER_ID), **{b: values.get(b) for b in BASELINES}})
            save(os.path.join(DATA, "performance.json"), perf[-2000:])
        except Exception as e:   # the leaderboard is a bonus: never block the decision
            print(f"leaderboard unavailable: {e}")

    save(os.path.join(DATA, "backtest.json"), backtest(history, products))
    save(os.path.join(DATA, "signals.json"), {"timestamp": now, "t": t, "signals": signals})
    print(f"Wrote decision.json: {decision}")
    print("\n".join(reasons))


if __name__ == "__main__":
    main()
