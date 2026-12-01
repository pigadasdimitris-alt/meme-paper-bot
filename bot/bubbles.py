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

RPCS = ["https://api.mainnet-beta.solana.com", "https://solana-rpc.publicnode.com"]
LAST_ERR = {"msg": None}
TOP_N, CLUSTER_PCT, BUSY_SIGS = 15, 25.0, 1000
FUNDER_CACHE = {}   # πορτοφόλι → πηγή (τα ίδια πορτοφόλια εμφανίζονται σε πολλά coins)
SKIP_OWNERS = {"5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1",      # Raydium authority
               "11111111111111111111111111111111"}
PAUSE = 0.35


def rpc(method, params):
    """Κλήση Solana RPC με εναλλακτικούς δημόσιους κόμβους (από το GitHub κάποιες κλήσεις κόβονται με 429/403)."""
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    for i in range(4):
        url = RPCS[i % len(RPCS)]
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json",
                                                               "User-Agent": "meme-paper-bot/1.0 (paper research)"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read())
            time.sleep(PAUSE)
            if "error" in d:
                raise RuntimeError(str(d["error"])[:150])
            return d.get("result")
        except Exception as e:
            LAST_ERR["msg"] = f"{method} @ {url.split('//')[1].split('/')[0]}: {str(e)[:150]}"
            time.sleep(2.0 * (i + 1) if "429" in str(e) else 1.0)
    return None


def rugcheck_holders(mint):
    """Οι μεγαλύτεροι κάτοχοι από το RugCheck (το Solana RPC κόβει αυτή την κλήση από το GitHub):
    [(πορτοφόλι, % της προσφοράς)], χωρίς pools/lockers."""
    from . import data
    rep = data._get(data.RUGCHECK_API.format(mint), retries=2)
    if not isinstance(rep, dict):
        LAST_ERR["msg"] = "rugcheck: χωρίς απάντηση"
        return []
    known = rep.get("knownAccounts") or {}
    skip = {k for k, v in known.items() if isinstance(v, dict) and str(v.get("type", "")).upper() in ("AMM", "LOCKER")}
    def add(v):
        if isinstance(v, str):
            skip.add(v)
        elif isinstance(v, dict):
            for x in v.values():
                if isinstance(x, str):
                    skip.add(x)
    for m in rep.get("markets") or []:
        add(m.get("pubkey"))
        lp = m.get("lp") or {}
        for k in ("baseVault", "quoteVault"):
            add(lp.get(k))
        for k in ("liquidityA", "liquidityB", "liquidityAAccount", "liquidityBAccount"):
            add(m.get(k))
    out = []
    for h in rep.get("topHolders") or []:
        owner = h.get("owner")
        if not owner or owner in skip or h.get("address") in skip:
            continue
        try:
            out.append((owner, float(h.get("pct") or 0)))
        except (TypeError, ValueError):
            continue
    return out[:TOP_N]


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
    tx = call("getTransaction", [sigs[-1]["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}])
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


def analyze(mint, pool=None, call=rpc, holders_fn=None):
    """{'cluster_pct', 'groups':[{'funder','pct','wallets'}], 'holders':[{'w','pct','g'}]} ή None."""
    if holders_fn is None and call is rpc:
        hs, total = [(w, p) for w, p in rugcheck_holders(mint)], 100.0      # p ήδη σε %
    else:
        hs, total = (holders_fn or (lambda m: holders(m, call)))(mint)
    if not hs:
        return None
    skip = set(SKIP_OWNERS) | ({pool} if pool else set())
    hs = [(w, q) for w, q in hs if w not in skip]
    if hs and 100 * hs[0][1] / total > 40:          # ο #1 κάτοχος συνήθως είναι το pool/bonding curve
        hs = hs[1:]
    funders = {}
    for w, _ in hs:
        if w not in FUNDER_CACHE or call is not rpc:
            FUNDER_CACHE[w] = first_funder(w, call)
        funders[w] = FUNDER_CACHE[w]
    if len(FUNDER_CACHE) > 5000:
        FUNDER_CACHE.clear()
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
