"""Ελέγχει ποια δημόσια Solana RPC απαντούν από το GitHub Actions στις κλήσεις του bubble map."""
import json, time, urllib.request
EPS = ["https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com", "https://solana.drpc.org",
       "https://rpc.ankr.com/solana", "https://solana.api.onfinality.io/public"]
MINT = "DezXAZ8z7PnrnRJjz3wXoRgxCa6xjsYB263"  # BONK
def call(ep, m, p):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": m, "params": p}).encode()
    req = urllib.request.Request(ep, data=body, headers={"Content-Type": "application/json", "User-Agent": "meme-paper-bot/1.0"})
    t = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read())
        return {"ms": int(1000 * (time.time() - t)), "ok": "result" in d, "err": str(d.get("error"))[:200] if "error" in d else None}
    except Exception as e:
        return {"ms": int(1000 * (time.time() - t)), "ok": False, "err": str(e)[:200]}
out = {}
for ep in EPS:
    out[ep] = {m: call(ep, m, p) for m, p in [("getTokenLargestAccounts", [MINT]), ("getTokenSupply", [MINT]),
               ("getSignaturesForAddress", ["9WzDXwBbmkg8ZTbNMqUxvQRAyrZzDsGYdLVL9zYtAWWM", {"limit": 5}])]}
print(json.dumps(out, indent=1))
json.dump(out, open("docs/rpc_probe.json", "w"), indent=1)

# Πλήρης δοκιμή bubble map σε 2 πρόσφατα coins του Pump & Dump
import sys; sys.path.insert(0, ".")
from bot import bubbles
st = json.load(open("docs/lab/pump.json"))
mints = [t["mint"] for t in (st.get("closed", []) + st.get("shadow_closed", []))[-6:] if t.get("mint")][-2:]
res = {}
for m in mints:
    t = time.time()
    r = bubbles.analyze(m)
    res[m] = {"sec": round(time.time() - t, 1), "ok": r is not None, "err": bubbles.LAST_ERR.get("msg"),
              "cluster_pct": r and r["cluster_pct"], "groups": r and [(g["pct"], len(g["wallets"])) for g in r["groups"]],
              "holders": r and len(r["holders"])}
print(json.dumps(res, indent=1))
out["analyze"] = res
json.dump(out, open("docs/rpc_probe.json", "w"), indent=1)

# KOL: ζωντανή δοκιμή ανάγνωσης συναλλαγών 3 πορτοφολιών
from bot import kol
st2 = {}
kres = {}
for w, name in list(kol.WALLETS.items())[:3]:
    t = time.time()
    kol.new_txs(st2, w)                                   # warmup
    st2["last_sig"][w] = (bubbles.rpc("getSignaturesForAddress", [w, {"limit": 4}]) or [{}])[-1].get("signature", "x")
    txs = kol.new_txs(st2, w) or []
    kres[name] = {"sec": round(time.time() - t, 1), "txs": len(txs),
                  "deltas": [list(kol.token_deltas(x, w).items())[:2] for x in txs][:3], "err": bubbles.LAST_ERR.get("msg")}
print(json.dumps(kres, indent=1, default=str))
out["kol"] = kres
json.dump(out, open("docs/rpc_probe.json", "w"), indent=1, default=str)
