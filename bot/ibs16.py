"""IBS 1 ημέρας σε 16 ETF χωρίς Πέμπτη (paper, 100$): αγορά στο κλείσιμο όταν IBS < 0,1, πώληση στο επόμενο κλείσιμο.

Νέος agent (ερευνητής, 28/12/2026). Πηγή: Quantpedia, «The Internal Bar Strength Effect Revisited II: Calendar and
Trend Robustness of the IBS After 2013» (μέσω Quantocracy). Το άρθρο βρίσκει ότι το long IBS < 0,10 επιβιώνει
εκτός δείγματος και ότι η Παρασκευή είναι η πιο αδύναμη μέρα· εδώ ΔΕΝ ανοίγουμε θέση την Πέμπτη (που θα κρατούσε
την Παρασκευή). Χωρίς φίλτρο τάσης, ώστε να δουλεύει σε κάθε φάση της αγοράς.

IBS = (κλείσιμο − χαμηλό) / (υψηλό − χαμηλό) της ημέρας.

Κανόνες (ίδιοι με το backtest, Yahoo ημερήσια):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη, με τη σημερινή τιμή ως κλείσιμο.
- Πρώτα πωλούνται ΟΛΕΣ οι ανοιχτές θέσεις (κράτημα μία μέρα συναλλαγών).
- Είσοδος (long, χωρίς μόχλευση, 1/16 του κεφαλαίου ανά ETF): IBS < 0,1, μόνο Δευτέρα/Τρίτη/Τετάρτη/Παρασκευή.
- Κόστος 0,05% ανά πλευρά (προμήθεια + slippage).
Backtest (28/12/2026, 2012–2021 / ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2022–2026): IS PF 1,31 (2.987 trades)· OOS PF 1,29, 1.694 trades
(~6,5/εβδομάδα), 52% επιτυχία, CAGR 2,9%, χειρότερη πτώση −5,6%. 2022 (πτωτική) PF 1,38, 2023 PF 0,74.
Γειτονικά IBS 0,15/0,2: OOS PF 1,22/1,18. ΑΔΥΝΑΜΙΑ: με 2× κόστη OOS PF 1,08 — πολύ ευαίσθητο στα κόστη.
Πρόβλεψη: πολλά μικρά trades, μικρό θετικό αποτέλεσμα· αν τα πραγματικά spread είναι μεγαλύτερα, γύρω στο μηδέν.
"""
from . import engine, majors
from .ibs5 import daily, NY
from .bearibs import ibs, _close

TICKERS = ["QQQ", "SPY", "IWM", "EWJ", "EWH", "FXI", "EWU", "EWG", "EWQ", "EWP", "EWA", "EPI", "EWD", "EWS", "EWI", "EWY"]
IBS_IN = 0.1
ENTRY_DAYS = (0, 1, 2, 4)   # Δευτέρα, Τρίτη, Τετάρτη, Παρασκευή (όχι Πέμπτη)
SLOT = 1 / 16
COST = 0.0005
MIN_DATA = 13
EPOCH = "2026-12-28-ibs16"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900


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
        if b and len(b) >= 5 and b[-1][0] == today:
            data[t] = b
    late = ny.hour == 15 and ny.minute >= 55
    held = {p["name"] for p in st["positions"]}
    if len(data) < len(TICKERS) and not (late and len(data) >= MIN_DATA and held <= set(data)):
        if late:
            raise RuntimeError(f"ήρθαν σημερινές τιμές μόνο για {len(data)}/{len(TICKERS)} ETF από το Yahoo "
                               "για τον agent «IBS 1 ημέρας · 16 ETF»")
        majors.snap(st, now)
        return
    st["day"] = today
    for p in list(st["positions"]):
        px = data[p["name"]][-1][3]
        _close(st, p, px, f"επόμενο κλείσιμο ({px:.2f})", now)
    if ny.weekday() not in ENTRY_DAYS:
        engine.log(st, now, f"{today}: Πέμπτη — καμία νέα θέση (η Παρασκευή είναι η πιο αδύναμη μέρα)")
        st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
        majors.snap(st, now)
        return
    cand = sorted((round(ibs(b[-1]), 3), t) for t, b in data.items() if ibs(b[-1]) < IBS_IN)
    if not cand:
        engine.log(st, now, f"{today}: κανένα ETF με IBS < {IBS_IN} — καμία θέση")
    eq = majors.equity(st)
    for x, t in cand:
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
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (IBS {x:.2f})")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
