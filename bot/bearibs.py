"""IBS σε πτωτική αγορά (paper, 100$): αγορά δεικτών ΗΠΑ ΜΟΝΟ όταν είναι ΚΑΤΩ από τον μέσο 200 ημερών.

Συμπληρώνει τους ibs/ibs5/rsi2/ndxmr, που κάθονται όταν η αγορά είναι κάτω από τον SMA200 (αίτημα Δημήτρη 8/12:
να υπάρχει agent που δουλεύει σε κάθε φάση). Πηγή: Connors/Alvarez (οι βραχυπρόθεσμες βουτιές είναι
ισχυρότερες κάτω από τον SMA200), Pagonidis «The IBS Effect» (NAAIM 2014), QuantSeeker «What works below the 200-day».

IBS = (κλείσιμο − χαμηλό) / (υψηλό − χαμηλό) της ημέρας.

Κανόνες (ίδιοι με το backtest του ερευνητή, Yahoo ημερήσια προσαρμοσμένα, 19/12/2026):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη, με τη σημερινή τιμή ως κλείσιμο.
- Είσοδος (long, χωρίς μόχλευση, 25% του κεφαλαίου ανά ETF, SPY/QQQ/IWM/DIA):
  κλείσιμο < μέσος 200 ημερών ΚΑΙ IBS < 0,2.
- Έξοδος: κλείσιμο πάνω από το χθεσινό υψηλό ή μετά από 5 μέρες συναλλαγών. Χωρίς stop.
- Κόστος 0,05% ανά πλευρά.
Αποτελέσματα (4 ETF μαζί, 25% το καθένα): 2000–2017 PF 1,54 (866 trades)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2018–2026
PF 1,89, 319 trades, 72% επιτυχία, CAGR 6,6%, χειρότερη πτώση −9,7%, Sharpe 0,71 (2008 +4%, 2022 +14%).
Χωρίς τα 3 καλύτερα PF 1,79· με 2× κόστη PF 1,75· γείτονες (IBS 0,1/0,3, 10 μέρες, RSI2) OOS PF 1,6–2,3.
"""
from . import engine, majors
from .ibs5 import daily, NY, _close as _close5

TICKERS = ["SPY", "QQQ", "IWM", "DIA"]
TREND, IBS_IN, MAX_DAYS = 200, 0.2, 5
SLOT = 0.25
COST = 0.0005
EPOCH = "2026-12-19-bearibs"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900


def ibs(bar):
    _, h, lo, c = bar
    return 0.5 if h <= lo else (c - lo) / (h - lo)


def signal(bars):
    """True αν το τελευταίο κερί δίνει είσοδο (κλείσιμο < SMA200 και IBS < 0,2)."""
    if len(bars) < TREND + 1:
        return False
    c = [b[3] for b in bars]
    return c[-1] < sum(c[-TREND:]) / TREND and ibs(bars[-1]) < IBS_IN


def _close(st, p, price, reason, now):
    _close5(st, p, price, reason, now)   # ίδιο κόστος 0,05%/πλευρά


def cycle(st, now=None, daily_fn=daily):
    now = now or engine.now_utc()
    ny = now.astimezone(NY)
    today = ny.date().isoformat()
    in_window = ny.weekday() < 5 and WINDOW[0] <= (ny.hour, ny.minute) < WINDOW[1]
    now_s = int(now.timestamp())
    if st["positions"] and (in_window or now_s - st.get("last_mark", 0) >= MARK_EVERY):
        st["last_mark"] = now_s
        for p in st["positions"]:
            b = daily_fn(p["name"])
            if b:
                px = b[-1][3]
                p["value"] = round(p["cost"] + (px - p["entry"]) * p["shares"] - COST * p["shares"] * p["entry"], 4)
                p["last_pct"] = round(100 * (px / p["entry"] - 1), 2)
    if not in_window or st.get("day") == today:
        st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
        majors.snap(st, now)
        return
    data = {}
    for t in TICKERS:
        b = daily_fn(t)
        if b and len(b) >= TREND + 5 and b[-1][0] == today:
            data[t] = b
    if len(data) < len(TICKERS):
        if ny.hour == 15 and ny.minute >= 55:
            raise RuntimeError("δεν ήρθαν σημερινές τιμές SPY/QQQ/IWM/DIA από το Yahoo για τον agent «IBS σε πτωτική αγορά»")
        majors.snap(st, now)
        return
    st["day"] = today
    for p in list(st["positions"]):
        b = data[p["name"]]
        p["days"] = p.get("days", 0) + 1
        if b[-1][3] > b[-2][1]:
            _close(st, p, b[-1][3], f"κλείσιμο {b[-1][3]:.2f} πάνω από το χθεσινό υψηλό {b[-2][1]:.2f}", now)
        elif p["days"] >= MAX_DAYS:
            _close(st, p, b[-1][3], f"πέρασαν {MAX_DAYS} μέρες", now)
    held = {p["name"] for p in st["positions"]}
    eq = majors.equity(st)
    for t, b in data.items():
        x = round(ibs(b[-1]), 3)
        if t in held:
            continue
        if not signal(b):
            c = [r[3] for r in b]
            sma = sum(c[-TREND:]) / TREND
            engine.log(st, now, f"{today}: {t} IBS {x:.2f}, τιμή {c[-1]:.2f} ({100 * (c[-1] / sma - 1):+.1f}% από SMA200) — καμία θέση")
            continue
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        px = b[-1][3]
        sh = cost / px
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": px, "shares": sh, "cost": round(cost, 4),
                                "entry_time": engine.iso(now), "days": 0, "value": round(cost - COST * sh * px, 4),
                                "ibs": x})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (IBS {x:.2f}, κάτω από τον μέσο 200 ημερών)")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
