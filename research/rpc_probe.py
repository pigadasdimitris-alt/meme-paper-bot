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
