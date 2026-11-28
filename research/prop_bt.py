"""Προσομοίωση δοκιμασίας prop firm (λογαριασμός 50K σε Nasdaq micro futures, MNQ = 2$/μονάδα) με τη στρατηγική ORB.

Κανόνες (τυπικοί 50K, π.χ. Topstep/Apex): στόχος +3.000$· μέγιστη ζημιά 2.000$ που «ακολουθεί» το ψηλότερο
υπόλοιπο στο τέλος κάθε μέρας (σταματά να ανεβαίνει στο αρχικό κεφάλαιο)· όριο ημέρας −1.000$· έως 50 micros.
ORB: πρώτο κερί 5′ (9:30–9:35 Ν. Υόρκης)· πράσινο → long, κόκκινο → short στο άνοιγμα του επόμενου·
stop στο αντίθετο άκρο του πρώτου κεριού· στόχος 10R· αλλιώς έξοδος 15:55.
Κόστος: 2,5$ ανά micro ανά trade (προμήθειες + 1 tick slippage)· έλεγχος και με διπλάσιο.
Ξεκινάμε μια δοκιμασία κάθε εργάσιμη μέρα και μετράμε πόσες περνούν / κόβονται.
Σύγκριση: ίδιοι κανόνες αλλά τυχαία κατεύθυνση (καμία «γνώση») — αυτό δείχνει πόσο βοηθά πραγματικά το ORB.
Χρήση: python3 research/prop_bt.py <φάκελος με nq_m5_*.csv.gz>
"""
import glob
import json
import random
import sys

import numpy as np
import pandas as pd

PT = 2.0                      # $ ανά μονάδα δείκτη για 1 MNQ
START, TARGET, MLL, DLL, MAX_C = 50000.0, 3000.0, 2000.0, 1000.0, 50
FEE_ATTEMPT = 100.0           # περίπου, ανά προσπάθεια (μηνιαία συνδρομή / τέλος αξιολόγησης)


def load(d):
    parts = []
    for f in sorted(glob.glob(f"{d}/nq_m5_*.csv*")):
        x = pd.read_csv(f)
        x.columns = [c.lower() for c in x.columns]
        parts.append(x)
    df = pd.concat(parts).drop_duplicates("timestamp").sort_values("timestamp")
    df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True).dt.tz_convert("America/New_York")
    return df[["open", "high", "low", "close"]]


def orb_days(df):
    """Για κάθε μέρα: (ημερομηνία, κατεύθυνση ORB, είσοδος, stop, path των κεριών μετά την είσοδο)."""
    out = []
    sess = df.between_time("09:30", "15:55")
    for day, g in sess.groupby(sess.index.date):
        if len(g) < 60 or g.index[0].strftime("%H:%M") != "09:30":
            continue
        o1, h1, l1, c1 = g.iloc[0][["open", "high", "low", "close"]]
        if abs(c1 - o1) / o1 < 0.0001 or h1 <= l1:
            continue
        rest = g.iloc[1:]
        out.append((day, 1 if c1 > o1 else -1, float(rest["open"].iloc[0]), float(h1), float(l1),
                    rest["high"].values, rest["low"].values, rest["close"].values))
    return out


def day_pnl_pts(side, entry, h1, l1, hi, lo, cl, target_r=10.0):
    """Αποτέλεσμα σε μονάδες για 1 συμβόλαιο, και απόσταση stop. Stop πρώτα αν πιάνονται και τα δύο."""
    stop = l1 if side > 0 else h1
    risk = (entry - stop) * side
    if risk <= 0:
        return None, None
    tgt = entry + side * target_r * risk
    for a, b in zip(hi, lo):
        if (b <= stop) if side > 0 else (a >= stop):
            return -risk, risk
        if (a >= tgt) if side > 0 else (b <= tgt):
            return target_r * risk, risk
    return (cl[-1] - entry) * side, risk


def build(days, random_dir=None):
    rng = random.Random(random_dir) if random_dir is not None else None
    res = []
    for day, side, entry, h1, l1, hi, lo, cl in days:
        if rng:
            side = rng.choice((1, -1))
        pts, risk = day_pnl_pts(side, entry, h1, l1, hi, lo, cl)
        if pts is not None:
            res.append((day, pts, risk))
    return res


def challenge(trades, start_i, risk_usd, cost_c):
    bal, hwm, i = START, START, start_i
    while i < len(trades):
        _, pts, risk = trades[i]
        n = min(MAX_C, int(risk_usd // (risk * PT)))
        if n > 0:
            pnl = max(-DLL, n * (pts * PT - cost_c))
            bal += pnl
        i += 1
        if bal - START >= TARGET:
            return True, i - start_i
        floor = min(START, hwm - MLL)
        if bal <= floor:
            return False, i - start_i
        hwm = max(hwm, bal)
    return None, i - start_i


def run(trades, risk_usd, cost_c):
    out = [challenge(trades, s, risk_usd, cost_c) for s in range(len(trades))]
    done = [o for o in out if o[0] is not None]
    if not done:
        return {}
    passed = [d for p, d in done if p]
    return {"attempts": len(done), "pass_pct": round(100 * len(passed) / len(done), 1),
            "median_days_to_pass": int(np.median(passed)) if passed else None,
            "median_days_to_fail": int(np.median([d for p, d in done if not p])) if len(passed) < len(done) else None,
            "fee_per_pass_usd": round(FEE_ATTEMPT * len(done) / max(1, len(passed)))}


def main(d):
    df = load(d)
    days = orb_days(df)
    print("μέρες", len(days), days[0][0], "→", days[-1][0])
    orb = build(days)
    pts = np.array([p for _, p, _ in orb])
    r = np.array([p / k for _, p, k in orb])
    res = {"period": f"{days[0][0]} → {days[-1][0]}", "days": len(orb),
           "orb_avg_R": round(float(r.mean()), 3), "orb_win_pct": round(100 * float((r > 0).mean()), 1),
           "by_year_R": {str(y): round(float(sum(p / k for dd, p, k in orb if dd.year == y)), 1)
                         for y in sorted({dd.year for dd, _, _ in orb})}}
    print(json.dumps(res, ensure_ascii=False))
    res["challenges"] = {}
    for risk_usd in (100, 200, 300, 500):
        for cm in (1, 2):
            k = f"risk{risk_usd}_cost{cm}x"
            a = run(orb, risk_usd, 2.5 * cm)
            rnd = [run(build(days, random_dir=s), risk_usd, 2.5 * cm).get("pass_pct") for s in range(20)]
            rnd = [x for x in rnd if x is not None]
            a["random_dir_pass_pct"] = round(float(np.mean(rnd)), 1) if rnd else None
            res["challenges"][k] = a
            print(k, a)
    json.dump(res, open("docs/prop_bt.json", "w"), ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main(sys.argv[1])
