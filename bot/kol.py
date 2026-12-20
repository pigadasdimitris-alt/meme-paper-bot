"""KOL πορτοφόλια (paper, 100$): ακολουθούμε on-chain τις αγορές των πιο κερδοφόρων traders των meme coins.

Ιδέα (TikTok @leens_crypto, 5/12/2026): «κανένα coin δεν ανεβαίνει χωρίς τα μεγάλα πορτοφόλια». Δεν περιμένουμε
το call· βλέπουμε τη συναλλαγή τους στο Solana και αγοράζουμε αμέσως μετά (με ρεαλιστική καθυστέρηση ~1–2′).
- Κάθε ~90″ ελέγχει τις νέες συναλλαγές των πορτοφολιών της λίστας (kolscan.io leaderboard, 5/12/2026).
- Νέα ΑΓΟΡΑ token (όχι SOL/USDC/USDT) με pool ρευστότητας ≥ 5.000$ → αγορά 10$ στην τρέχουσα τιμή + 4% slippage.
- Έξοδος: ο KOL πουλά ≥ 50% της θέσης του · +100% · −40% · κλείδωμα (αν πιάσει +50%, όχι κάτω από +10%) · 12 ώρες.
- Καταγράφει πόσοι KOLs αγόρασαν το ίδιο coin (σύγκλιση) και στατιστικά ανά KOL.
"""
from . import bubbles, calls, engine, majors

EPOCH = "2026-12-05-kol"
WALLETS = {
    "5YRgrP3mjGzrzirYYN5HAQH19cTYREYwGxW6XRJQUzij": "slingoor",
    "ApRnQN2HkbCn7W2WWiT2FEKvuKJp9LugRyAE1a9Hdz1": "S",
    "88e2kBDJoN7eQCBj2sxT15etUZ3jPNzD4ijCs1TNySWJ": "yeekidd",
    "5hAgYC8TJCcEZV7LTXAzkTrm7YL29YXyQQJPCNrG84zM": "Schoen",
    "BAr5csYtpWoNpwhUjixX7ZPHXkUciFZzjBp9uNxZXJPh": "Jack Duval",
    "6HJetMbdHBuk3mLUainxAPpBpWzDgYbHGTS2TqDAUSX2": "LJC",
    "AuPp4YTMTyqxYXQnHc5KUc6pUuCSsHQpBJhgnD45yqrf": "Dani",
    "4vw54BmAogeRV3vPKWyFet5yf8DTLcREzdSzx4rw9Ud9": "decu",
    "78N177fzNJpp8pG49xDv1efYcTMSzo9tPTKEA9mAVkh2": "Sheep",
    "FqojC24nUn3x6oMQC2ypBHmtH7rFAnKS6DvwsJoCMaiv": "CoCo",
    "7QBQLNXfCHNhuCsvzBWH3kMMh6NAiKyZSfb1NYjfVXNi": "Emmyk",
    "BnfiHRDpHQ5yQevvwnzTmxtaB1Ek276fV5oTY9bi71EA": "MAMBA",
    "387FRwow6MKDhSwuMULhKjqeXuxoBY4BbbaSntdk9LaH": "Shawty",
    "FAicXNV5FVqtfbpn4Zccs71XcfGeyxBSGbqLDyDJZjke": "radiance",
    "71PCu3E4JP5RDBoY6wJteqzxkKNXLyE1byg5BTAL9UtQ": "Ramset",
    "CXnf4Tt7qFz3KZNwn3Yve5MKaRyxGoAy2eDX3QT8e99m": "trav",
    "2net6etAtTe3Rbq2gKECmQwnzcKVXRaLcHy2Zy1iCiWz": "rambo",
    "CAPn1yH4oSywsxGU456jfgTrSSUidf9jgeAnHceNUJdw": "cap",
    "EqiFgyNw6kgrmYstWyrP8VjKhka7XEmKTZzHSmwpr1Zb": "ban",
    # 20/12/2026: ζητήθηκε από τον Δημήτρη (pump.fun trader Kimchi, 112K ακόλουθοι)· η διεύθυνση βγήκε από το avatar του προφίλ, ΔΕΝ είναι επιβεβαιωμένη
    "Gs5FHwYLrDBmCmiv5VhBLCvyiBmBYfcPedZDqR88GYeX": "kimchi",
}
QUOTE = {"So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",
         "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"}
SIZE, MAX_OPEN, SLIP = 10.0, 10, 0.04
TP, SL, MAX_H, LOCK_AT, LOCK_FLOOR = 1.00, -0.40, 12, 0.50, 0.10
MIN_LIQ, POLL, MAX_TX_PER_WALLET = 5000.0, 90, 8
KOL_SOLD = 0.50


def token_deltas(tx, wallet):
    """{mint: (πριν, μετά)} για τα tokens του πορτοφολιού σε μια συναλλαγή."""
    meta = (tx or {}).get("meta") or {}
    if meta.get("err"):
        return {}
    pre, post = {}, {}
    for side, out in (("preTokenBalances", pre), ("postTokenBalances", post)):
        for b in meta.get(side) or []:
            if b.get("owner") != wallet:
                continue
            try:
                out[b["mint"]] = out.get(b["mint"], 0.0) + float((b.get("uiTokenAmount") or {}).get("uiAmount") or 0)
            except (KeyError, TypeError, ValueError):
                continue
    return {m: (pre.get(m, 0.0), post.get(m, 0.0)) for m in set(pre) | set(post) if m not in QUOTE}


def sol_change(tx, wallet):
    """Αλλαγή SOL του πορτοφολιού στη συναλλαγή (αρνητικό = πλήρωσε)."""
    meta = (tx or {}).get("meta") or {}
    keys = (((tx or {}).get("transaction") or {}).get("message") or {}).get("accountKeys") or []
    for i, k in enumerate(keys):
        pk = k.get("pubkey") if isinstance(k, dict) else k
        if pk == wallet:
            try:
                return (meta["postBalances"][i] - meta["preBalances"][i]) / 1e9
            except (KeyError, IndexError, TypeError):
                return 0.0
    return 0.0


MIN_SOL_BUY = 0.05      # κάτω από αυτό = airdrop/spam, όχι αγορά


def new_txs(st, wallet, call=bubbles.rpc):
    """Οι νέες (μετά την τελευταία που είδαμε) επιτυχημένες συναλλαγές, παλαιότερη πρώτη."""
    seen = st.setdefault("last_sig", {})
    sigs = call("getSignaturesForAddress", [wallet, {"limit": 20}]) or []
    if not sigs:
        return None
    if wallet not in seen:                      # πρώτη φορά: μόνο σημάδι, όχι αγορές από το παρελθόν
        seen[wallet] = sigs[0]["signature"]
        return []
    out = []
    for s in sigs:
        if s["signature"] == seen[wallet]:
            break
        if not s.get("err"):
            out.append(s)
    seen[wallet] = sigs[0]["signature"]
    txs = []
    for s in reversed(out[:MAX_TX_PER_WALLET]):
        tx = call("getTransaction", [s["signature"], {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 1}])
        if tx:
            txs.append(tx)
    return txs


def _close(st, p, px, now, reason):
    pnl = (px * (1 - SLIP) / p["entry"] - 1) * p["notional"]
    st["balance"] += pnl
    st["positions"].remove(p)
    k = st.setdefault("kols", {}).setdefault(p["kol"], {})
    k["trades"] = k.get("trades", 0) + 1
    k["wins"] = k.get("wins", 0) + (pnl > 0)
    k["pnl"] = round(k.get("pnl", 0) + pnl, 4)
    st["closed"].append({"id": p["id"], "name": p["name"], "mint": p["mint"], "kol": p["kol"], "kols": p.get("kols", 1),
                         "entry_time": p["entry_time"], "exit_time": engine.iso(now), "entry_market": p["entry_market"],
                         "exit_market": px, "pnl": round(pnl, 4), "pnl_pct": round(100 * pnl / p["notional"], 2),
                         "peak_pct": p["peak_pct"], "low_pct": p["low_pct"], "reason": reason,
                         "hold_min": round((now - engine.parse_time(p["entry_time"])).total_seconds() / 60, 1)})
    engine.log(st, now, f"ΚΛΕΙΣΙΜΟ {p['name']} [{p['kol']}] — {reason} — {pnl:+.2f}$")


JUMP_MAX = 20.0          # τιμή που πήδηξε > 20× από την προηγούμενη μέτρηση = λάθος δεδομένων, όχι κέρδος


def fix_bad_trades(st):
    """Μία φορά: ακυρώνει trades που έκλεισαν σε ψεύτικη τιμή (π.χ. wXMR 5/12: 257$ → 2,4 εκ.$)."""
    for t in st.get("closed", []):
        if t.get("pnl", 0) > 100 and not t.get("voided"):
            st["balance"] -= t["pnl"]
            k = st.setdefault("kols", {}).get(t.get("kol"), {})
            if k:
                k["pnl"] = round(k.get("pnl", 0) - t["pnl"], 4)
                k["wins"] = max(0, k.get("wins", 0) - 1)
            t.update({"voided": True, "pnl_bad": t["pnl"], "pnl": 0.0, "pnl_pct": 0.0, "reason": "ακυρώθηκε: λάθος τιμής"})


def cycle(st, now=None, call=bubbles.rpc, price_fn=calls.ds_tokens, wallets=None):
    now = now or engine.now_utc()
    now_s = int(now.timestamp())
    fix_bad_trades(st)
    wallets = wallets or WALLETS
    if now_s - st.get("last_poll", 0) >= POLL:
        st["last_poll"] = now_s
        buys, sells, ok = [], [], 0
        for w, name in wallets.items():
            txs = new_txs(st, w, call)
            if txs is None:
                continue
            ok += 1
            for tx in txs:
                spent = -sol_change(tx, w)
                for mint, (a, b) in token_deltas(tx, w).items():
                    if b > a * 1.01 and spent >= MIN_SOL_BUY:
                        buys.append((name, mint))
                        st["stats"]["kol_buys"] = st["stats"].get("kol_buys", 0) + 1
                    elif a > 0 and (a - b) / a >= KOL_SOLD:
                        sells.append((name, mint))
        if ok == 0:
            st["stats"]["rpc_fail"] = st["stats"].get("rpc_fail", 0) + 1
            st["stats"]["rpc_err"] = bubbles.LAST_ERR.get("msg")
            if st["stats"]["rpc_fail"] % 20 == 0:
                raise RuntimeError("δεν απάντησε το Solana RPC για κανένα πορτοφόλι KOL")
        recent = st.setdefault("bought", {})
        for name, mint in sells:                                    # ο KOL βγήκε → βγαίνουμε κι εμείς
            for p in list(st["positions"]):
                if p["mint"] == mint and p["kol"] == name:
                    q = price_fn([mint]).get(mint)
                    _close(st, p, q[0] if q else p["entry_market"] * 0.5, now, f"πούλησε ο {name}")
        hits = {}
        for name, mint in buys:
            hits.setdefault(mint, []).append(name)
            x = st.setdefault("kol_buys", {}).setdefault(mint, {"kols": [], "first": engine.iso(now)})
            if name not in x["kols"]:
                x["kols"].append(name)
        if hits:
            info = price_fn(list(hits))
            for mint, names in hits.items():
                for p in st["positions"]:
                    if p["mint"] == mint:
                        p["kols"] = len(st["kol_buys"][mint]["kols"])
                q = info.get(mint)
                if not q or q[1] < MIN_LIQ or now_s - recent.get(mint, 0) < 24 * 3600:
                    continue
                if len(st["positions"]) >= MAX_OPEN:
                    st["stats"]["skipped_full"] = st["stats"].get("skipped_full", 0) + 1
                    continue
                price, liq, sym = q
                recent[mint] = now_s
                st["positions"].append({"id": st["next_id"], "mint": mint, "name": sym, "kol": names[0],
                                        "kols": len(st["kol_buys"][mint]["kols"]), "entry_market": price,
                                        "entry": price * (1 + SLIP), "notional": SIZE, "entry_time": engine.iso(now),
                                        "entry_ts": now_s, "peak_pct": 0.0, "low_pct": 0.0, "value": 0.0})
                st["next_id"] += 1
                engine.log(st, now, f"ΑΓΟΡΑ {sym} — αγόρασε ο {names[0]} @ {price:.6g}, ρευστ. {liq:,.0f}$")
        for d in (recent,):
            for k in [k for k, v in d.items() if now_s - v > 3 * 86400]:
                del d[k]
        kb = st.get("kol_buys", {})
        if len(kb) > 400:
            for k in sorted(kb, key=lambda k: kb[k]["first"])[:len(kb) - 400]:
                del kb[k]
    if st["positions"]:
        px = price_fn([p["mint"] for p in st["positions"]])
        for p in list(st["positions"]):
            q = px.get(p["mint"])
            if q is None:
                p["missing"] = p.get("missing", 0) + 1
                if p["missing"] >= 30:
                    _close(st, p, p["entry_market"] * 0.05, now, "χάθηκε η τιμή (rug;)")
                continue
            price, liq, _ = q
            prev = p.get("last_px") or p["entry_market"]
            if price > prev * JUMP_MAX or price < prev / JUMP_MAX:        # ψεύτικη τιμή: αγνόησε αυτή τη μέτρηση
                p["bad_ticks"] = p.get("bad_ticks", 0) + 1
                if p["bad_ticks"] < 10:
                    continue
            p["bad_ticks"] = 0
            p["last_px"] = price
            p["missing"] = 0
            move = price / p["entry_market"] - 1
            p["peak_pct"] = round(max(p["peak_pct"], 100 * move), 1)
            p["low_pct"] = round(min(p["low_pct"], 100 * move), 1)
            p["last_pct"] = round(100 * move, 2)
            p["value"] = round((price * (1 - SLIP) / p["entry"] - 1) * p["notional"], 4)
            if liq < 500:
                _close(st, p, price * 0.5, now, "rug (έφυγε η ρευστότητα)")
            elif move >= TP:
                _close(st, p, price, now, "TP +100%")
            elif p["peak_pct"] >= 100 * LOCK_AT and move <= LOCK_FLOOR:
                _close(st, p, price, now, f"κλείδωμα κέρδους (κορυφή +{p['peak_pct']:.0f}%)")
            elif move <= SL:
                _close(st, p, price, now, "SL −40%")
            elif now_s - p["entry_ts"] >= MAX_H * 3600:
                _close(st, p, price, now, f"{MAX_H} ώρες")
    st["stats"]["scans"] = st["stats"].get("scans", 0) + 1
    majors.snap(st, now)
