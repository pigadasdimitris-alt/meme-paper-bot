"""Backtest: scalping πολύ μικρών trades σε νέα coins του pump.fun (είσοδος κατά τη διάρκεια pump, έξοδος σε δευτερόλεπτα).
Δεδομένα: JSONL από research/pump_tape.py. Ρεαλισμός: καθυστέρηση εκτέλεσης LAT δευτ., slippage, προμήθεια pump.fun 1% ανά πλευρά,
σταθερό κόστος (priority fee) ανά συναλλαγή. Η τιμή = vSol/vTokens της bonding curve.
Χρήση: python3 research/pump_scalp_bt.py <φάκελος με tape_*.jsonl.gz>
"""
import bisect
import glob
import gzip
import itertools
import json
import sys
from collections import defaultdict

SIZE = 0.017          # SOL ≈ 2–3$
FEE, SLIP, LAT = 0.01, 0.01, 1.5
FIX = 0.0005          # SOL ανά συναλλαγή (priority fee)
SL, TP = 0.15, 0.25


def load(d):
    ev = defaultdict(list)
    for fn in sorted(glob.glob(f"{d}/tape_*.jsonl*")):
        op = gzip.open if fn.endswith(".gz") else open
        with op(fn, "rt") as f:
            for ln in f:
                try:
                    t, k, mint, sol, vs, vt, tr, nm = json.loads(ln)
                except Exception:
                    continue
                if vs and vt:
                    ev[mint].append((t, k, float(sol or 0), vs / vt))
    return {m: sorted(v) for m, v in ev.items() if any(x[1] == "c" for x in v)}


def sim(ev, W, K, X, PR, H, A, fix=FIX):
    out = []
    for mint, e in ev.items():
        T = [x[0] for x in e]
        t0 = e[0][0]
        for i, (t, k, sol, p) in enumerate(e):
            if k != "b" or t - t0 > A:
                continue
            lo = bisect.bisect_right(T, t - W)
            win = [x for x in e[lo:i + 1]]
            buys = [x for x in win if x[1] == "b"]
            if len(buys) < K or sum(x[2] for x in buys) < X or win[0][3] <= 0 or p / win[0][3] - 1 < PR:
                continue
            j = bisect.bisect_left(T, t + LAT)
            if j >= len(e) or T[j] - t > 8:
                break
            pe = e[j][3] * (1 + SLIP)
            sig = t + H
            for m in range(j + 1, len(e)):
                r = e[m][3] / e[j][3] - 1
                if r <= -SL or r >= TP or e[m][0] >= t + H:
                    sig = e[m][0]
                    break
            q = bisect.bisect_left(T, sig + LAT)
            px = (e[q][3] if q < len(e) else e[-1][3]) * (1 - SLIP)
            net = px * (1 - FEE) / (pe * (1 + FEE)) - 1 - 2 * fix / SIZE
            out.append((t, net))
            break
    return out


def summ(tr):
    if not tr:
        return {"n": 0}
    p = [x for _, x in tr]
    return {"n": len(p), "win": round(sum(x > 0 for x in p) / len(p), 3), "avg_pct": round(100 * sum(p) / len(p), 2),
            "total_sol": round(sum(p) * SIZE, 4)}


def main(d):
    ev = load(d)
    ts = sorted(x[0][0] for x in ev.values())
    print("coins", len(ev), "events", sum(len(v) for v in ev.values()))
    mid = ts[len(ts) // 2]
    rows = []
    for W, K, X, PR, H, A in itertools.product((5, 10), (3, 5), (0.5, 2.0), (0.1, 0.3), (5, 10, 30), (60, 300)):
        tr = sim(ev, W, K, X, PR, H, A)
        a, b = [x for x in tr if x[0] < mid], [x for x in tr if x[0] >= mid]
        rows.append({"cfg": dict(W=W, K=K, X=X, PR=PR, H=H, A=A), "all": summ(tr), "first_half": summ(a), "second_half": summ(b)})
    rows.sort(key=lambda r: -(r["all"].get("avg_pct", -99) if r["all"]["n"] >= 30 else -99))
    best = rows[0]
    fx = {f"fix_{f}": summ(sim(ev, **best["cfg"], fix=f)) for f in (0, 0.0005, 0.002)}
    res = {"coins": len(ev), "size_sol": SIZE, "costs": {"fee": FEE, "slip": SLIP, "lat_s": LAT, "fix_sol": FIX},
           "top5": rows[:5], "best_fixed_cost_sensitivity": fx,
           "share_positive_configs": round(sum(r["all"].get("avg_pct", -1) > 0 for r in rows if r["all"]["n"] >= 30) /
                                           max(1, sum(r["all"]["n"] >= 30 for r in rows)), 3)}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    json.dump(res, open("docs/pump_scalp_bt.json", "w"), indent=1, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
