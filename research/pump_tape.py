"""Καταγράφει τη ροή trades του pump.fun (PumpPortal websocket, δωρεάν) για δοκιμή scalping πολύ μικρών trades.
Γράφει JSONL: κάθε γραμμή [t_λήψης, είδος(c/b/s), mint, sol, vsol, vtok, trader8, name]
Χρήση: python3 research/pump_tape.py <λεπτά> <αρχείο.jsonl>
"""
import asyncio
import json
import sys
import time

import websockets

URL = "wss://pumpportal.fun/api/data"
WATCH_S = 900          # ακολουθούμε κάθε νέο coin 15 λεπτά
MAX_ACTIVE = 400


async def main(minutes, out):
    end = time.time() + minutes * 60
    f = open(out, "w")
    active = {}          # mint -> ώρα λήξης παρακολούθησης
    n = {"c": 0, "b": 0, "s": 0}
    async with websockets.connect(URL, max_size=2 ** 22, ping_interval=20) as ws:
        await ws.send(json.dumps({"method": "subscribeNewToken"}))
        last_clean = time.time()
        while time.time() < end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=30)
            except asyncio.TimeoutError:
                continue
            t = time.time()
            try:
                m = json.loads(raw)
            except Exception:
                continue
            tx, mint = m.get("txType"), m.get("mint")
            if not mint or tx not in ("create", "buy", "sell"):
                if n.get("other", 0) < 25:
                    print("ΑΛΛΟ ΜΗΝΥΜΑ:", str(raw)[:300], flush=True)
                n["other"] = n.get("other", 0) + 1
                continue
            k = {"create": "c", "buy": "b", "sell": "s"}[tx]
            n[k] += 1
            f.write(json.dumps([round(t, 3), k, mint, m.get("solAmount"), m.get("vSolInBondingCurve"),
                                m.get("vTokensInBondingCurve"), (m.get("traderPublicKey") or "")[:8],
                                (m.get("symbol") or "") if k == "c" else None]) + "\n")
            if k == "c" and len(active) < MAX_ACTIVE:
                active[mint] = t + WATCH_S
                await ws.send(json.dumps({"method": "subscribeTokenTrade", "keys": [mint]}))
            if t - last_clean > 30:
                last_clean = t
                old = [x for x, e in active.items() if e < t]
                if old:
                    await ws.send(json.dumps({"method": "unsubscribeTokenTrade", "keys": old}))
                    for x in old:
                        del active[x]
                f.flush()
                print(int(end - t), "s left", n, "active", len(active), flush=True)
    f.close()
    print("done", n)


if __name__ == "__main__":
    asyncio.run(main(float(sys.argv[1]), sys.argv[2]))
