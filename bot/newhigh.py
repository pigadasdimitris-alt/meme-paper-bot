"""Νέο υψηλό 20 ημερών σε crypto (paper, 100$): κρατά όσα coins κλείνουν σε μέγιστο 20 ημερών, 11 coins του Hyperliquid.

Κανόνες (ίδιοι με το backtest του ερευνητή, 5/12/2026 — «BTC at MAX», Quantpedia, απλωμένο σε 11 coins):
- Μία φορά τη μέρα (μετά τις 00:05 UTC) με τα ΚΛΕΙΣΜΕΝΑ ημερήσια κεριά κάθε coin.
- Κράτημα (long, 1/11 του κεφαλαίου ανά coin, χωρίς μόχλευση) όσο: το κλείσιμο της ημέρας είναι το
  υψηλότερο των τελευταίων 20 ημερών ΚΑΙ το BTC κλείνει πάνω από τον μέσο 100 ημερών (φίλτρο αγοράς).
- Έξοδος την πρώτη μέρα που κάποιο από τα δύο δεν ισχύει.
- Κόστος: fee 0,045% + ολίσθηση (0,03% BTC/ETH, 0,10% άλλα) ανά πλευρά, και το ωριαίο funding.
Backtest Binance 1h→1d, 11 coins: 2021–2024 PF 1,71 (729 trades)· εκτός δείγματος 2025–2026 PF 1,5,
232 trades, 39% επιτυχία, max DD −15%, ~2,4 trades/εβδομάδα. Τα κέρδη έρχονται σε λίγους μήνες με τάση.
"""
from . import compress, engine, majors, rsi2c

COINS = compress.COINS
EPOCH = "2026-12-05-newhigh"
LOOKBACK, BTC_SMA = 20, 100
DAY = 86400


def signal(closes):
    """(στο υψηλό 20 ημερών, πάνω από μέσο 100) για τα κλεισίματα ενός coin, ή None αν λίγα δεδομένα."""
    if len(closes) < BTC_SMA + 5:
        return None
    c = closes[-1]
    return c >= max(closes[-LOOKBACK:]), c > sum(closes[-BTC_SMA:]) / BTC_SMA


def cycle(st, now=None, daily_fn=rsi2c.hl_daily, ctx_fn=compress.hl_ctx):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    ctx = ctx_fn()
    if not ctx:
        raise RuntimeError("δεν ήρθαν τιμές από το Hyperliquid")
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
        for p in list(st["positions"]):
            px = ctx.get(p["coin"], (None,))[0]
            s = sig.get(p["coin"])
            if not px or s is None:
                continue
            if not btc_up:
                rsi2c._close(st, p, px, "BTC κάτω από τον μέσο 100", now)
            elif not s[0]:
                rsi2c._close(st, p, px, "όχι πια στο υψηλό 20 ημερών", now)
        held = {p["coin"] for p in st["positions"]}
        for c, (at_high, _) in sig.items():
            if c in held or not (at_high and btc_up):
                continue
            px = ctx.get(c, (None,))[0]
            if not px:
                continue
            amt = min(eq / len(COINS), st["balance"])
            if amt < 1:
                continue
            cost = rsi2c._cost(c, amt)
            units = (amt - cost) / px
            st["balance"] -= amt
            st["stats"]["costs"] = round(st["stats"].get("costs", 0) + cost, 6)
            st["positions"].append({"id": st["next_id"], "coin": c, "name": c, "units": units, "avg": px,
                                    "value": round(units * px, 6), "cost_basis": amt, "entry_time": engine.iso(now),
                                    "entry_day": day_start})
            st["next_id"] += 1
            engine.log(st, now, f"ΑΓΟΡΑ {c} {amt:.2f}$ @ {px:.6g} · νέο υψηλό 20 ημερών")
        st["last_day"] = day
        st["at_high"] = sorted(c for c, s in sig.items() if s[0])
        st["btc_up"] = btc_up
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
