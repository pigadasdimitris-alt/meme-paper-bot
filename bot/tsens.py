"""Τάση long/short με «ψηφοφορία» 5 περιόδων — time-series momentum ensemble (paper, 100$).

Ερευνητής 31/12/2026 (πηγές: Quantocracy → Algorithmic Advantage «What a Backtest is Really For» για μείξη
περιόδων τάσης· Alpha Architect για διαχείριση μεταβλητότητας). Backtest 2021–2026 σε 13 coins Binance + 20 coins
Hyperliquid: εκτός δείγματος 2025–26 PF 1,27 (εβδομαδιαίες αποδόσεις), 1.077 trades, max DD −21%, CAGR +11%·
εντός 2021–24 PF 1,42, DD −27%. Σταθερό σε γειτονικές ρυθμίσεις (OOS PF 1,18–1,45). Δουλεύει και σε πτωτική αγορά
(OOS PF 1,29 όταν BTC<SMA100) και σε ανοδική (1,14).
Κάθε 3η μέρα (00:05 UTC), για καθένα από τα 31 coins:
- σήμα = μέσος όρος του προσήμου της απόδοσης 10, 15, 20, 25 και 30 ημερών (από −1 έως +1)
- βάρος = σήμα × 50% / μεταβλητότητα 30 ημερών (ετήσια) / πλήθος coins· συνολικό άνοιγμα έως 1× (χωρίς μόχλευση)
- θετικό → long, αρνητικό → short· αγοράζει/πουλάει μόνο τη διαφορά (fee 0,045% + slippage)· ωριαίο funding.
"""
import math

from . import compress, engine, majors

MAJ = list(compress.COINS)
NEW = ["ZEC", "HYPE", "NEAR", "PUMP", "STRK", "TAO", "LIT", "ENA", "VVV", "XMR", "WLD", "kPEPE", "UNI",
       "ONDO", "SUI", "AAVE", "FARTCOIN", "POPCAT", "BANANA", "AERO"]
COINS = MAJ + NEW
EPOCH = "2026-12-31-tsens"
LOOKS, VOL_N, TARGET, CAP, EVERY = (10, 15, 20, 25, 30), 30, 0.50, 1.0, 3
MIN_TRADE = 0.50
DAY = 86400


def slip(c):
    return 0.0005 if c in ("BTC", "ETH") else (0.0015 if c in NEW else 0.0010)


def hl_ctx():
    """{coin: (mid, ωριαίο funding)} για τα 31 coins."""
    d = compress._post({"type": "metaAndAssetCtxs"})
    if not d:
        return None
    names = [u["name"] for u in d[0]["universe"]]
    out = {}
    for n, c in zip(names, d[1]):
        if n in COINS:
            px = c.get("midPx") or c.get("markPx")
            if px:
                out[n] = (float(px), float(c.get("funding") or 0))
    return out


def hl_daily(coin, now_s):
    d = compress._post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1d",
                                                          "startTime": int((now_s - 70 * DAY) * 1000),
                                                          "endTime": int(now_s * 1000)}})
    if not d:
        return None
    return sorted((int(x["t"]) // 1000, float(x["c"])) for x in d if int(x["T"]) // 1000 < now_s)


def raw(closes):
    """(σήμα, ετήσια μεταβλητότητα) ή None αν δεν φτάνουν τα δεδομένα."""
    if len(closes) < max(LOOKS) + VOL_N + 1:
        return None
    s = sum((1 if closes[-1] > closes[-1 - L] else (-1 if closes[-1] < closes[-1 - L] else 0)) for L in LOOKS) / len(LOOKS)
    r = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - VOL_N, len(closes))]
    m = sum(r) / len(r)
    sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1)) * math.sqrt(365)
    if sd <= 0:
        return None
    return s, sd


def weights(series):
    """series: {coin: closes} → {coin: βάρος με πρόσημο (κλάσμα του κεφαλαίου)}."""
    sig = {c: raw(cl) for c, cl in series.items()}
    sig = {c: v for c, v in sig.items() if v}
    n = len(sig)
    if not n:
        return {}
    w = {c: s * TARGET / sd / n for c, (s, sd) in sig.items()}
    g = sum(abs(x) for x in w.values())
    if g > CAP:
        w = {c: x * CAP / g for c, x in w.items()}
    return w


def _pos(st, coin):
    return next((p for p in st["positions"] if p["coin"] == coin), None)


def _val(p, px):
    return round(p["basis"] + p["units"] * (px - p["avg"]), 6)


def _reduce(st, p, frac, px, now, reason):
    """Κλείνει κλάσμα frac της θέσης στην τιμή px."""
    du = p["units"] * frac
    cost = abs(du) * px * (compress.FEE + slip(p["coin"]))
    pnl = du * (px - p["avg"])
    basis = p["basis"] * frac
    st["balance"] += basis + pnl - cost
    st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
    p["units"] -= du
    p["basis"] -= basis
    side = "long" if du > 0 else "short"
    st["closed"].append({"id": p["id"], "name": f"{p['coin']} {side}", "side": side, "entry_time": p["entry_time"],
                         "exit_time": engine.iso(now), "pnl": round(pnl - cost, 4),
                         "pnl_pct": round(100 * (pnl - cost) / max(1e-9, basis), 2), "reason": reason})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ {side} {p['coin']} {abs(du) * px:.2f}$ ({pnl - cost:+.2f}$) — {reason}")
    if abs(p["units"]) * px < 0.01:
        st["balance"] += p["basis"] + p["units"] * (px - p["avg"])
        st["positions"].remove(p)


def _add(st, coin, du, px, now):
    cost = abs(du) * px * (compress.FEE + slip(coin))
    p = _pos(st, coin)
    if p is None:
        p = {"id": st["next_id"], "coin": coin, "name": coin, "units": 0.0, "avg": px, "basis": 0.0, "value": 0.0,
             "entry_time": engine.iso(now), "last_pct": 0.0}
        st["next_id"] += 1
        st["positions"].append(p)
    tot = p["units"] + du
    p["avg"] = (p["units"] * p["avg"] + du * px) / tot
    p["units"] = tot
    p["basis"] += abs(du) * px
    p["side"] = 1 if tot > 0 else -1
    p["name"] = f"{coin} {'long' if tot > 0 else 'short'}"
    st["balance"] -= abs(du) * px + cost
    st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
    engine.log(st, now, f"{'LONG' if du > 0 else 'SHORT'} {coin} {abs(du) * px:.2f}$ @ {px:g}")


def cycle(st, now=None, daily_fn=hl_daily, ctx_fn=hl_ctx):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    ctx = ctx_fn()
    if not ctx or len(ctx) < len(COINS) // 2:
        raise RuntimeError("δεν ήρθαν τιμές από το Hyperliquid")
    # αποτίμηση + ωριαίο funding (το long πληρώνει θετικό funding, το short εισπράττει)
    last_f = st.setdefault("last_funding", now_s)
    hours = (now_s - last_f) // 3600
    for p in st["positions"]:
        px, fr = ctx.get(p["coin"], (None, 0))
        if px:
            p["value"] = _val(p, px)
            p["last_price"] = px
            p["last_pct"] = round(100 * (p["value"] / p["basis"] - 1), 2) if p["basis"] else 0.0
        if hours > 0:
            f = p["units"] * (p.get("last_price") or p["avg"]) * fr * hours
            st["balance"] -= f
            st["stats"]["funding"] = round(st["stats"].get("funding", 0) - f, 6)
    if hours > 0:
        st["last_funding"] = last_f + hours * 3600
    # αναπροσαρμογή κάθε 3η μέρα
    day = now_s // DAY
    if (day % EVERY == 0 or st.get("last_rebalance_day") is None) and st.get("last_rebalance_day") != day and now_s % DAY >= 300:
        series = {}
        for c in COINS:
            bars = daily_fn(c, now_s - now_s % DAY)
            if bars:
                series[c] = [x[1] for x in bars]
        if len(series) < len(COINS) // 2:
            raise RuntimeError("λίγα ημερήσια κεριά από το Hyperliquid")
        eq = majors.equity(st)
        plan = weights(series)
        for c in COINS:
            px = ctx.get(c, (None,))[0]
            if not px:
                continue
            w = plan.get(c, 0.0)
            p = _pos(st, c)
            cur = p["units"] * px if p else 0.0
            tgt = w * eq
            if p and (tgt == 0 or (tgt > 0) != (p["units"] > 0)):
                _reduce(st, p, 1.0, px, now, "αλλαγή κατεύθυνσης" if tgt else "χωρίς σήμα")
                cur = 0.0
            diff = tgt - cur
            if abs(diff) < MIN_TRADE:
                continue
            p = _pos(st, c)
            if p and abs(tgt) < abs(cur):
                _reduce(st, p, 1 - tgt / cur, px, now, "μείωση θέσης")
            else:
                _add(st, c, diff / px, px, now)
            p = _pos(st, c)
            if p:
                p["value"] = _val(p, px)
                p["last_price"] = px
        st["last_rebalance_day"] = day
        st["weights"] = {c: round(w, 4) for c, w in plan.items()}
        st["gross"] = round(sum(abs(w) for w in plan.values()), 3)
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
