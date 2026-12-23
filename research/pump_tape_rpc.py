"""Καταγραφή trades του pump.fun ΑΠΟΥΕΥΘΕΙΑΣ από το Solana (logsSubscribe στο πρόγραμμα pump.fun, δημόσιο RPC, χωρίς κλειδί).
Αποκωδικοποιεί τα events TradeEvent / CreateEvent από τα logs. Έξοδος ίδια με research/pump_tape.py.
Χρήση: python3 research/pump_tape_rpc.py <λεπτά> <αρχείο.jsonl> [wss-url ...]
"""
import asyncio
import base64
import json
import struct
import sys
import time

import websockets

PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
TRADE, CREATE = bytes.fromhex("bddb7fd34ee661ee"), bytes.fromhex("1b72a94ddeeb6376")
ALPH = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
URLS = ["wss://solana-rpc.publicnode.com", "wss://api.mainnet-beta.solana.com"]


def b58(b):
    n = int.from_bytes(b, "big")
    s = ""
    while n:
        n, r = divmod(n, 58)
        s = ALPH[r] + s
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + s


def decode(data):
    if data[:8] == TRADE and len(data) >= 8 + 32 + 8 + 8 + 1 + 32 + 8 + 8 + 8:
        mint = b58(data[8:40])
        sol, tok = struct.unpack("<QQ", data[40:56])
        is_buy = data[56] == 1
        user = b58(data[57:89])
        _ts, vs, vt = struct.unpack("<qQQ", data[89:113])
        return ("b" if is_buy else "s", mint, sol / 1e9, vs / 1e9, vt / 1e6, user[:8], None)
    if data[:8] == CREATE:
        try:
            o = 8
            names = []
            for _ in range(3):
                ln = struct.unpack("<I", data[o:o + 4])[0]
                names.append(data[o + 4:o + 4 + ln].decode("utf8", "ignore"))
                o += 4 + ln
            mint = b58(data[o:o + 32])
            return ("c", mint, 0.0, 30.0, 1.073e9, b58(data[o + 64:o + 96])[:8], names[1])
        except Exception:
            return None
    return None


async def run(url, end, f, n):
    async with websockets.connect(url, max_size=2 ** 23, ping_interval=20) as ws:
        await ws.send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "logsSubscribe",
                                  "params": [{"mentions": [PROGRAM]}, {"commitment": "confirmed"}]}))
        last = time.time()
        started = last
        while time.time() < end:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=15)
            except asyncio.TimeoutError:
                raise RuntimeError("η ροή σταμάτησε 15 δευτ. — επανασύνδεση")
            t = time.time()
            if t - started > 90:
                raise RuntimeError("προληπτική επανασύνδεση")
            m = json.loads(raw)
            if "result" in m and "params" not in m:
                print("subscribe:", str(m)[:200], flush=True)
                continue
            if "error" in m:
                print("ΣΦΑΛΜΑ:", str(m)[:300], flush=True)
                continue
            try:
                v = m["params"]["result"]["value"]
            except Exception:
                continue
            if v.get("err"):
                continue
            for lg in v.get("logs", []):
                if lg.startswith("Program data: "):
                    try:
                        r = decode(base64.b64decode(lg[14:]))
                    except Exception:
                        r = None
                    if r:
                        k, mint, sol, vs, vt, tr, nm = r
                        n[k] += 1
                        f.write(json.dumps([round(t, 3), k, mint, sol, vs, vt, tr, nm]) + "\n")
            if t - last > 30:
                last = t
                f.flush()
                print(int(end - t), "s left", n, flush=True)


async def main(minutes, out, urls):
    end = time.time() + minutes * 60
    f = open(out, "w")
    n = {"c": 0, "b": 0, "s": 0}
    i = 0
    while time.time() < end:
        u = urls[i % len(urls)]
        i += 1
        print("ΣΥΝΔΕΣΗ", u, flush=True)
        try:
            await run(u, end, f, n)
        except Exception as e:
            print("ΑΠΟΤΥΧΙΑ", u, repr(e)[:120], flush=True)
        f.flush()
        await asyncio.sleep(2)
    f.close()
    print("done", n)


if __name__ == "__main__":
    asyncio.run(main(float(sys.argv[1]), sys.argv[2], sys.argv[3:] or URLS))
