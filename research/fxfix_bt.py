"""Backtest: EUR/USD «Frankfurt fix» (TikTok @tradebydata.en).
Κανόνες: Τρίτη–Παρασκευή, SHORT στις 09:00 London, SL 40 pips, χωρίς TP, κλείσιμο 13:00 London.
Δεδομένα: κεριά 5′ (timestamp ms UTC, open, high, low, close) από το branch data-fx.
Χρήση: python3 research/fxfix_bt.py <φάκελος με eurusd_m5_*.csv(.gz)>
"""
import glob
import json
import sys
from collections import defaultdict

import pandas as pd

PIP = 0.0001


def load(d):
    fs = sorted(glob.glob(f"{d}/eurusd_m5_*.csv*"))
    df = pd.concat(pd.read_csv(f) for f in fs)
    df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.tz_convert("Europe/London")
    return df.sort_index()


def run(df, side=-1, days=(1, 2, 3, 4), t_in="09:00", t_out="13:00", sl=40, cost=1.0):
    trades = []
    for day, g in df.groupby(df.index.date):
        if g.index[0].weekday() not in days:
            continue
        w = g.between_time(t_in, t_out, inclusive="left")
        if len(w) < 30 or w.index[0].strftime("%H:%M") != t_in:
            continue
        e = w["open"].iloc[0]
        stop = e - side * sl * PIP
        out = None
        for _, r in w.iterrows():
            if (side == -1 and r["high"] >= stop) or (side == 1 and r["low"] <= stop):
                out = -sl
                break
        if out is None:
            out = side * (w["close"].iloc[-1] - e) / PIP
        trades.append((day.year, out - cost))
    return trades


def stats(tr):
    p = [x for _, x in tr]
    win = sum(x for x in p if x > 0)
    loss = -sum(x for x in p if x < 0)
    yrs = defaultdict(float)
    for y, x in tr:
        yrs[y] += x
    return {"n": len(p), "pips": round(sum(p), 1), "pf": round(win / loss, 3) if loss else None,
            "win": round(sum(x > 0 for x in p) / len(p), 3) if p else 0,
            "years_pos": f"{sum(v > 0 for v in yrs.values())}/{len(yrs)}",
            "by_year": {y: round(v, 1) for y, v in sorted(yrs.items())}}


def main(d):
    df = load(d)
    res = {}
    base = run(df)
    res["rules_cost1"] = stats(base)
    res["IS_2015_2020"] = stats([t for t in base if t[0] <= 2020])
    res["OOS_2021_2026"] = stats([t for t in base if t[0] >= 2021])
    res["cost2"] = stats(run(df, cost=2.0))
    res["monday_only"] = stats(run(df, days=(0,)))
    res["long_mirror"] = stats(run(df, side=1))
    res["shift_08_12"] = stats(run(df, t_in="08:00", t_out="12:00"))
    res["shift_10_14"] = stats(run(df, t_in="10:00", t_out="14:00"))
    print(json.dumps(res, indent=1, ensure_ascii=False))
    json.dump(res, open("docs/fxfix_bt.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
