"""RSI(2) σε crypto (paper, 100$): αγορά βουτιάς σε ανοδική τάση, 11 coins του Hyperliquid.

Κανόνες (ίδιοι με το backtest του ερευνητή, 4/12/2026 — Connors RSI(2) μεταφερμένο σε crypto):
- Μία φορά τη μέρα (μετά τις 00:05 UTC) με τα ΚΛΕΙΣΜΕΝΑ ημερήσια κεριά κάθε coin:
  RSI Wilder 2 ημερών, μέσος 200 και 5 ημερών.
- Είσοδος (long, 1/11 του κεφαλαίου ανά coin, χωρίς μόχλευση): RSI(2) < 10 ΚΑΙ κλείσιμο πάνω από τον
  μέσο 200 ημερών ΚΑΙ το BTC πάνω από τον δικό του μέσο 200 ημερών (φίλτρο αγοράς).
- Έξοδος: κλείσιμο πάνω από τον μέσο 5 ημερών, ή μετά από 10 μέρες.
- Κόστος: fee 0,045% + ολίσθηση (0,03% BTC/ETH, 0,10% άλλα) ανά πλευρά, και το ωριαίο funding.
Backtest Binance 1h→1d, 11 coins: 2021–2024 PF 1,21 (229 trades)· εκτός δείγματος 2025–2026 PF 1,66,
112 trades, 63% επιτυχία, max DD −7,5%, ~1 trade/εβδομάδα.
"""
from . import compress, engine, majors

COINS = compress.COINS
EPOCH = "2026-12-04-rsi2c"
RSI_N, RSI_IN, TREND, EXIT_SMA, MAX_DAYS = 2, 10.0, 200, 5, 10
DAY = 86400


def hl_daily(coin, now_s):
    """Κλεισμένα ημερήσια κεριά ~300 ημερών: λίστα (t_έναρξης_s, close)."""
    d = compress._post({"type": "candleSnapshot", "req": {"coin": coin, "interval": "1d",
                                                          "startTime": int((now_s - 300 * DAY) * 1000),
                                                          "endTime": int(now_s * 1000)}})
    if not d:
        return None
    return sorted((int(x["t"]) // 1000, float(x["c"])) for x in d if int(x["T"]) // 1000 < now_s)


def rsi(vals, n=RSI_N):
    """RSI Wilder (ίδιο με pandas ewm(alpha=1/n, adjust=False) του backtest)."""
    up = dn = None
    for a, b in zip(vals, vals[1:]):
        d = b - a
        u, w = max(d, 0.0), max(-d, 0.0)
        if up is None:
            up, dn = u, w
        else:
            up += (u - up) / n
            dn += (w - dn) / n
    if up is None:
        return None
    if dn == 0:
        return 100.0
    return 100 - 100 / (1 + up / dn)


def signal(closes):
    """(rsi, πάνω από μέσο 200, πάνω από μέσο 5) για τα κλεισίματα ενός coin, ή None αν λίγα δεδομένα."""
    if len(closes) < TREND + 5:
        return None
    c = closes[-1]
    return rsi(closes), c > sum(closes[-TREND:]) / TREND, c > sum(closes[-EXIT_SMA:]) / EXIT_SMA


def _cost(coin, notional):
    return abs(notional) * (compress.FEE + compress.slip(coin))


def _close(st, p, px, reason, now):
    value = p["units"] * px
    cost = _cost(p["coin"], value)
    st["balance"] += value - cost
    st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
    pnl = value - cost - p["cost_basis"]
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["coin"], "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "pnl": round(pnl, 4), "pnl_pct": round(100 * pnl / max(1e-9, p["cost_basis"]), 2),
                         "reason": reason})
    engine.log(st, now, f"ΠΩΛΗΣΗ {p['coin']} @ {px:.6g} — {reason} — {pnl:+.2f}$")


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
    day = now_s // DAY
    if st.get("last_day") != day and now_s % DAY >= 300:
        day_start = now_s - now_s % DAY
        sig = {}
        for c in COINS:
            bars = daily_fn(c, day_start)
            if bars:
                s = signal([x[1] for x in bars])
                if s is not None:
                    sig[c] = s
        if "BTC" not in sig or len(sig) < len(COINS) // 2:
            raise RuntimeError("λίγα ημερήσια κεριά από το Hyperliquid")
        btc_up = sig["BTC"][1]
        eq = majors.equity(st)
        # έξοδοι (όπως στο backtest: όποιο coin βγαίνει σήμερα δεν ξαναμπαίνει την ίδια μέρα)
        exited = set()
        for p in list(st["positions"]):
            px = ctx.get(p["coin"], (None,))[0]
            s = sig.get(p["coin"])
            if not px or s is None:
                continue
            p["days"] = (day_start - p["entry_day"]) // DAY
            if s[2]:
                _close(st, p, px, "πάνω από τον μέσο 5 ημερών", now)
                exited.add(p["coin"])
            elif p["days"] >= MAX_DAYS:
                _close(st, p, px, "10 μέρες", now)
                exited.add(p["coin"])
        # είσοδοι
        held = {p["coin"] for p in st["positions"]} | exited
        for c, (r, up200, _) in sig.items():
            if c in held or r is None or not (r < RSI_IN and up200 and btc_up):
                continue
            px = ctx.get(c, (None,))[0]
            if not px:
                continue
            amt = min(eq / len(COINS), st["balance"])
            if amt < 1:
                continue
            cost = _cost(c, amt)
            units = (amt - cost) / px
            st["balance"] -= amt
            st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
            st["positions"].append({"id": st["next_id"], "coin": c, "name": c, "units": units, "avg": px,
                                    "value": round(units * px, 6), "cost_basis": amt, "entry_time": engine.iso(now),
                                    "entry_day": day_start, "days": 0})
            st["next_id"] += 1
            engine.log(st, now, f"ΑΓΟΡΑ {c} {amt:.2f}$ @ {px:.6g} · RSI2 {r:.1f}")
        st["last_day"] = day
        st["signals"] = {c: round(s[0], 1) for c, s in sig.items() if s[0] is not None}
        st["btc_up"] = btc_up
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
