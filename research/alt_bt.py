"""Γρήγορα backtests εναλλακτικών με τεκμηρίωση από τη βιβλιογραφία (13 perps Binance, 1h, 2021–2026, με LUNA/FTT).
A) btc_us_hours: long BTC μόνο τις ώρες του αμερικανικού χρηματιστηρίου (15–21 UTC), κάθε εργάσιμη.
B) tsmom: time-series momentum — κάθε μέρα long (ή flat/short) σε κάθε coin ανάλογα με την τάση, με στόχο σταθερή μεταβλητότητα.
C) xs_weekly: κάθε Δευτέρα long τα 3 πιο δυνατά / short τα 3 πιο αδύναμα της προηγούμενης εβδομάδας (και αντίστροφα = reversal).
Κόστος: fee 0.045% + slippage (0.03% BTC/ETH, 0.10% υπόλοιπα) ανά πλευρά· funding μέσω των ωριαίων τιμών δεν μπαίνει (μικρό).
"""
import json, sys
import numpy as np, pandas as pd
from research.edge_bt import SYMS, FEE, slip, load

def daily_close(k):
    s = pd.Series(k["close"].values, index=pd.to_datetime(k["ts"], unit="s", utc=True))
    return s.resample("1D").last()

def summarize(r, label):
    r = r.dropna()
    eq = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    dd = (eq / eq.cummax() - 1).min()
    by = (1 + r).groupby(r.index.year).prod() - 1
    sh = r.mean() / r.std() * np.sqrt(365) if r.std() > 0 else 0
    out = {"cagr_pct": round(100 * (eq.iloc[-1] ** (1 / yrs) - 1), 1), "max_dd_pct": round(100 * dd, 1), "sharpe": round(sh, 2),
           "years": {str(y): round(100 * v, 1) for y, v in by.items()}}
    print(label, out)
    return out

def main(d):
    data = {s: load(d, s) for s in SYMS}
    res = {}
    # A
    k = data["BTC"][0]
    t = pd.to_datetime(k["ts"], unit="s", utc=True)
    h = pd.Series(k["close"].values / k["open"].values - 1, index=t)
    m = h[(h.index.hour >= 15) & (h.index.hour < 21) & (h.index.dayofweek < 5)]
    day = (1 + m).groupby(m.index.date).prod() - 1
    day.index = pd.to_datetime(day.index)
    for c in (1, 2):
        res[f"btc_us_hours_cost{c}x"] = summarize(day - 2 * c * (FEE + slip("BTC")), f"A btc 15-21UTC cost{c}x")
    res["btc_us_hours_gross"] = summarize(day, "A gross")
    res["btc_buy_hold"] = summarize(daily_close(k).pct_change(), "BTC hold")
    # daily closes
    px = pd.DataFrame({s: daily_close(data[s][0]) for s in SYMS})
    rets = px.pct_change()
    vol = rets.rolling(30, min_periods=20).std()
    # B tsmom long-only and long-short, signal: 20d vs 100d EMA, vol-target 1/N
    for ls in (False, True):
        for c in (1, 2):
            sig = np.sign(px.ewm(span=20).mean() - px.ewm(span=100).mean())
            if not ls:
                sig = sig.clip(lower=0)
            w = (sig * (0.40 / np.sqrt(365)) / vol).clip(-1, 1) / len(SYMS)
            w = w.shift(1).fillna(0)
            cost = pd.Series({s: c * (FEE + slip(s)) for s in SYMS})
            turn = w.diff().abs().fillna(0)
            r = (w * rets).sum(axis=1) - (turn * cost).sum(axis=1)
            res[f"tsmom_{'ls' if ls else 'long'}_cost{c}x"] = summarize(r["2021-06":], f"B tsmom {'L/S' if ls else 'long'} cost{c}x")
    # C weekly cross-section
    wk = px.resample("W-MON").last()
    wr = wk.pct_change()
    for name, sgn in (("mom", 1), ("rev", -1)):
        rows = []
        for i in range(2, len(wk)):
            past = wr.iloc[i - 1].dropna()
            if len(past) < 8:
                continue
            rk = past.sort_values()
            longs, shorts = (rk.index[-3:], rk.index[:3]) if sgn > 0 else (rk.index[:3], rk.index[-3:])
            nxt = wr.iloc[i]
            cost = sum(2 * (FEE + slip(s)) for s in list(longs) + list(shorts)) / 6
            rows.append((wk.index[i], 0.5 * nxt[longs].mean() - 0.5 * nxt[shorts].mean() - cost))
        r = pd.Series(dict(rows))
        r = r.reindex(r.index)
        eq = (1 + r).cumprod(); yrs = (r.index[-1] - r.index[0]).days / 365.25
        res[f"xs_{name}"] = {"cagr_pct": round(100 * (eq.iloc[-1] ** (1 / yrs) - 1), 1), "max_dd_pct": round(100 * (eq / eq.cummax() - 1).min(), 1),
                             "years": {str(y): round(100 * v, 1) for y, v in ((1 + r).groupby(r.index.year).prod() - 1).items()}}
        print("C", name, res[f"xs_{name}"])
    json.dump(res, open("docs/alt_bt.json", "w"), ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main(sys.argv[1])
