"""EUR/USD «ώρα fixing» (paper, 100$) — δοκιμαστικός agent από βίντεο TikTok (@tradebydata.en), ΚΑΙ ΜΕ ΑΡΝΗΤΙΚΟ BACKTEST.

Κανόνες του βίντεο: Τρίτη–Παρασκευή, SHORT EUR/USD στις 09:00 Λονδίνου, stop 40 pips, χωρίς στόχο, κλείσιμο 13:00.
Backtest 19/12/2026 (HistData 5′, 2015–2026, 2.454 trades, κόστος 1 pip): συνολικά PF 1,07· 2015–2020 PF 1,13,
2021–2026 PF 1,00 (3/6 έτη θετικά)· με κόστος 2 pips PF 0,96. Μπήκε ΜΟΝΟ επειδή το ζήτησε ο Δημήτρης ως δοκιμή.
Μέγεθος: ρίσκο 1% του κεφαλαίου στο stop (άρα συμβόλαιο ~3x το κεφάλαιο), περιθώριο 1/30.
"""
import json
import time
import urllib.request
from zoneinfo import ZoneInfo

from . import engine, majors

LON = ZoneInfo("Europe/London")
EPOCH = "2026-12-19-fxfix"
SL_PIPS, PIP, RISK, MARGIN, COST_PIPS = 40, 0.0001, 0.01, 1 / 30, 1.0
T_IN, T_OUT = (9, 0), (13, 0)
ENTRY_WINDOW_MIN = 15
_C = {}


def bars():
    """Κεριά 5′ EUR/USD 2 ημερών: λίστα (epoch, open, high, low, close)."""
    if _C.get("d") and time.time() - _C["t"] < 45:
        return _C["d"]
    for host in ("query1", "query2"):
        try:
            req = urllib.request.Request(
                f"https://{host}.finance.yahoo.com/v8/finance/chart/EURUSD=X?interval=5m&range=2d",
                headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                res = json.loads(r.read().decode())["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            out = [(t, o, h, l, c) for t, o, h, l, c in zip(res["timestamp"], q["open"], q["high"], q["low"], q["close"])
                   if None not in (o, h, l, c)]
            if out:
                _C.update(t=time.time(), d=out)
                return out
        except Exception:
            continue
    return []


def _close(st, p, price, reason, now):
    pnl = (p["entry"] - price) * p["units"] - COST_PIPS * PIP * p["units"]
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": round(price, 5), "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": reason})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ SHORT EUR/USD — {reason} — {pnl:+.3f}$")


def cycle(st, now=None, bars_fn=bars):
    now = now or engine.now_utc()
    ln = now.astimezone(LON)
    today = ln.date().isoformat()
    hm = (ln.hour, ln.minute)
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    # ανοιχτή θέση: stop, κλείσιμο 13:00, ή αποτίμηση
    for p in list(st["positions"]):
        b = bars_fn()
        if not b:
            break
        since = [x for x in b if x[0] >= p["entry_ts"]]
        stop = p["entry"] + SL_PIPS * PIP
        if any(x[2] >= stop for x in since):
            _close(st, p, stop, f"stop {SL_PIPS} pips", now)
        elif p["day"] != today or hm >= T_OUT:
            _close(st, p, b[-1][4], "κλείσιμο 13:00 Λονδίνου", now)
        else:
            px = b[-1][4]
            p["last_pct"] = round(100 * (p["entry"] / px - 1), 3)
            p["value"] = round(p["cost"] + (p["entry"] - px) * p["units"] - COST_PIPS * PIP * p["units"], 4)
    # είσοδος
    open_ = ln.weekday() in (1, 2, 3, 4) and T_IN <= hm < (T_IN[0], T_IN[1] + ENTRY_WINDOW_MIN)
    if open_ and st.get("day") != today and not st["positions"]:
        b = bars_fn()
        if not b:
            raise RuntimeError("δεν ήρθαν τιμές EUR/USD από το Yahoo")
        t0 = int(ln.replace(hour=T_IN[0], minute=T_IN[1], second=0, microsecond=0).timestamp())
        first = next((x for x in b if x[0] >= t0), b[-1])
        px = first[1] if first[0] >= t0 else b[-1][4]
        eq = majors.equity(st)
        units = RISK * eq / (SL_PIPS * PIP)
        cost = min(units * px * MARGIN, st["balance"])
        if cost >= 1:
            st["day"] = today
            st["balance"] -= cost
            st["positions"].append({"id": st["next_id"], "name": "EUR/USD SHORT", "entry": px, "units": units,
                                    "cost": round(cost, 4), "entry_ts": t0, "day": today,
                                    "entry_time": engine.iso(now), "value": round(cost, 4)})
            st["next_id"] += 1
            engine.log(st, now, f"SHORT EUR/USD @ {px:.5f} (stop {px + SL_PIPS * PIP:.5f}, ρίσκο {RISK * 100:.0f}%)")
    majors.snap(st, now)
