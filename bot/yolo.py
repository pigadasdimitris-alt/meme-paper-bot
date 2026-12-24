"""«Ρουλέτα x10» (paper, 100$): ΕΞΑΙΡΕΤΙΚΑ ΕΠΙΘΕΤΙΚΟ ΠΕΙΡΑΜΑ, 24/12/2026.

Ίδια σήματα με το fast15 (breakout 15′ σε BTC/ETH/SOL), αλλά με μόχλευση x10 και χωρίς stop.
Ερώτημα: τι κάνει ο κίνδυνος όταν μεγεθύνουμε ένα σήμα που ΔΕΝ έχει αποδεδειγμένο πλεονέκτημα;
Αναμενόμενο: μεγάλες διακυμάνσεις, πιθανή εκκαθάριση. Είναι ΜΟΝΟ paper: δείχνει τι θα συνέβαινε, δεν κινδυνεύει τίποτα.
- Μέγεθος: 1/3 του κεφαλαίου ως margin ανά coin, θέση = margin x 10.
- Εκκαθάριση: αν χαθεί το 90% του margin (κίνηση ~9% αντίθετα) η θέση κλείνει με απώλεια.
- Έξοδος: μετά από 12 κεριά (3 ώρες). Κόστος 0,06% ανά πλευρά πάνω στη μόχλευση.
Απόσυρση: ίδιος κανόνας με τους άλλους (≥20 trades και κάτω από 92$).
"""
from . import engine, majors, fast15

COINS = fast15.COINS
LOOK, TREND, HOLD = fast15.LOOK, fast15.TREND, fast15.HOLD
LEV = 10
SLOT = 1 / 3
COST = fast15.COST
LIQ = 0.90
EPOCH = "2026-12-24-yolo"


def _gross(p, px):
    return p["side"] * (px - p["entry"]) * p["shares"]


def _value(p, px):
    return p["cost"] + _gross(p, px) - COST * p["shares"] * p["entry"]


def _close(st, p, px, now, reason):
    if reason == "εκκαθάριση":
        pnl = -p["cost"]
    else:
        pnl = _gross(p, px) - COST * p["shares"] * (px + p["entry"])
        pnl = max(pnl, -p["cost"])
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "side": "long" if p["side"] > 0 else "short",
                         "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": px, "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": reason})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ {p['name']} x{LEV} ({reason}) — {pnl:+.2f}$")


def cycle(st, now=None, candles_fn=fast15.candles):
    now = now or engine.now_utc()
    last = st.setdefault("last_bar", {})
    for coin in COINS:
        b = candles_fn(coin)
        if not b or len(b) < TREND + 1:
            continue
        t, px = b[-1]
        pos = next((p for p in st["positions"] if p["name"] == coin), None)
        if pos:
            if _value(pos, px) <= (1 - LIQ) * pos["cost"]:
                _close(st, pos, px, now, "εκκαθάριση")
                pos = None
            else:
                pos["value"] = round(_value(pos, px), 4)
                pos["last_pct"] = round(100 * pos["side"] * (px / pos["entry"] - 1) * LEV, 2)
        if last.get(coin) == t:
            continue
        last[coin] = t
        if pos:
            pos["bars"] = pos.get("bars", 0) + 1
            if pos["bars"] >= HOLD:
                _close(st, pos, px, now, "3 ώρες")
                pos = None
        if pos:
            continue
        c = [x[1] for x in b]
        prev = c[-LOOK - 1:-1]
        sma = sum(c[-TREND - 1:]) / (TREND + 1)
        side = 1 if px > max(prev) and px > sma else -1 if px < min(prev) and px < sma else 0
        if not side:
            continue
        cost = min(SLOT * majors.equity(st), st["balance"])
        if cost < 1:
            continue
        st["balance"] -= cost
        shares = cost * LEV / px
        st["positions"].append({"id": st["next_id"], "name": coin, "side": side, "entry": px, "shares": shares,
                                "cost": round(cost, 4), "entry_time": engine.iso(now), "bars": 0,
                                "value": round(cost - COST * shares * px, 4)})
        st["next_id"] += 1
        engine.log(st, now, f"{'LONG' if side > 0 else 'SHORT'} x{LEV} {coin} margin {cost:.2f}$ @ {px:.2f}")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
