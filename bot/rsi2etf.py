"""RSI(2) σε 25 αγορές (paper, 100$): η στρατηγική RSI(2) του Connors πάνω σε ETF από όλες τις κατηγορίες.

Γιατί: όλες οι στρατηγικές που πέρασαν τον έλεγχο αγοράζουν μόνο σε ανοδική αγορά, οπότε όταν πέφτουν το BTC
και το Nasdaq το εργαστήριο «κοιμάται». Με 25 διαφορετικές αγορές (μετοχές ΗΠΑ, κλάδοι, χώρες, χρυσός, ασήμι,
πετρέλαιο, ομόλογα, ακίνητα) πάντα κάποιες είναι σε ανοδική τάση.

Κανόνες (backtest Yahoo, προσαρμοσμένες τιμές, 7/12/2026):
- Κάθε μέρα συναλλαγών 15:40–16:00 Νέα Υόρκη (22:40–23:00 Ελλάδα), με τη σημερινή τιμή ως κλείσιμο:
- Είσοδος (long, χωρίς μόχλευση): RSI(2) < 10 ΚΑΙ τιμή πάνω από τον μέσο 200 ημερών. Έως 5 θέσεις,
  20% του κεφαλαίου η καθεμία· προτεραιότητα στο χαμηλότερο RSI.
- Έξοδος: κλείσιμο πάνω από τον μέσο 5 ημερών, ή μετά από 10 μέρες συναλλαγών.
- Κόστος 0,03% ανά πλευρά.
Αποτελέσματα: 2011–2021 PF 1,30 (2.027 trades, 70% επιτυχία)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2022–2026 PF 1,65
(913 trades, 68% επιτυχία, +0,36%/trade), PF 1,56 με διπλά κόστη, 1,59 χωρίς τα 5 καλύτερα trades,
21 από 25 ETF θετικά· ~3–4 trades την εβδομάδα.
"""
import time
from zoneinfo import ZoneInfo

from . import engine, majors, rsi2

NY = ZoneInfo("America/New_York")
TICKERS = ["SPY", "QQQ", "IWM", "DIA", "GLD", "SLV", "TLT", "IEF", "XLE", "XLF", "XLK", "XLV", "XLI", "XLU", "XLP",
           "XLY", "EFA", "EEM", "EWJ", "EWG", "FXI", "USO", "DBA", "VNQ", "HYG"]
RSI_IN, TREND, EXIT_SMA, MAX_DAYS = 10.0, 200, 5, 10
MAX_POS, SLOT = 5, 0.20
COST = 0.0003
EPOCH = "2026-12-07-rsi2etf"
WINDOW = ((15, 40), (16, 0))
MARK_EVERY = 900
_C = {}


def daily(sym):
    """Ημερήσια κλεισίματα 2 ετών (τελευταίο = τρέχουσα τιμή), με cache 2 λεπτών ανά σύμβολο."""
    c = _C.get(sym)
    if c and time.time() - c[0] < 120:
        return c[1]
    rsi2._CACHE.update(t=0.0, data=None)
    d = rsi2.yahoo_daily(sym)
    rsi2._CACHE.update(t=0.0, data=None)          # να μη «μπερδευτεί» ο agent RSI(2) Nasdaq με άλλο σύμβολο
    if d:
        _C[sym] = (time.time(), d)
    return d


def _close(st, p, price, reason, now):
    gross = (price - p["entry"]) * p["shares"]
    pnl = gross - COST * p["shares"] * (price + p["entry"])
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": price, "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": reason})
    engine.log(st, now, f"ΠΩΛΗΣΗ {p['name']} — {reason} — {pnl:+.2f}$")


def cycle(st, now=None, daily_fn=daily):
    now = now or engine.now_utc()
    ny = now.astimezone(NY)
    today = ny.date().isoformat()
    in_window = ny.weekday() < 5 and WINDOW[0] <= (ny.hour, ny.minute) < WINDOW[1]
    now_s = int(now.timestamp())
    # αποτίμηση ανοιχτών θέσεων (κάθε 15′, ή στο παράθυρο)
    if st["positions"] and (in_window or now_s - st.get("last_mark", 0) >= MARK_EVERY):
        st["last_mark"] = now_s
        for p in st["positions"]:
            b = daily_fn(p["name"])
            if b:
                px = b[-1][1]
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
            data[t] = [x[1] for x in b]
    if len(data) < len(TICKERS) // 2:
        if ny.hour == 15 and ny.minute >= 55:
            raise RuntimeError("λίγες τιμές ETF από το Yahoo για το RSI(2)")
        majors.snap(st, now)
        return
    st["day"] = today
    # έξοδοι
    for p in list(st["positions"]):
        c = data.get(p["name"])
        if not c:
            continue
        p["days"] = p.get("days", 0) + 1
        sma5 = sum(c[-EXIT_SMA:]) / EXIT_SMA
        if c[-1] > sma5:
            _close(st, p, c[-1], "πάνω από τον μέσο 5 ημερών", now)
        elif p["days"] >= MAX_DAYS:
            _close(st, p, c[-1], f"{MAX_DAYS} μέρες", now)
    # είσοδοι
    held = {p["name"] for p in st["positions"]}
    cands = []
    for t, c in data.items():
        if t in held:
            continue
        r = rsi2.rsi(c[-60:])
        if r is not None and r < RSI_IN and c[-1] > sum(c[-TREND:]) / TREND:
            cands.append((r, t, c[-1]))
    eq = majors.equity(st)
    for r, t, px in sorted(cands)[:max(0, MAX_POS - len(st["positions"]))]:
        cost = min(SLOT * eq, st["balance"])
        if cost < 1:
            break
        sh = cost / px
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": px, "shares": sh, "cost": round(cost, 4),
                                "entry_time": engine.iso(now), "days": 0, "value": round(cost, 4), "rsi": round(r, 1)})
        st["next_id"] += 1
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (RSI2 {r:.1f})")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
