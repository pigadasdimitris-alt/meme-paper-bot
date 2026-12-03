"""IBS Nasdaq (paper, 100$): επιστροφή στον μέσο με το Internal Bar Strength στο QQQ.

IBS = (κλείσιμο − χαμηλό ημέρας) / (υψηλό ημέρας − χαμηλό ημέρας): κοντά στο 0 = κλείσιμο στο χαμηλό της μέρας.
Πηγές: Pagonidis, «The IBS Effect: Mean Reversion in Equity ETFs» (NAAIM 2014)· arXiv 2306.12434.

Κανόνες (ίδιοι με το backtest του ερευνητή, 3/12/2026):
- Κάθε μέρα συναλλαγών, λίγο πριν το κλείσιμο (15:40–16:00 Νέα Υόρκη) υπολογίζουμε το IBS με το
  υψηλό/χαμηλό της ημέρας μέχρι εκείνη τη στιγμή και την τρέχουσα τιμή.
- Είσοδος (long, όλο το κεφάλαιο, χωρίς μόχλευση): IBS < 0,2. Χωρίς φίλτρο τάσης (διαφορά από το RSI2).
- Έξοδος: IBS > 0,8 στο κλείσιμο, ή μετά από 10 μέρες συναλλαγών.
- Κόστος 0,03% ανά πλευρά (spread + ολίσθηση).
Backtest Nasdaq 5' (απόφαση ~15:55): 2012–2021 PF 1,71 (270 trades)· εκτός δείγματος 2022–2026 PF 1,42,
138 trades, 69% επιτυχία, max DD −18%. ~0,5 trades την εβδομάδα, στην αγορά ~35% του χρόνου.
"""
import json
import time
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import engine, majors

NY = ZoneInfo("America/New_York")
SYMBOL = "QQQ"
COST = 0.0003           # ανά πλευρά
IBS_IN = 0.2
IBS_OUT = 0.8
MAX_DAYS = 10
WINDOW = ((15, 40), (16, 0))
EPOCH = "2026-12-03-ibs"

_CACHE = {"t": 0.0, "data": None}


def yahoo_today(symbol=SYMBOL):
    """Σημερινό κερί QQQ: (ημερομηνία ΝΥ 'YYYY-MM-DD', υψηλό, χαμηλό, τρέχουσα τιμή) ή None."""
    if _CACHE["data"] and time.time() - _CACHE["t"] < 60:
        return _CACHE["data"]
    for host in ("query1", "query2"):
        try:
            req = urllib.request.Request(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=5d",
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            res = d["chart"]["result"][0]
            meta = res.get("meta", {})
            q = res["indicators"]["quote"][0]
            ts = res.get("timestamp") or []
            if not ts:
                raise ValueError("κενά δεδομένα")
            day = datetime.fromtimestamp(ts[-1], timezone.utc).astimezone(NY).date().isoformat()
            price = meta.get("regularMarketPrice") or q["close"][-1]
            hi = meta.get("regularMarketDayHigh") or q["high"][-1]
            lo = meta.get("regularMarketDayLow") or q["low"][-1]
            if price is None or hi is None or lo is None:
                raise ValueError("λείπουν τιμές")
            hi, lo, price = float(hi), float(lo), float(price)
            out = (day, max(hi, price), min(lo, price), price)
            _CACHE.update(t=time.time(), data=out)
            return out
        except Exception:
            time.sleep(2)
    return None


def ibs(hi, lo, price):
    rng = hi - lo
    if rng <= 0:
        return 0.5
    return (price - lo) / rng


def _hm(dt):
    return (dt.hour, dt.minute)


def _close(st, pos, price, reason, now):
    gross = (price - pos["entry"]) * pos["shares"]
    fees = COST * pos["shares"] * (price + pos["entry"])
    pnl = gross - fees
    st["balance"] += pnl
    st["positions"].remove(pos)
    st["closed"].append({
        "id": pos["id"], "name": pos["name"], "entry_time": pos["entry_time"], "exit_time": engine.iso(now),
        "hold_min": round((now - engine.parse_time(pos["entry_time"])).total_seconds() / 60, 1),
        "entry_market": pos["entry"], "exit_market": price, "cost": round(pos["equity_at_entry"], 4),
        "pnl": round(pnl, 4), "pnl_pct": round(100 * pnl / pos["equity_at_entry"], 2), "reason": reason})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ {pos['name']} — {reason} — {pnl:+.2f}$")


def cycle(st, now=None, today_fn=yahoo_today):
    now = now or engine.now_utc()
    now_ny = now.astimezone(NY)
    today = now_ny.date().isoformat()
    pos = st["positions"][0] if st["positions"] else None
    in_window = now_ny.weekday() < 5 and WINDOW[0] <= _hm(now_ny) < WINDOW[1]
    if pos is None and not in_window:
        majors.snap(st, now)
        return
    bar = today_fn()
    if not bar:
        raise RuntimeError("δεν ήρθαν τιμές QQQ από το Yahoo")
    day, hi, lo, price = bar
    if pos is not None:
        pos["value"] = round((price - pos["entry"]) * pos["shares"] - COST * pos["shares"] * pos["entry"], 4)
    # μία απόφαση την ημέρα, μόνο αν η αγορά είναι ανοιχτή σήμερα (το τελευταίο κερί είναι σημερινό)
    if not in_window or st.get("ibs_day") == today or day != today:
        st["stats"]["scans"] += 1
        majors.snap(st, now)
        return
    st["ibs_day"] = today
    x = ibs(hi, lo, price)
    if pos is None:
        if x < IBS_IN:
            eq = st["balance"]
            shares = eq / price
            pos = {"id": st["next_id"], "name": "QQQ αγορά", "side": "long", "entry": price, "shares": shares,
                   "equity_at_entry": eq, "entry_time": engine.iso(now), "entry_day": today, "days": 0,
                   "value": round(-COST * shares * price, 4), "symbol": SYMBOL}
            st["next_id"] += 1
            st["positions"].append(pos)
            engine.log(st, now, f"ΑΝΟΙΓΜΑ QQQ αγορά @ {price:.2f} · IBS {x:.2f} (εύρος {lo:.2f}–{hi:.2f})")
        else:
            engine.log(st, now, f"{today}: IBS {x:.2f}, τιμή {price:.2f} — καμία θέση")
    else:
        pos["days"] = pos.get("days", 0) + 1
        if x > IBS_OUT:
            _close(st, pos, price, f"IBS {x:.2f} > 0,8", now)
        elif pos["days"] >= MAX_DAYS:
            _close(st, pos, price, "10 μέρες", now)
    st["stats"]["scans"] += 1
    majors.snap(st, now)
