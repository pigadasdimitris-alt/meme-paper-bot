"""IBS σε πτωτική αγορά, 15 ETF (paper, 100$): αγορά βουτιάς ETF ΜΟΝΟ όταν είναι ΚΑΤΩ από τον μέσο 200 ημερών.

Νέος ξεχωριστός agent (ερευνητής, 22/12/2026). Ίδιος κανόνας με τον αποσυρμένο bearibs (4 ETF, 0,7 trades/εβδομάδα),
σε 15 ETF ώστε να περνά το κριτήριο ενεργότητας (≥ 1 trade/εβδομάδα). Πηγή: Connors/Alvarez, Pagonidis «The IBS Effect».

IBS = (κλείσιμο − χαμηλό) / (υψηλό − χαμηλό) της ημέρας.

Κανόνες (ίδιοι με το backtest, Yahoo ημερήσια):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη, με τη σημερινή τιμή ως κλείσιμο.
- Είσοδος (long, χωρίς μόχλευση, 20% του κεφαλαίου ανά θέση, έως 5 θέσεις, προτεραιότητα στο χαμηλότερο IBS):
  κλείσιμο < μέσος 200 ημερών ΚΑΙ IBS < 0,2.
- Έξοδος: κλείσιμο πάνω από το χθεσινό υψηλό ή μετά από 5 μέρες συναλλαγών. Χωρίς stop.
- Κόστος 0,05% ανά πλευρά.
Backtest (22/12/2026): 2000–2017 PF 1,34 (1.975 trades)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2018–2026 PF 1,42, 953 trades,
64% επιτυχία, CAGR 7,8%, χειρότερη πτώση χαρτοφυλακίου −14%, Sharpe 0,87, ~2 trades/εβδομάδα.
Με 2× κόστη PF 1,30· 15 γειτονικές ρυθμίσεις (IBS 0,1–0,3 × 3/5/8 μέρες) OOS PF 1,31–1,96. Αρνητικά έτη: 2001, 2002,
2015, 2018. Πρόβλεψη: μικρό θετικό αποτέλεσμα με πολλές μικρές απώλειες σε συνεχόμενη πτώση.
"""
from . import engine, majors
from .ibs5 import daily, NY
from .bearibs import ibs, _close

TICKERS = ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "SMH", "EFA", "EEM", "XLE", "XLV", "XLI", "XLY", "XLB", "XLU"]
TREND, IBS_IN, MAX_DAYS = 200, 0.2, 5
SLOT, MAX_POS = 0.2, 5
COST = 0.0005
MIN_DATA = 12
EPOCH = "2026-12-22-bearibs15"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900


def signal(bars):
    """True αν το τελευταίο κερί δίνει είσοδο (κλείσιμο < SMA200 και IBS < 0,2)."""
    if len(bars) < TREND + 1:
        return False
    c = [b[3] for b in bars]
    return c[-1] < sum(c[-TREND:]) / TREND and ibs(bars[-1]) < IBS_IN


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
    late = ny.hour == 15 and ny.minute >= 55
    held = {p["name"] for p in st["positions"]}
    if len(data) < len(TICKERS) and not (late and len(data) >= MIN_DATA and held <= set(data)):
        if late:
            raise RuntimeError(f"ήρθαν σημερινές τιμές μόνο για {len(data)}/{len(TICKERS)} ETF από το Yahoo "
                               "για τον agent «IBS πτωτικής αγοράς 15 ETF»")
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
    cand = sorted((round(ibs(b[-1]), 3), t) for t, b in data.items() if t not in held and signal(b))
    below = sum(1 for b in data.values() if b[-1][3] < sum(r[3] for r in b[-TREND:]) / TREND)
    if not cand:
        engine.log(st, now, f"{today}: {below}/{len(data)} ETF κάτω από τον SMA200, κανένα με IBS < {IBS_IN} — καμία θέση")
    eq = majors.equity(st)
    for x, t in cand:
        if len(st["positions"]) >= MAX_POS:
            break
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        px = data[t][-1][3]
        sh = cost / px
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": px, "shares": sh, "cost": round(cost, 4),
                                "entry_time": engine.iso(now), "days": 0, "value": round(cost - COST * sh * px, 4),
                                "ibs": x})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (IBS {x:.2f}, κάτω από τον μέσο 200 ημερών)")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
