"""Stress test: does my signal still work on markets I have NOT seen?

The backtest replays ONE history -- the one I also used to choose the signal, so
it is optimistic. Here I generate many markets with the organizer's own price
formula (market_tick.py, public), but with random hidden parameters, because the
real ones are secret:

    trend  T(t) = (base + drift*t) * (1 + amp * sin(2*pi*t/period + phase))
    price  P(t) = (0.5*T(t) + 0.5*P(t-1)*(1 + sensitivity*avg_demand)) * (1 + noise)

base 1-15, cycle amplitude 0-25 %, period 12-220 ticks, drift -60 %..+80 % over
the game, noise 0.5-3 % per tick, demand sensitivity 0-5 %; my classmates are
modelled as random traders. Each market: 400 ticks of history I can observe,
then 400 ticks of trading starting like a new trader (1000 cash + 1000 units).
A Monte Carlo simulation, like in my actuarial courses.

    python3 scripts/robustness.py          # 150 markets, ~2 min
    python3 scripts/robustness.py 300      # more markets
Writes docs/data/robustness.json (shown on the dashboard).
"""
import json
import math
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.dirname(__file__))
from algorithm import apply_budget_guard, apply_feasibility, compute_signal, ema  # noqa: E402

PRODUCTS = "ABC"


def single_ema30(prices):
    """The first version I tried: one EMA30, scale 15."""
    if len(prices) < 10:
        return 0.0
    d = (prices[-1] - ema(prices[-90:], 30)) / prices[-1]
    return max(-1.0, min(1.0, -d * 15))


def momentum5(prices):
    """Trend-following, the opposite bet, for comparison."""
    if len(prices) < 6:
        return 0.0
    return max(-1.0, min(1.0, (prices[-1] / prices[-6] - 1) * 20))


STRATEGIES = {
    "Do nothing": lambda prices: 0.0,
    "Momentum 5 ticks": momentum5,
    "Single EMA30 (v1)": single_ema30,
    "3 EMAs 15/30/60 (mine)": compute_signal,
}


def simulate(seed, ticks=800, start=400):
    rng = random.Random(seed)
    cfg = {}
    for p in PRODUCTS:
        base = rng.uniform(1, 15)
        cfg[p] = dict(base=base, amp=rng.uniform(0, 0.25), period=rng.uniform(12, 220),
                      phase=rng.uniform(0, 2 * math.pi), drift=base * rng.uniform(-0.6, 0.8) / ticks)
    noise, sens = rng.uniform(0.005, 0.03), rng.uniform(0, 0.05)

    def trend(p, t):
        c = cfg[p]
        return (c["base"] + c["drift"] * t) * (1 + c["amp"] * math.sin(2 * math.pi * t / c["period"] + c["phase"]))

    price = {p: cfg[p]["base"] for p in PRODUCTS}
    hist = {p: [] for p in PRODUCTS}
    acc = {k: {"money": 1000.0, "units": {p: 1000.0 for p in PRODUCTS}, "values": []} for k in STRATEGIES}
    for t in range(1, ticks + 1):
        live = t > start
        dec = {k: {p: (f(hist[p]) if live else 0.0) for p in PRODUCTS} for k, f in STRATEGIES.items()}
        for p in PRODUCTS:
            others = [rng.uniform(-1, 1) for _ in range(19)]
            avg = (sum(others) + dec["3 EMAs 15/30/60 (mine)"][p]) / 20
            new = (0.5 * trend(p, t) + 0.5 * price[p] * (1 + sens * avg)) * (1 + rng.gauss(0, noise))
            price[p] = max(new, 0.01)
        if live:
            for k, a in acc.items():
                for p in PRODUCTS:
                    px = price[p]
                    s = apply_budget_guard(apply_feasibility(dec[k][p], a["units"][p]), a["money"], px)
                    if s > 0:
                        u = min(100 * s, a["money"] / px); a["money"] -= u * px; a["units"][p] += u
                    elif s < 0:
                        u = min(-100 * s, a["units"][p]); a["money"] += u * px; a["units"][p] -= u
                a["values"].append(a["money"] + sum(a["units"][p] * price[p] for p in PRODUCTS))
        for p in PRODUCTS:
            hist[p].append(price[p])
    out = {}
    for k, a in acc.items():
        v, peak, dd = a["values"], a["values"][0], 0.0
        for x in v:
            peak = max(peak, x)
            dd = max(dd, (peak - x) / peak)
        out[k] = (v[-1] / v[0] - 1, dd)
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    res = {k: [] for k in STRATEGIES}
    for seed in range(n):
        o = simulate(seed)
        for k in o:
            res[k].append((o[k][0], o[k][1], o[k][0] - o["Do nothing"][0]))
    rows = []
    print(f"{n} simulated markets -- return over 400 ticks, max drawdown")
    for k, v in res.items():
        r = sorted(x[0] for x in v)
        d = sorted(x[1] for x in v)
        row = {"strategy": k, "median_return_pct": round(st.median(r) * 100, 1),
               "worst10_return_pct": round(r[n // 10] * 100, 1),
               "beats_do_nothing_pct": round(sum(x[2] > 0 for x in v) / n * 100) if k != "Do nothing" else None,
               "median_drawdown_pct": round(st.median(d) * 100, 1),
               "worst10_drawdown_pct": round(d[int(n * 0.9)] * 100, 1)}
        rows.append(row)
        print(f"  {k:24s} median {row['median_return_pct']:6.1f}%  worst 10% {row['worst10_return_pct']:6.1f}%  "
              f"beats do-nothing {row['beats_do_nothing_pct'] if row['beats_do_nothing_pct'] is not None else '-':>4}%  "
              f"drawdown median {row['median_drawdown_pct']:5.1f}%  worst 10% {row['worst10_drawdown_pct']:5.1f}%")
    os.makedirs("docs/data", exist_ok=True)
    with open("docs/data/robustness.json", "w") as f:
        json.dump({"n_markets": n, "ticks_history": 400, "ticks_trading": 400, "rows": rows}, f, indent=2)
    print("Wrote docs/data/robustness.json")


if __name__ == "__main__":
    main()
