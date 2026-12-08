"""Mean reversion σε μετοχές του Nasdaq-100 (paper, 100$): αγορά σε απότομη βουτιά, πώληση στην πρώτη αναπήδηση.

Πηγή: backtest.substack.com, «Buying Weakness on the Nasdaq 100: What 1,668 Trades Say…» (ζήτησε ο Δημήτρης
από X @SystematicPeter, 7/12/2026). Δοκιμή του ερευνητή 8/12/2026 με ημερήσια Yahoo (100 σημερινές μετοχές).

Κανόνες (ίδιοι με το backtest), μία φορά για κάθε ΟΛΟΚΛΗΡΩΜΕΝΗ μέρα συναλλαγών (μετά τις 16:05 Νέα Υόρκη):
- Σύνολο μετοχών: όσες έχουν ATR 63 ημερών / τιμή στο πάνω μισό (οι πιο «νευρικές»).
- Σήμα στο κλείσιμο: RSI(3) Wilder < 10.
- Είσοδος την ΕΠΟΜΕΝΗ μέρα με εντολή limit 1% κάτω από το χαμηλό της ημέρας του σήματος· αν ανοίξει πιο κάτω,
  γέμισμα στο άνοιγμα· αν δεν φτάσει, ακυρώνεται. Προτεραιότητα στο χαμηλότερο RSI, έως 10 θέσεις των 10%.
- Έξοδος (από την επόμενη μέρα της εισόδου): limit 1,75% πάνω από το χθεσινό κλείσιμο (ξαναϋπολογίζεται κάθε μέρα)·
  αν ανοίξει πιο πάνω, στο άνοιγμα. Χωρίς stop loss.
- Κόστος: ολίσθηση 0,05% ανά πλευρά (μετοχές μεγάλης ρευστότητας, εντολές limit).
Backtest 2012–2021 PF 1,84 (1.070 trades)· ΕΚΤΟΣ ΔΕΙΓΜΑΤΟΣ 2022–2026 PF 1,85, 865 trades, 63% επιτυχία,
max DD −9%, ~3,4 trades/εβδομάδα, θετικό κάθε χρόνο 2012–2026 (2022: +61% ενώ το QQQ έπεσε).
Προσοχή: σημερινές μετοχές του δείκτη (survivorship bias) — το άρθρο χωρίς bias δίνει PF 1,69.
"""
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import engine, majors

NY = ZoneInfo("America/New_York")
EPOCH = "2026-12-08-ndxmr"
TICKERS = ("AAPL MSFT NVDA AMZN META GOOGL AVGO TSLA COST NFLX AMD PEP ADBE CSCO TMUS QCOM INTU TXN AMGN ISRG "
           "CMCSA AMAT HON BKNG VRTX ADP PANW REGN GILD SBUX MU ADI LRCX MDLZ KLAC INTC MELI PDD SNPS CDNS CTAS MAR "
           "PYPL ASML ORLY CRWD CEG MRVL CSX ABNB FTNT ROP NXPI ADSK WDAY PCAR MNST CPRT TTD CHTR DASH AEP PAYX ROST "
           "KDP ODFL FAST AZN DDOG EA KHC FANG GEHC VRSK CTSH LULU EXC BKR CCEP XEL IDXX TEAM CSGP ZS TTWO ON DXCM "
           "CDW BIIB GFS WBD MDB ILMN MCHP ARM APP PLTR LIN SHOP AXON MSTR").split()
RSI_N, RSI_IN, ATR_N = 3, 10.0, 63
ENTRY_BELOW, TARGET = 0.01, 0.0175
SLOTS = 10
SLIP = 0.0005
AFTER_CLOSE = (16, 5)
MARK_EVERY = 900
_C = {}


def yahoo_ohlc(sym):
    """Ημερήσια κεριά ~1 έτους: λίστα (ημερομηνία ΝΥ, open, high, low, close). Cache 10′."""
    c = _C.get(sym)
    if c and time.time() - c[0] < 600:
        return c[1]
    for host in ("query1", "query2"):
        try:
            req = urllib.request.Request(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1y",
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=15) as r:
                res = json.loads(r.read().decode())["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            out = []
            for t, o, h, lo, cl in zip(res.get("timestamp") or [], q["open"], q["high"], q["low"], q["close"]):
                if None in (o, h, lo, cl):
                    continue
                day = datetime.fromtimestamp(t, timezone.utc).astimezone(NY).date().isoformat()
                row = (day, float(o), float(h), float(lo), float(cl))
                if out and out[-1][0] == day:
                    out[-1] = row
                else:
                    out.append(row)
            _C[sym] = (time.time(), out)
            return out
        except Exception:
            time.sleep(1)
    return None


def fetch_all(fn=yahoo_ohlc):
    with ThreadPoolExecutor(max_workers=6) as ex:
        return {t: b for t, b in zip(TICKERS, ex.map(fn, TICKERS)) if b}


def rsi(vals, n=RSI_N):
    """RSI Wilder (ίδιο με pandas ewm(alpha=1/n, adjust=False) του backtest)."""
    up = dn = None
    for a, b in zip(vals, vals[1:]):
        u, w = max(b - a, 0.0), max(a - b, 0.0)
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


def atrp(bars, n=ATR_N):
    """Μέσο True Range n ημερών / κλείσιμο (bars = (day, o, h, l, c))."""
    if len(bars) < n + 1:
        return None
    trs = []
    for prev, b in zip(bars[-n - 1:], bars[-n:]):
        pc = prev[4]
        trs.append(max(b[2] - b[3], abs(b[2] - pc), abs(b[3] - pc)))
    return sum(trs) / n / bars[-1][4]


def signals(data, day):
    """Λίστα (rsi, ticker, όριο αγοράς) για το κλείσιμο της ημέρας `day`, ταξινομημένη (χαμηλότερο RSI πρώτα)."""
    upto = {t: [b for b in bars if b[0] <= day] for t, bars in data.items()}
    upto = {t: b for t, b in upto.items() if b and b[-1][0] == day and len(b) >= ATR_N + 10}
    a = {t: atrp(b) for t, b in upto.items()}
    a = {t: v for t, v in a.items() if v is not None}
    if not a:
        return []
    vals = sorted(a.values())
    n = len(vals)
    out = []
    for t, v in a.items():
        pct = sum(1 for x in vals if x <= v) / n
        if pct < 0.5:
            continue
        r = rsi([b[4] for b in upto[t][-120:]])
        if r is not None and r < RSI_IN:
            out.append((round(r, 2), t, round(upto[t][-1][3] * (1 - ENTRY_BELOW), 4)))
    return sorted(out)


def _bar(data, t, day):
    for b in reversed(data.get(t) or []):
        if b[0] == day:
            return b
        if b[0] < day:
            return None
    return None


def _prev_close(data, t, day):
    for b in reversed(data.get(t) or []):
        if b[0] < day:
            return b[4]
    return None


def _close(st, p, price, reason, now):
    px = price * (1 - SLIP)
    pnl = (px - p["entry"]) * p["shares"]
    st["balance"] += p["cost"] + pnl
    st["positions"].remove(p)
    st["closed"].append({"id": p["id"], "name": p["name"], "entry_time": p["entry_time"], "exit_time": engine.iso(now),
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1),
                         "entry_market": p["entry"], "exit_market": round(px, 4), "pnl": round(pnl, 4),
                         "pnl_pct": round(100 * pnl / p["cost"], 2), "reason": reason})
    engine.log(st, now, f"ΠΩΛΗΣΗ {p['name']} — {reason} — {pnl:+.2f}$")


def process_day(st, data, day, now):
    """Εφαρμόζει μία ολοκληρωμένη μέρα: έξοδοι, γεμίσματα εκκρεμών εντολών, νέα σήματα για αύριο."""
    for p in list(st["positions"]):
        if p.get("entry_day", day) >= day:
            continue
        b, pc = _bar(data, p["name"], day), _prev_close(data, p["name"], day)
        if not b or not pc:
            continue
        lim = pc * (1 + TARGET)
        if b[1] >= lim:
            _close(st, p, b[1], "άνοιγμα πάνω από τον στόχο", now)
        elif b[2] >= lim:
            _close(st, p, lim, "στόχος +1,75% από το χθεσινό κλείσιμο", now)
    eq = majors.equity(st)
    held = {p["name"] for p in st["positions"]}
    for r, t, lim in st.get("pending") or []:
        if t in held or len(st["positions"]) >= SLOTS:
            continue
        b = _bar(data, t, day)
        if not b:
            continue
        px = b[1] if b[1] <= lim else (lim if b[3] <= lim else None)
        if px is None:
            continue
        px *= 1 + SLIP
        cost = min(eq / SLOTS, st["balance"])
        if cost < 1:
            break
        st["balance"] -= cost
        st["positions"].append({"id": st["next_id"], "name": t, "entry": round(px, 4), "shares": cost / px,
                                "cost": round(cost, 4), "entry_time": engine.iso(now), "entry_day": day,
                                "value": round(cost * b[4] / px, 4), "rsi": r})
        st["next_id"] += 1
        held.add(t)
        engine.log(st, now, f"ΑΓΟΡΑ {t} {cost:.2f}$ @ {px:.2f} (limit, RSI3 {r})")
    for p in st["positions"]:
        b = _bar(data, p["name"], day)
        if b:
            p["value"] = round(p["shares"] * b[4], 4)
            p["last_pct"] = round(100 * (b[4] / p["entry"] - 1), 2)
    st["pending"] = [s for s in signals(data, day) if s[1] not in held]
    st["day"] = day


def cycle(st, now=None, fetch_fn=fetch_all):
    now = now or engine.now_utc()
    ny = now.astimezone(NY)
    today = ny.date().isoformat()
    now_s = int(now.timestamp())
    st.setdefault("pending", [])
    after_close = ny.weekday() < 5 and (ny.hour, ny.minute) >= AFTER_CLOSE
    # μέρα προς επεξεργασία: σήμερα μετά το κλείσιμο, αλλιώς η τελευταία ολοκληρωμένη
    # (μετά το κλείσιμο ξαναδοκιμάζει κάθε 30′, π.χ. σε αργία· αλλιώς κάθε 6 ώρες για χαμένη μέρα)
    wait = 1800 if after_close else 6 * 3600
    due = st.get("day") is None or (st["day"] < today and now_s - st.get("last_try", 0) >= wait)
    if due:
        st["last_try"] = now_s
        data = fetch_fn()
        if len(data) < len(TICKERS) // 2:
            raise RuntimeError(f"λίγα ημερήσια κεριά μετοχών από το Yahoo ({len(data)}/{len(TICKERS)})")
        days = sorted({b[0] for bars in data.values() for b in bars})
        done = [d for d in days if d < today or (d == today and after_close)]
        todo = [d for d in done if st.get("day") is None or d > st["day"]]
        if st.get("day") is None:
            todo = todo[-1:]                      # πρώτη εκκίνηση: μόνο σήματα από την τελευταία μέρα
        for d in todo:
            process_day(st, data, d, now)
    elif st["positions"] and now_s - st.get("last_mark", 0) >= MARK_EVERY and ny.weekday() < 5:
        st["last_mark"] = now_s
        for p in st["positions"]:
            b = yahoo_ohlc(p["name"])
            if b:
                p["value"] = round(p["shares"] * b[-1][4], 4)
                p["last_pct"] = round(100 * (b[-1][4] / p["entry"] - 1), 2)
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
