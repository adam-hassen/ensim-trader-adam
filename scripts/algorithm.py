"""ENSIM Trade Center -- automatic trader (v3).

Two views of the same product, averaged 50/50:

1. Mean reversion around three moving averages (EMA 15, 30, 60 ticks): a price
   far above its recent average tends to come back down, and the other way round.
2. A calibrated model of the organizer's own price formula. market_tick.py is
   public: the trend is (base + drift*t) * (1 + amp*sin(2*pi*t/period + phase)),
   only the numbers are secret. I estimate them from the observed prices (least
   squares, best period on a grid), then look at where the trend is heading over
   the next eighth of a cycle. Moving averages lag a cycle; the fitted model does
   not, so it sells before the top and buys before the bottom.
   On the real history it finds periods of 47 (A), 99 (B) and 24 (C) ticks with
   R^2 above 0.98. If a fit is poor (R^2 < 0.5) the model is ignored.

Why this mix: most traders in the class will run a plain moving-average rule.
Tested on 300 simulated markets with the organizer's formula and a crowd of such
traders (scripts/robustness.py), the mix beats "do nothing" in every market tried
and roughly halves the drawdown of my v2 (3 EMAs alone).

Each run: read the market, my holdings and the leaderboard; compute one signal per
product (compute_signal); apply the feasibility rules (never sell more than I
hold, keep a cash reserve); write decision.json and the dashboard files.
"""
import json
import os
import sys
import time

import math

import numpy as np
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
MODEL_WEIGHT = 0.5         # share of the cycle model in the final signal
MODEL_SCALE = 20.0         # a 5 % expected move = full model signal
MODEL_MIN_R2 = 0.5         # a poorer fit is ignored (pure EMA signal)
MODEL_WINDOW = 300         # ticks used to calibrate the model
PERIODS = np.unique(np.round(np.geomspace(10, 260, 45)))   # candidate cycle lengths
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


def ema_signal(prices):
    """Average over the 3 EMAs of clip(-gap x SCALE, -1, 1): above the normal value -> sell."""
    dev = deviations(prices)
    return sum(max(-1.0, min(1.0, -d * SCALE)) for d in dev.values()) / len(dev)


def fit_cycle(prices, window=MODEL_WINDOW):
    """Least-squares fit of the organizer's trend shape
    (base + drift*t) * (1 + amp*sin(w*t + phase))
    = a + b*t + c*sin + d*cos + e*t*sin + f*t*cos, for each candidate period.
    Returns the best period, its coefficients and R^2 (None if too little history)."""
    y = np.asarray(prices[-window:], dtype=float)
    n = len(y)
    if n < 40:
        return None
    t = np.arange(n, dtype=float)
    best = None
    for per in PERIODS:
        if per > 0.9 * n:
            continue
        w = 2 * math.pi / per
        sn, cs = np.sin(w * t), np.cos(w * t)
        X = np.column_stack([np.ones(n), t, sn, cs, t * sn, t * cs])
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        sse = float(((X @ coef - y) ** 2).sum())
        if best is None or sse < best[0]:
            best = (sse, float(per), coef)
    sse, per, coef = best
    r2 = 1 - sse / (float(((y - y.mean()) ** 2).sum()) + 1e-12)
    return {"period": per, "coef": coef, "n": n, "r2": r2}


def model_forecast(fit, steps):
    w = 2 * math.pi / fit["period"]
    t = np.arange(fit["n"], fit["n"] + steps, dtype=float)
    sn, cs = np.sin(w * t), np.cos(w * t)
    X = np.column_stack([np.ones(len(t)), t, sn, cs, t * sn, t * cs])
    return X @ fit["coef"]


def model_signal(prices):
    """Where the fitted trend goes over the next eighth of a cycle, relative to
    today's price: heading up -> buy, heading down -> sell. Returns (signal, fit info)."""
    fit = fit_cycle(prices)
    if fit is None or fit["r2"] < MODEL_MIN_R2:
        return None, fit
    horizon = int(max(2, fit["period"] / 8))
    expected = float(model_forecast(fit, horizon).mean())
    gap = (expected - prices[-1]) / prices[-1]
    return max(-1.0, min(1.0, gap * MODEL_SCALE)), dict(fit, horizon=horizon, expected=expected)


def compute_signal(prices):
    """
    Final signal = 50 % mean reversion (3 EMAs) + 50 % calibrated cycle model.
    Decisions are a FLOW: 100 x signal units traded every tick, so selling high
    and buying back lower adds up tick after tick. If the model cannot be trusted
    (short history or R^2 < 0.5), the EMA signal is used alone.
    """
    if len(prices) < MIN_HISTORY:
        return 0.0
    base = ema_signal(prices)
    model, _ = model_signal(prices)
    if model is None:
        return base
    return max(-1.0, min(1.0, (1 - MODEL_WEIGHT) * base + MODEL_WEIGHT * model))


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
        dec = {}
        for p in products:
            seen = [r[p] for r in history[:i]]
            s = compute_signal(seen) if seen else 0.0
            s = apply_budget_guard(apply_feasibility(s, st["units"][p]), st["money"], row[p])
            execute(st, p, s, row[p])
            dec[p] = round(s, 3)
        strat = st["money"] + sum(st["units"][p] * row[p] for p in products)
        hold = START["money"] + sum(START["units"] * row[p] for p in products)
        # what the rule did and what I would hold: lets the dashboard show the trades
        rows.append({"t": row["t"], "strategy": round(strat, 2), "hold": round(hold, 2), "dec": dec,
                     "money": round(st["money"], 1),
                     "value": {p: round(st["units"][p] * row[p], 1) for p in products}})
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
        ema_part = ema_signal(prices) if len(prices) >= MIN_HISTORY else 0.0
        model_part, fit = model_signal(prices) if len(prices) >= MIN_HISTORY else (None, None)
        signals[p] = {"price": px,
                      "emas": {str(s): round(ema(prices[-3 * s:], s), 4) for s in EMA_SPANS} if prices else {},
                      "deviation_pct": {str(s): round(d * 100, 2) for s, d in dev.items()},
                      "ema_signal": round(ema_part, 3),
                      "model_signal": None if model_part is None else round(model_part, 3),
                      "model": None if not fit else {
                          "period_ticks": fit["period"], "r2": round(fit["r2"], 3),
                          "horizon_ticks": fit.get("horizon"),
                          "expected_price": round(fit["expected"], 4) if "expected" in fit else None},
                      "raw": round(raw, 3), "final": final}
        if fit and len(prices) >= 40:
            # the fitted cycle over the last 150 ticks + its forecast, for the dashboard chart
            show = min(150, fit["n"])
            w = 2 * math.pi / fit["period"]
            tt = np.arange(fit["n"] - show, fit["n"] + int(max(2, fit["period"] / 8)), dtype=float)
            sn, cs = np.sin(w * tt), np.cos(w * tt)
            curve = np.column_stack([np.ones(len(tt)), tt, sn, cs, tt * sn, tt * cs]) @ fit["coef"]
            signals[p]["model_curve"] = {"t_last": t, "fit": [round(float(v), 4) for v in curve[:show]],
                                         "forecast": [round(float(v), 4) for v in curve[show - 1:]]}
        avg_dev = sum(dev.values()) / len(dev)
        word = "au-dessus" if avg_dev > 0 else "en dessous"
        act = "vente" if final < 0 else "achat" if final > 0 else "attente"
        why = f"{p}: prix {px:.3f}, {abs(avg_dev) * 100:.1f}% {word} de sa valeur normale"
        if model_part is not None:
            move = (fit["expected"] - px) / px * 100
            why += f", cycle de {fit['period']:.0f} ticks: {move:+.1f}% attendu"
        why += f" -> {act} {final:+.2f}"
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
                                              "model_weight": MODEL_WEIGHT, "model_scale": MODEL_SCALE,
                                              "model_min_r2": MODEL_MIN_R2,
                                              "products": products})
    if registered:
        log = load(os.path.join(DATA, "decision_log.json"), [])
        entry = {"timestamp": now, "t": t, "decision": {p: decision[p] for p in products},
                 "reason": " | ".join(reasons), "money": round(holdings["money"], 2),
                 "units": {p: round(holdings["products"].get(p, 0), 1) for p in products}}
        if log and log[-1].get("t") == t:
            log[-1] = entry   # same tick, newer decision: keep the one the market will read
        else:
            log.append(entry)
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
