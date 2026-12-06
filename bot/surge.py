"""Ακραία ημερήσια άνοδος → συνέχεια 2 ημερών σε crypto (paper, 100$), 11 coins του Hyperliquid.

Κανόνες (ίδιοι με το backtest του ερευνητή, 6/12/2026 — «Price overreactions in the cryptocurrency
market», Caporale & Plastun, Quantpedia: στρατηγική «αδράνειας» μετά από ασυνήθιστη άνοδο):
- Μία φορά τη μέρα (μετά τις 00:05 UTC) με τα ΚΛΕΙΣΜΕΝΑ ημερήσια κεριά κάθε coin.
- Σήμα: η χθεσινή ημερήσια απόδοση του coin είναι > μέσος + 2 τυπικές αποκλίσεις των 30 προηγούμενων
  ημερήσιων αποδόσεων ΚΑΙ το BTC κλείνει πάνω από τον μέσο 100 ημερών (φίλτρο αγοράς).
- Αγορά (long, 1/11 του κεφαλαίου, χωρίς μόχλευση) στο κλείσιμο· πώληση ακριβώς 2 μέρες μετά.
  Νέο σήμα στο ίδιο coin ανοίγει δεύτερη θέση (όπως στο backtest).
- Κόστος: fee 0,045% + ολίσθηση (0,03% BTC/ETH, 0,10% άλλα) ανά πλευρά, και το ωριαίο funding.
Backtest Binance 1h→1d, 11 coins: 2021–2024 PF 2,1 (380 trades)· εκτός δείγματος 2025–2026 PF 1,79,
165 trades, 50% επιτυχία, max DD −11%, ~1,7 trades/εβδομάδα. Αρνητικό το 2022, κέρδη συγκεντρωμένα σε λίγους μήνες.
"""
from . import compress, engine, majors, rsi2c

COINS = compress.COINS
EPOCH = "2026-12-06-surge"
WIN, K, HOLD, BTC_SMA = 30, 2.0, 2, 100
DAY = 86400


def zscore(closes):
    """z-score της τελευταίας ημερήσιας απόδοσης έναντι των WIN προηγούμενων (std δείγματος), ή None."""
    if len(closes) < WIN + 2:
        return None
    r = [b / a - 1 for a, b in zip(closes[-WIN - 2:], closes[-WIN - 1:])]
    hist, last = r[:-1], r[-1]
    mu = sum(hist) / len(hist)
    sd = (sum((x - mu) ** 2 for x in hist) / (len(hist) - 1)) ** 0.5
    if sd <= 0:
        return None
    return (last - mu) / sd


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
        closes = {}
        for c in COINS:
            bars = daily_fn(c, day_start)
            if bars and len(bars) >= BTC_SMA + 5:
                closes[c] = [x[1] for x in bars]
        if "BTC" not in closes or len(closes) < len(COINS) // 2:
            raise RuntimeError("λίγα ημερήσια κεριά από το Hyperliquid")
        b = closes["BTC"]
        btc_up = b[-1] > sum(b[-BTC_SMA:]) / BTC_SMA
        # έξοδοι: 2 μέρες μετά την είσοδο
        for p in list(st["positions"]):
            if day_start - p.get("entry_day", day_start) >= HOLD * DAY:
                px = ctx.get(p["coin"], (None,))[0]
                if px:
                    rsi2c._close(st, p, px, f"τέλος κρατήματος {HOLD} ημερών", now)
        eq = majors.equity(st)
        zs = {}
        for c, cl in closes.items():
            z = zscore(cl)
            if z is None:
                continue
            zs[c] = round(z, 2)
            if not (btc_up and z > K):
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
            engine.log(st, now, f"ΑΓΟΡΑ {c} {amt:.2f}$ @ {px:.6g} · ακραία άνοδος z={z:.1f}")
        st["last_day"] = day
        st["z"] = zs
        st["btc_up"] = btc_up
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
