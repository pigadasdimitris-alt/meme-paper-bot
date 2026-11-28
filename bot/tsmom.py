"""Τάση σε κάθε coin — time-series momentum, μόνο αγορές (paper, 100$).

Backtest 2021–2026 (13 coins, μαζί LUNA/FTT): +6,6%/χρόνο, χειρότερη πτώση −27%, αντέχει διπλά κόστη.
Κάθε μέρα (00:05 UTC) για καθένα από τα 11 coins του Hyperliquid:
- τάση = EMA 20 ημερών πάνω από EMA 100 → κρατάμε coin, αλλιώς τίποτα
- μέγεθος = στόχος μεταβλητότητας 40%/χρόνο ανά coin (ήσυχα coins πιο πολλά, νευρικά λιγότερα), έως 1/11 του κεφαλαίου
- αγοράζει/πουλάει μόνο τη διαφορά από χθες (fee 0.045% + slippage)· πληρώνει/εισπράττει το ωριαίο funding.
"""
import math

from . import compress, engine, majors

COINS = compress.COINS
EPOCH = "2026-11-28-tsmom"
FAST, SLOW, VOL_N, TARGET = 20, 100, 30, 0.40
MIN_TRADE = 0.50          # δεν κάνει αλλαγές κάτω από 0,5$
DAY = 86400


def hl_daily(coin, now_s):
    d = compress._post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1d",
                                                          "startTime": int((now_s - 200 * DAY) * 1000),
                                                          "endTime": int(now_s * 1000)}})
    if not d:
        return None
    return sorted((int(x["t"]) // 1000, float(x["c"])) for x in d if int(x["T"]) // 1000 < now_s)


def _ema(xs, n):
    k, e = 2 / (n + 1), xs[0]
    for x in xs[1:]:
        e = x * k + e * (1 - k)
    return e


def weight(closes):
    """Στόχος (κλάσμα του κεφαλαίου) για ένα coin από τα ημερήσια κλεισίματα."""
    if len(closes) < SLOW + 5:
        return 0.0
    if _ema(closes, FAST) <= _ema(closes, SLOW):
        return 0.0
    r = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - VOL_N, len(closes))]
    m = sum(r) / len(r)
    sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))
    if sd <= 0:
        return 0.0
    return min(1.0, (TARGET / math.sqrt(365)) / sd) / len(COINS)


def _pos(st, coin):
    return next((p for p in st["positions"] if p["coin"] == coin), None)


def cycle(st, now=None, daily_fn=hl_daily, ctx_fn=compress.hl_ctx):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    ctx = ctx_fn()
    if not ctx:
        raise RuntimeError("δεν ήρθαν τιμές από το Hyperliquid")
    # αποτίμηση + funding (ωριαίο)
    last_f = st.setdefault("last_funding", now_s)
    hours = (now_s - last_f) // 3600
    for p in st["positions"]:
        px, fr = ctx.get(p["coin"], (None, 0))
        if px:
            p["value"] = round(p["units"] * px, 6)
            p["last_pct"] = round(100 * (px / p["avg"] - 1), 2)
        if hours > 0:
            st["balance"] -= p["value"] * fr * hours
            st["stats"]["funding"] = round(st["stats"].get("funding", 0) - p["value"] * fr * hours, 6)
    if hours > 0:
        st["last_funding"] = last_f + hours * 3600
    # ημερήσια αναπροσαρμογή
    day = now_s // DAY
    if st.get("last_rebalance_day") != day and now_s % DAY >= 300:
        eq = majors.equity(st)
        plan = {}
        for c in COINS:
            bars = daily_fn(c, now_s - now_s % DAY)
            if not bars:
                continue
            plan[c] = weight([x[1] for x in bars])
        if len(plan) < len(COINS) // 2:
            raise RuntimeError("λίγα ημερήσια κεριά από το Hyperliquid")
        for c, w in plan.items():
            px = ctx.get(c, (None,))[0]
            if not px:
                continue
            p = _pos(st, c)
            cur = p["value"] if p else 0.0
            diff = w * eq - cur
            if abs(diff) < MIN_TRADE:
                continue
            cost = abs(diff) * (compress.FEE + compress.slip(c))
            st["balance"] -= diff + cost
            st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
            units = diff / px
            if p is None:
                p = {"id": st["next_id"], "coin": c, "name": c, "units": 0.0, "avg": px, "value": 0.0,
                     "entry_time": engine.iso(now), "cost_basis": 0.0}
                st["next_id"] += 1
                st["positions"].append(p)
            if diff > 0:
                p["cost_basis"] += diff
                p["units"] += units
                p["avg"] = p["cost_basis"] / p["units"]
            else:
                frac = min(1.0, -units / p["units"]) if p["units"] else 1.0
                realized = -diff - p["cost_basis"] * frac
                p["cost_basis"] *= (1 - frac)
                p["units"] += units
                st["closed"].append({"id": p["id"], "name": c, "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                                     "pnl": round(realized - cost, 4), "pnl_pct": round(100 * realized / max(1e-9, -diff), 2),
                                     "reason": "τέλος τάσης" if w == 0 else "μείωση θέσης"})
            p["value"] = round(p["units"] * px, 6)
            engine.log(st, now, f"{'ΑΓΟΡΑ' if diff > 0 else 'ΠΩΛΗΣΗ'} {c} {abs(diff):.2f}$ (στόχος {100 * w:.1f}% του κεφαλαίου)")
            if p["units"] * px < 0.01:
                st["positions"].remove(p)
        st["last_rebalance_day"] = day
        st["weights"] = {c: round(w, 4) for c, w in plan.items()}
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
