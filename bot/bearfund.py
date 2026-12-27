"""Short στα coins με το υψηλότερο funding — μόνο σε πτωτική αγορά (paper, 25$).

Backtest 2021–2026 (Binance, 13 coins), ΟΡΙΑΚΗ ιδέα που μπαίνει ΜΟΝΟ κατόπιν αιτήματος του Δημήτρη (27/12/2026):
OOS 2025–26 PF 1,34 (353 trades), αλλά 2021–24 ≈ 0 και max DD −50% σε όλο το διάστημα.
Κάθε μέρα (00:05 UTC), ΜΟΝΟ αν το κλείσιμο του BTC είναι κάτω από τον μέσο 100 ημερών:
- κατατάσσει τα 11 coins του Hyperliquid με το μέσο ωριαίο funding των τελευταίων 3 ημερών
- ανοίγει short στα 3 πρώτα, με 1/7 του κεφαλαίου συνολικά (κλιμακωτή είσοδος)
- κάθε short κρατιέται 7 ημέρες· εισπράττει (ή πληρώνει) το ωριαίο funding. Χωρίς μόχλευση.
"""
from . import compress, engine, majors, tsmom

COINS = compress.COINS
EPOCH = "2026-12-27-bearfund"
START = 25.0
SMA_N, FUND_DAYS, TOPK, HOLD_DAYS, TRANCHES = 100, 3, 3, 7, 7
DAY = 86400


def fund_hist(coin, now_s):
    """Άθροισμα ωριαίου funding των τελευταίων FUND_DAYS ημερών."""
    d = compress._post({"type": "fundingHistory", "coin": coin, "startTime": int((now_s - FUND_DAYS * DAY) * 1000)})
    if not d:
        return None
    return sum(float(x["fundingRate"]) for x in d)


def btc_bearish(bars):
    closes = [c for _, c in bars]
    if len(closes) < SMA_N:
        return None
    return closes[-1] < sum(closes[-SMA_N:]) / SMA_N


def _value(p, px):
    pnl = -(px / p["entry_market"] - 1) * p["notional"]
    exit_fee = p["notional"] * (px / p["entry_market"]) * (compress.FEE + compress.slip(p["coin"]))
    return round(p["notional"] + pnl + p["funding"] - exit_fee, 6)


def cycle(st, now=None, daily_fn=tsmom.hl_daily, ctx_fn=compress.hl_ctx, fund_fn=fund_hist):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    if not st.get("bf_init"):
        st.update({"bf_init": True, "start_balance": START, "balance": START})
    ctx = ctx_fn()
    if not ctx:
        raise RuntimeError("δεν ήρθαν τιμές από το Hyperliquid")
    # αποτίμηση + funding (το short εισπράττει όταν το funding είναι θετικό)
    last_f = st.setdefault("last_funding", now_s)
    hours = (now_s - last_f) // 3600
    for p in st["positions"]:
        px, fr = ctx.get(p["coin"], (None, 0))
        if hours > 0:
            p["funding"] += p["notional"] * fr * hours
            st["stats"]["funding"] = round(st["stats"].get("funding", 0) + p["notional"] * fr * hours, 6)
        if px:
            p["last_price"] = px
            p["value"] = _value(p, px)
            p["last_pct"] = round(100 * (p["value"] / p["cost"] - 1), 2)
    if hours > 0:
        st["last_funding"] = last_f + hours * 3600
    # έξοδος μετά από HOLD_DAYS
    for p in list(st["positions"]):
        if now_s - p["opened_s"] >= HOLD_DAYS * DAY:
            st["positions"].remove(p)
            st["balance"] += p["value"]
            st["closed"].append({"id": p["id"], "name": p["coin"] + " short", "entry_time": p["entry_time"],
                                 "exit_time": engine.iso(now), "pnl": round(p["value"] - p["cost"], 4),
                                 "pnl_pct": round(100 * (p["value"] / p["cost"] - 1), 2),
                                 "funding": round(p["funding"], 4), "reason": "7 ημέρες"})
            engine.log(st, now, f"ΚΛΕΙΣΙΜΟ short {p['coin']} — {p['value'] - p['cost']:+.2f}$ (funding {p['funding']:+.3f}$)")
    # νέα είσοδος μία φορά την ημέρα
    day = now_s // DAY
    if st.get("last_entry_day") != day and now_s % DAY >= 300:
        bars = daily_fn("BTC", now_s - now_s % DAY)
        if not bars:
            raise RuntimeError("δεν ήρθαν ημερήσια κεριά BTC")
        bear = btc_bearish(bars)
        st["last_entry_day"] = day
        st["regime"] = "πτωτική" if bear else ("ανοδική" if bear is False else "άγνωστη")
        if bear:
            sc = {}
            for c in COINS:
                f = fund_fn(c, now_s)
                if f is not None and c in ctx:
                    sc[c] = f
            if len(sc) < 6:
                raise RuntimeError("λίγα δεδομένα funding από το Hyperliquid")
            pick = sorted(sc, key=lambda c: -sc[c])[:TOPK]
            total = min(majors.equity(st) / TRANCHES, st["balance"] / (1 + compress.FEE + 0.001))
            if total >= 0.30:
                for c in pick:
                    n = total / len(pick)
                    px = ctx[c][0]
                    fee = n * (compress.FEE + compress.slip(c))
                    st["balance"] -= n + fee
                    p = {"id": st["next_id"], "coin": c, "name": c + " short", "notional": n, "cost": n + fee,
                         "entry_market": px, "entry_time": engine.iso(now), "opened_s": now_s, "last_price": px,
                         "funding": 0.0, "funding_signal": round(sc[c], 6), "last_pct": 0.0, "peak_pct": 0.0,
                         "stop_pct": -100.0, "pool": c, "mint": c}
                    p["value"] = _value(p, px)
                    st["next_id"] += 1
                    st["positions"].append(p)
                    engine.log(st, now, f"SHORT {c} {n:.2f}$ @ {px:g} — υψηλό funding, πτωτική αγορά")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
