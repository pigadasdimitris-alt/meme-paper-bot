"""Backtest της CRT (Candle Range Theory, @NitroTrades) όπως περιγράφεται στο βίντεο:
κερί 1 = εύρος· κερί 2 σπάει το high (ή low) του 1 αλλά κλείνει ΜΕΣΑ στο εύρος του 1·
είσοδος όταν το κερί 3 σπάσει το low (για short) / high (για long) του κεριού 2·
TP = το αντίθετο άκρο του κεριού 1· SL με αναλογία 1:1,5 (απόσταση SL = απόσταση TP / 1,5).
Αν στο ίδιο κερί πιάνονται TP και SL → μετράει το SL (συντηρητικά). Κόστη ανά πλευρά.
"""
import json, sys
import numpy as np, pandas as pd

def crt(o, h, l, c, cost, rr=1.5, allow=None):
    out = []
    n = len(c)
    i = 1
    while i < n - 1:
        h1, l1, h2, l2, c2 = h[i - 1], l[i - 1], h[i], l[i], c[i]
        if allow is not None and not allow[i + 1]:
            i += 1; continue
        side = 0
        if h2 > h1 and l1 < c2 < h1:   side = -1     # σάρωσε το high, έκλεισε μέσα → short
        elif l2 < l1 and l1 < c2 < h1: side = 1      # σάρωσε το low → long
        if side:
            j = i + 1
            trig = l2 if side < 0 else h2
            tp = l1 if side < 0 else h1
            hit = (l[j] <= trig) if side < 0 else (h[j] >= trig)
            if hit:
                e = min(trig, o[j]) if side < 0 else max(trig, o[j])
                dist = (e - tp) * (1 if side < 0 else -1)
                if dist > 0:
                    sl = e + side * -1 * dist / rr if False else (e + dist / rr if side < 0 else e - dist / rr)
                    res = None
                    for k in range(j, min(n, j + 48)):
                        hi, lo = h[k], l[k]
                        s_hit = hi >= sl if side < 0 else lo <= sl
                        t_hit = lo <= tp if side < 0 else hi >= tp
                        if k == j:   # στο κερί εισόδου δεν ξέρουμε τη σειρά → συντηρητικά
                            t_hit = t_hit and not s_hit
                        if s_hit:
                            res = (sl - e) / e * -side if False else side * (sl - e) / e; break
                        if t_hit:
                            res = side * (tp - e) / e; break
                    if res is None:
                        res = side * (c[min(n - 1, j + 47)] - e) / e
                    out.append(res - 2 * cost)
                    i = j + 1
                    continue
        i += 1
    return np.array(out)

def report(name, r):
    if len(r) == 0:
        print(name, "κανένα trade"); return {"trades": 0}
    eq = np.cumprod(1 + 0.01 * r / np.maximum(1e-9, np.abs(r).mean()))  # ~1% ρίσκο ανά trade
    d = {"trades": int(len(r)), "win_pct": round(100 * (r > 0).mean(), 1), "avg_net_bp": round(1e4 * r.mean(), 2),
         "sum_net_pct": round(100 * r.sum(), 1)}
    print(name, d); return d

def yahoo(path):
    d = json.load(open(path))["chart"]["result"][0]; q = d["indicators"]["quote"][0]
    df = pd.DataFrame({"o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"]},
                      index=pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert("America/New_York")).dropna()
    return df[(df.index.time >= pd.Timestamp("09:30").time()) & (df.index.time < pd.Timestamp("16:00").time())]

if __name__ == "__main__":
    res = {}
    for tf in ("60m", "15m"):
        df = yahoo(f"{sys.argv[1]}/qqq_{tf}.json")
        for cost in (0.0, 0.0002):
            res[f"qqq_{tf}_cost{cost}"] = report(f"QQQ {tf} cost {cost*1e4:.0f}bp", crt(*[df[x].values for x in "ohlc"], cost))
        first = np.zeros(len(df), bool)   # μόνο το πρώτο setup της μέρας μετά το άνοιγμα της Ν. Υόρκης
        days = df.index.date
        for i in range(1, len(df)):
            first[i] = days[i] != days[i - 1] or (i >= 2 and days[i - 2] != days[i])
        res[f"qqq_{tf}_ny_open"] = report(f"QQQ {tf} μόνο άνοιγμα NY", crt(*[df[x].values for x in "ohlc"], 0.0002, allow=first))
    sys.path.insert(0, ".")
    from research.edge_bt import SYMS, FEE, slip, load
    tot = []
    for s in SYMS:
        k, _ = load(sys.argv[2], s)
        r = crt(k["open"].values, k["high"].values, k["low"].values, k["close"].values, FEE + slip(s))
        tot.append(r); res[f"crypto_1h_{s}"] = report(f"{s} 1h", r)
    res["crypto_1h_all"] = report("ΟΛΑ τα crypto 1h", np.concatenate(tot))
    r0 = np.concatenate([crt(*[load(sys.argv[2], s)[0][x].values for x in ("open", "high", "low", "close")], 0.0) for s in SYMS])
    res["crypto_1h_all_nocost"] = report("ΟΛΑ crypto χωρίς κόστη", r0)
    json.dump(res, open("docs/crt_bt.json", "w"), ensure_ascii=False, indent=1)
