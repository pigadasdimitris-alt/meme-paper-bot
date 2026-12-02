"""RSI(2) Nasdaq (paper, 100$): βραχυπρόθεσμη επιστροφή στον μέσο στο QQQ (Larry Connors).

Κανόνες (ίδιοι με το backtest του ερευνητή, 2/12/2026):
- Κάθε μέρα συναλλαγών, λίγο πριν το κλείσιμο (15:40–16:00 Νέα Υόρκη = 22:40–23:00 Ελλάδα) υπολογίζουμε
  το RSI 2 ημερών με τις ημερήσιες τιμές κλεισίματος (η σημερινή = τρέχουσα τιμή).
- Είσοδος (long, όλο το κεφάλαιο, χωρίς μόχλευση): RSI(2) < 20 ΚΑΙ τιμή πάνω από τον μέσο 200 ημερών.
- Έξοδος: κλείσιμο πάνω από τον μέσο 5 ημερών, ή μετά από 10 μέρες συναλλαγών.
- Κόστος 0,03% ανά πλευρά (spread + ολίσθηση).
Backtest Nasdaq 5' (κλείσιμο 15:55): 2012–2021 PF 2,0 (146 trades)· εκτός δείγματος 2022–2026 PF 2,0,
69 trades, 75% επιτυχία, max DD −7%. Ελάχιστες θέσεις (~14 τον χρόνο), εκτός αγοράς ~78% του χρόνου.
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
RSI_N = 2
RSI_IN = 20.0
TREND = 200
EXIT_SMA = 5
MAX_DAYS = 10
WINDOW = ((15, 40), (16, 0))
EPOCH = "2026-12-02-rsi2"

_CACHE = {"t": 0.0, "data": None}


def yahoo_daily(symbol=SYMBOL):
    """Ημερήσια κεριά 2 ετών: λίστα (ημερομηνία ΝΥ 'YYYY-MM-DD', close). Το τελευταίο = σημερινό/τρέχον."""
    if _CACHE["data"] and time.time() - _CACHE["t"] < 120:
        return _CACHE["data"]
    for host in ("query1", "query2"):
        try:
            req = urllib.request.Request(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=2y",
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read().decode())
            res = d["chart"]["result"][0]
            closes = res["indicators"]["quote"][0]["close"]
            out = []
            for t, c in zip(res.get("timestamp") or [], closes):
                if c is not None:
                    day = datetime.fromtimestamp(t, timezone.utc).astimezone(NY).date().isoformat()
                    if out and out[-1][0] == day:
                        out[-1] = (day, float(c))
                    else:
                        out.append((day, float(c)))
            price = res.get("meta", {}).get("regularMarketPrice")
            if out and price:
                out[-1] = (out[-1][0], float(price))
            _CACHE.update(t=time.time(), data=out)
            return out
        except Exception:
            time.sleep(2)
    return None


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


def cycle(st, now=None, daily_fn=yahoo_daily):
    now = now or engine.now_utc()
    now_ny = now.astimezone(NY)
    today = now_ny.date().isoformat()
    pos = st["positions"][0] if st["positions"] else None
    in_window = now_ny.weekday() < 5 and WINDOW[0] <= _hm(now_ny) < WINDOW[1]
    if pos is None and not in_window:
        majors.snap(st, now)
        return
    bars = daily_fn()
    if not bars or len(bars) < TREND + 5:
        raise RuntimeError("δεν ήρθαν αρκετές ημερήσιες τιμές QQQ από το Yahoo")
    price = bars[-1][1]
    if pos is not None:
        pos["value"] = round((price - pos["entry"]) * pos["shares"] - COST * pos["shares"] * pos["entry"], 4)
    # μία απόφαση την ημέρα, μόνο αν η αγορά είναι ανοιχτή σήμερα (το τελευταίο κερί είναι σημερινό)
    if not in_window or st.get("rsi2_day") == today or bars[-1][0] != today:
        st["stats"]["scans"] += 1
        majors.snap(st, now)
        return
    st["rsi2_day"] = today
    closes = [c for _, c in bars]
    r = rsi(closes)
    sma_t = sum(closes[-TREND:]) / TREND
    sma_x = sum(closes[-EXIT_SMA:]) / EXIT_SMA
    if pos is None:
        if r is not None and r < RSI_IN and price > sma_t:
            eq = st["balance"]
            shares = eq / price
            pos = {"id": st["next_id"], "name": "QQQ αγορά", "side": "long", "entry": price, "shares": shares,
                   "equity_at_entry": eq, "entry_time": engine.iso(now), "entry_day": today, "days": 0,
                   "value": round(-COST * shares * price, 4), "symbol": SYMBOL}
            st["next_id"] += 1
            st["positions"].append(pos)
            engine.log(st, now, f"ΑΝΟΙΓΜΑ QQQ αγορά @ {price:.2f} · RSI2 {r:.1f} · μέσος 200 {sma_t:.2f}")
        else:
            engine.log(st, now, f"{today}: RSI2 {r:.1f}, τιμή {price:.2f} / μέσος 200 {sma_t:.2f} — καμία θέση")
    else:
        pos["days"] = pos.get("days", 0) + 1
        if price > sma_x:
            _close(st, pos, price, "πάνω από τον μέσο 5 ημερών", now)
        elif pos["days"] >= MAX_DAYS:
            _close(st, pos, price, "10 μέρες", now)
    st["stats"]["scans"] += 1
    majors.snap(st, now)
