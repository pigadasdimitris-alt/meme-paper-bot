"""HLP vault του Hyperliquid — παρακολούθηση με εικονικά 100$ (paper).

Το HLP είναι ο market maker του Hyperliquid: κερδίζει από spreads και liquidations (και χάνει σε κακές μέρες).
Κάθε ώρα διαβάζει το συνολικό PnL και την αξία του vault και εφαρμόζει την ίδια % απόδοση στα 100$.
Δεν κάνει trades — δείχνει τι θα έβγαζε η απλή κατάθεση. (Στην πραγματικότητα: 4 μέρες κλείδωμα.)
"""
from . import compress, engine, majors

EPOCH = "2026-11-28-hlp"
VAULT = "0xdfc24b077bc1425ad1dea75bcb6f8158e10df303"


def vault_now():
    d = compress._post({"type": "vaultDetails", "vaultAddress": VAULT})
    if not d:
        return None
    pf = dict(d.get("portfolio") or [])
    at = pf.get("allTime") or {}
    try:
        pnl = float(at["pnlHistory"][-1][1])
        av = float(at["accountValueHistory"][-1][1])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return pnl, av, float(d.get("apr") or 0)


def cycle(st, now=None, vault_fn=vault_now):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    if now_s - st.get("last_check", 0) >= 3600:
        v = vault_fn()
        if v is None:
            raise RuntimeError("δεν ήρθαν στοιχεία του HLP")
        pnl, av, apr = v
        prev = st.get("vault")
        if prev and prev["av"] > 0:
            r = (pnl - prev["pnl"]) / prev["av"]
            if abs(r) < 0.2:                       # προστασία από λάθος δεδομένα
                gain = st["balance"] * r
                st["balance"] += gain
                st["stats"]["hours"] = st["stats"].get("hours", 0) + 1
                if abs(gain) >= 0.05:
                    engine.log(st, now, f"HLP {'+' if gain >= 0 else ''}{gain:.2f}$ την τελευταία ώρα")
        st["vault"] = {"pnl": pnl, "av": av, "apr": round(apr, 4)}
        st["last_check"] = now_s
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
