"""Bubble map — συνδεδεμένα πορτοφόλια (ασπίδα κατά rugs).

Για ένα Solana token: οι 20 μεγαλύτεροι κάτοχοι (εκτός από το pool), και για καθέναν από πού ήρθαν τα
ΠΡΩΤΑ του SOL (η πρώτη συναλλαγή του πορτοφολιού). Κάτοχοι με κοινή πηγή = μία «ομάδα» (πιθανότατα ένας
άνθρωπος με πολλά πορτοφόλια). Αν η μεγαλύτερη ομάδα κρατά ≥ CLUSTER_PCT της προσφοράς → σημάδι.
Πηγές που χρηματοδοτούν τεράστιο αριθμό πορτοφολιών (π.χ. ανταλλακτήρια) αγνοούνται.
Μόνο ανάγνωση δημόσιων δεδομένων (Solana RPC). Χρήση: μόνο για αποφυγή στημένων coins.
"""
import json
import time
import urllib.request

RPC = "https://api.mainnet-beta.solana.com"
TOP_N, CLUSTER_PCT, BUSY_SIGS = 20, 25.0, 1000
SKIP_OWNERS = {"5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1",      # Raydium authority
               "11111111111111111111111111111111"}
PAUSE = 0.12


def rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(RPC, data=body, headers={"Content-Type": "application/json",
                                                          "User-Agent": "meme-paper-bot/1.0 (paper research)"})
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read())
            time.sleep(PAUSE)
            if "error" in d:
                raise RuntimeError(d["error"])
            return d.get("result")
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None


def holders(mint, call=rpc):
    """[(πορτοφόλι, ποσότητα)] των μεγαλύτερων κατόχων και η συνολική προσφορά."""
    big = (call("getTokenLargestAccounts", [mint]) or {}).get("value") or []
    sup = (call("getTokenSupply", [mint]) or {}).get("value") or {}
    total = float(sup.get("uiAmount") or 0)
    if not big or total <= 0:
        return [], 0.0
    accs = [b["address"] for b in big[:TOP_N]]
    info = (call("getMultipleAccounts", [accs, {"encoding": "jsonParsed"}]) or {}).get("value") or []
    out = []
    for b, a in zip(big[:TOP_N], info):
        try:
            owner = a["data"]["parsed"]["info"]["owner"]
        except (TypeError, KeyError):
            continue
        out.append((owner, float(b.get("uiAmount") or 0)))
    return out, total


def first_funder(wallet, call=rpc):
    """Ποιος έστειλε τα πρώτα SOL στο πορτοφόλι (ή None)."""
    sigs = call("getSignaturesForAddress", [wallet, {"limit": 1000}]) or []
    if not sigs or len(sigs) >= BUSY_SIGS:      # πολύ «παλιό»/πολυάσχολο πορτοφόλι: δεν φτάνουμε στην αρχή
        return None
    tx = call("getTransaction", [sigs[-1]["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}])
    if not tx:
        return None
    msg = (tx.get("transaction") or {}).get("message") or {}
    ins = list(msg.get("instructions") or [])
    for inner in (tx.get("meta") or {}).get("innerInstructions") or []:
        ins += inner.get("instructions") or []
    for i in ins:
        p = i.get("parsed") if isinstance(i, dict) else None
        if isinstance(p, dict) and p.get("type") in ("transfer", "transferWithSeed", "createAccount"):
            inf = p.get("info") or {}
            dst = inf.get("destination") or inf.get("newAccount")
            src = inf.get("source")
            if dst == wallet and src and src != wallet:
                return src
    keys = msg.get("accountKeys") or []
    payer = keys[0].get("pubkey") if keys and isinstance(keys[0], dict) else (keys[0] if keys else None)
    return payer if payer and payer != wallet else None


def is_busy(wallet, call=rpc):
    """Πηγή που έχει κάνει ≥ BUSY_SIGS συναλλαγές → μάλλον ανταλλακτήριο/υπηρεσία, όχι ένας άνθρωπος."""
    s = call("getSignaturesForAddress", [wallet, {"limit": BUSY_SIGS}]) or []
    return len(s) >= BUSY_SIGS


def analyze(mint, pool=None, call=rpc):
    """{'cluster_pct', 'groups':[{'funder','pct','wallets'}], 'holders':[{'w','pct','g'}]} ή None."""
    hs, total = holders(mint, call)
    if not hs:
        return None
    skip = set(SKIP_OWNERS) | ({pool} if pool else set())
    hs = [(w, q) for w, q in hs if w not in skip]
    if hs and 100 * hs[0][1] / total > 40:          # ο #1 κάτοχος συνήθως είναι το pool/bonding curve
        hs = hs[1:]
    funders = {w: first_funder(w, call) for w, _ in hs}
    by = {}
    for w, f in funders.items():
        if f:
            by.setdefault(f, []).append(w)
    holder_set = {w for w, _ in hs}
    for w, f in funders.items():                      # ο ίδιος ο χρηματοδότης είναι κάτοχος → ίδια ομάδα
        if f in holder_set and f in by:
            by[f].append(f)
    groups = []
    amt = dict(hs)
    for f, ws in by.items():
        ws = sorted(set(ws))
        if len(ws) < 2 or is_busy(f, call):
            continue
        pct = 100 * sum(amt.get(w, 0) for w in ws) / total
        groups.append({"funder": f, "pct": round(pct, 2), "wallets": ws})
    groups.sort(key=lambda g: -g["pct"])
    gid = {w: i for i, g in enumerate(groups) for w in g["wallets"]}
    return {"cluster_pct": groups[0]["pct"] if groups else 0.0,
            "groups": groups[:6],
            "holders": [{"w": w, "pct": round(100 * q / total, 2), "g": gid.get(w)} for w, q in hs]}
