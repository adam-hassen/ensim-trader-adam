"""Stress test: does my signal still work on markets I have NOT seen?

The backtest replays ONE history -- the one I also used to design the signal, so
it is optimistic. Here I generate many markets with the organizer's own price
formula (market_tick.py, public), with random hidden parameters, because the real
ones are secret:

    trend  T(t) = (base + drift*t) * (1 + amp * sin(2*pi*t/period + phase))
    price  P(t) = (0.5*T(t) + 0.5*P(t-1)*(1 + sensitivity*avg_demand)) * (1 + noise)

base 1-15, cycle amplitude 0-25 %, period 12-220 ticks, drift -60 %..+80 % over
the game, noise 0.5-3 % per tick, demand sensitivity 0-8 %.

The crowd matters: every trader's decision moves the price through avg_demand,
and many classmates probably run the same moving-average rule. So each market
gets 20 classmates drawn at random: 0 to 85 % "clones" (moving-average mean
reversion with random windows and strength), up to 20 % trend followers, the rest
random or idle; plus the organizer's 3 random baselines. Each market: 400 ticks
of history, then 400 ticks of trading starting like a new trader (1000 cash +
1000 units of each). A Monte Carlo simulation, like in my actuarial courses.

    python3 scripts/robustness.py          # 150 markets, ~4 min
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
from algorithm import apply_budget_guard, apply_feasibility, compute_signal, ema, ema_signal  # noqa: E402

PRODUCTS = "ABC"
MINE = "EMA + cycle model (v3, mine)"


def clip(x):
    return max(-1.0, min(1.0, x))


def single_ema30(prices):
    """The first version I tried: one EMA30, scale 15."""
    if len(prices) < 10:
        return 0.0
    return clip(-(prices[-1] - ema(prices[-90:], 30)) / prices[-1] * 15)


def momentum5(prices):
    """Trend-following, the opposite bet, for comparison."""
    if len(prices) < 6:
        return 0.0
    return clip((prices[-1] / prices[-6] - 1) * 20)


def three_emas(prices):
    return ema_signal(prices) if len(prices) >= 10 else 0.0


STRATEGIES = {
    "Do nothing": lambda prices: 0.0,
    "Momentum 5 ticks": momentum5,
    "Single EMA30 (v1)": single_ema30,
    "3 EMAs 15/30/60 (v2)": three_emas,
    MINE: compute_signal,
}


def clone_signal(prices, spans, scale):
    if len(prices) < 10:
        return 0.0
    return sum(clip(-(prices[-1] - ema(prices[-3 * s:], s)) / prices[-1] * scale) for s in spans) / len(spans)


def simulate(seed, ticks=800, start=400):
    rng = random.Random(seed)
    cfg = {}
    for p in PRODUCTS:
        base = rng.uniform(1, 15)
        cfg[p] = dict(base=base, amp=rng.uniform(0, 0.25), period=rng.uniform(12, 220),
                      phase=rng.uniform(0, 2 * math.pi), drift=base * rng.uniform(-0.6, 0.8) / ticks)
    noise, sens = rng.uniform(0.005, 0.03), rng.uniform(0, 0.08)
    f_clone, f_mom = rng.uniform(0, 0.85), rng.uniform(0, 0.2)
    crowd = []
    for _ in range(20):
        u = rng.random()
        if u < f_clone:
            spans = sorted(rng.sample([10, 15, 20, 30, 45, 60, 90], rng.choice([1, 2, 3])))
            crowd.append(("clone", spans, rng.uniform(5, 20)))
        elif u < f_clone + f_mom:
            crowd.append(("momentum",))
        else:
            crowd.append(("random", rng.choice([0.0, 0.0, 1.0])))
    baselines = [lambda r: r.uniform(-1, 1), lambda r: r.uniform(0, 1), lambda r: r.uniform(-1, 0)]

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
            votes = []
            for c in crowd:
                if not live:
                    votes.append(0.0)
                elif c[0] == "clone":
                    votes.append(clone_signal(hist[p], c[1], c[2]))
                elif c[0] == "momentum":
                    votes.append(momentum5(hist[p]))
                else:
                    votes.append(rng.uniform(-1, 1) * c[1])
            votes += [b(rng) for b in baselines] + [dec[MINE][p]]
            avg = sum(votes) / len(votes)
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
    return out, f_clone


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 150
    res = {k: [] for k in STRATEGIES}
    crowded = {k: [] for k in STRATEGIES}
    for seed in range(n):
        o, f_clone = simulate(seed)
        for k in o:
            res[k].append((o[k][0], o[k][1], o[k][0] - o["Do nothing"][0]))
            if f_clone > 0.5:
                crowded[k].append(o[k][0])
    rows = []
    print(f"{n} simulated markets with a crowd of classmates -- return over 400 ticks, max drawdown")
    for k, v in res.items():
        r = sorted(x[0] for x in v)
        d = sorted(x[1] for x in v)
        row = {"strategy": k, "median_return_pct": round(st.median(r) * 100, 1),
               "worst10_return_pct": round(r[n // 10] * 100, 1),
               "beats_do_nothing_pct": round(sum(x[2] > 0 for x in v) / n * 100) if k != "Do nothing" else None,
               "median_drawdown_pct": round(st.median(d) * 100, 1),
               "worst10_drawdown_pct": round(d[int(n * 0.9)] * 100, 1),
               "median_return_crowded_pct": round(st.median(crowded[k]) * 100, 1) if crowded[k] else None}
        rows.append(row)
        print(f"  {k:30s} median {row['median_return_pct']:6.1f}%  worst 10% {row['worst10_return_pct']:6.1f}%  "
              f"beats do-nothing {row['beats_do_nothing_pct'] if row['beats_do_nothing_pct'] is not None else '-':>4}%  "
              f"drawdown median {row['median_drawdown_pct']:5.1f}%  worst 10% {row['worst10_drawdown_pct']:5.1f}%  "
              f"crowded markets {row['median_return_crowded_pct']}%")
    os.makedirs("docs/data", exist_ok=True)
    with open("docs/data/robustness.json", "w") as f:
        json.dump({"n_markets": n, "ticks_history": 400, "ticks_trading": 400,
                   "n_crowded": len(crowded[MINE]), "crowd": "20 classmates: 0-85 % moving-average clones, "
                   "up to 20 % trend followers, rest random or idle, plus 3 random baselines",
                   "rows": rows}, f, indent=2)
    print("Wrote docs/data/robustness.json")


if __name__ == "__main__":
    main()
