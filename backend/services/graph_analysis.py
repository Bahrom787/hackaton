"""Graph analysis of the payment network with NetworkX.

* ego_network: neighbourhood of a client / merchant for the Network page (bounded size).
* fraud_rings: connected groups formed by high-risk edges (mule hubs, scam shops with many victims).
"""
from __future__ import annotations
import networkx as nx
import numpy as np
import pandas as pd


def _edges(res: pd.DataFrame) -> pd.DataFrame:
    e = res[["client_id", "cp", "type", "amount", "risk_score", "is_fraud", "transaction_id"]]
    g = e.groupby(["client_id", "cp", "type"], observed=True).agg(
        n=("amount", "size"), amount=("amount", "sum"), max_risk=("risk_score", "max"),
        fraud=("is_fraud", "sum"), last_tx=("transaction_id", "last")).reset_index()
    return g


def ego_network(res: pd.DataFrame, node: str, depth: int = 1, min_risk: float = 0.0, max_nodes: int = 150) -> dict:
    """Builds the neighbourhood of `node` (client or merchant) up to `depth` hops.
    Edges are aggregated client->counterparty flows; the biggest-risk edges are kept first."""
    node = str(node).strip()
    mask = (res["client_id"] == node) | (res["cp"] == node)
    sub = res[mask]
    if sub.empty:
        return {"nodes": [], "edges": [], "center": node, "found": False}
    frontier = {node}
    seen = {node}
    parts = [sub]
    for _ in range(max(0, depth - 1)):
        nb = set(sub["client_id"]).union(sub["cp"]) - seen
        nb = list(nb)[:60]
        if not nb:
            break
        seen.update(nb)
        sub = res[res["client_id"].isin(nb) | res["cp"].isin(nb)]
        sub = sub[sub["risk_score"] >= max(min_risk, 0)]
        parts.append(sub.nlargest(400, "risk_score"))
    allsub = pd.concat(parts).drop_duplicates("transaction_id")
    if min_risk > 0:
        allsub = allsub[(allsub["risk_score"] >= min_risk) | (allsub["client_id"] == node) | (allsub["cp"] == node)]
    edges = _edges(allsub).sort_values("max_risk", ascending=False)

    G = nx.DiGraph()
    for r in edges.itertuples():
        if G.number_of_nodes() >= max_nodes and not (G.has_node(r.client_id) and G.has_node(r.cp)):
            continue
        G.add_edge(r.client_id, r.cp, n=int(r.n), amount=float(r.amount), max_risk=float(r.max_risk),
                   fraud=int(r.fraud), type=r.type, last_tx=r.last_tx)
    nodes = []
    pr = nx.pagerank(G, weight="amount") if G.number_of_edges() else {}
    for n in G.nodes:
        kind = "merchant" if str(n).startswith("M") else "client"
        risks = [d["max_risk"] for _, _, d in G.in_edges(n, data=True)] + [d["max_risk"] for _, _, d in G.out_edges(n, data=True)]
        fr = sum(d["fraud"] for _, _, d in G.in_edges(n, data=True)) + sum(d["fraud"] for _, _, d in G.out_edges(n, data=True))
        nodes.append({"id": n, "kind": kind, "center": n == node, "degree": G.degree(n), "max_risk": round(max(risks or [0]), 1),
                      "fraud_edges": int(fr), "pagerank": round(pr.get(n, 0), 4)})
    links = [{"source": u, "target": v, **{k: (round(x, 1) if isinstance(x, float) else x) for k, x in d.items()}}
             for u, v, d in G.edges(data=True)]
    return {"nodes": nodes, "edges": links, "center": node, "found": True,
            "stats": {"nodes": G.number_of_nodes(), "edges": G.number_of_edges(),
                      "weak_components": nx.number_weakly_connected_components(G) if G.number_of_nodes() else 0}}


def fraud_rings(res: pd.DataFrame, min_size: int = 4, top: int = 30) -> list[dict]:
    """Connected components of the graph built only from suspicious operations.
    Large components = one counterparty collecting money from many victims (mule / scam shop)."""
    hot = res[res["is_fraud"] == 1]
    if hot.empty:
        return []
    # популярные узлы (крупные магазины, «хабы») с малой долей подозрительных клиентов не связывают группы
    all_cl = res.groupby("cp")["client_id"].nunique()
    hot_cl = hot.groupby("cp")["client_id"].nunique()
    share = (hot_cl / all_cl.reindex(hot_cl.index)).fillna(0)
    keep = share[(all_cl.reindex(share.index) <= 40) | (share >= 0.25)].index
    hot = hot[hot["cp"].isin(keep)]
    G = nx.Graph()
    for r in _edges(hot).itertuples():
        G.add_edge(r.client_id, r.cp, amount=float(r.amount), n=int(r.n))
    rings = []
    # «звёзды»: узлы, к которым сходится много подозрительных операций разных клиентов — показываем отдельно,
    # и не даём им склеивать независимые эпизоды в одну гигантскую компоненту
    stars = [n for n, d in G.degree if d > 25]
    for hub in stars:
        nb = list(G.neighbors(hub))
        amount = sum(G[hub][v]["amount"] for v in nb)
        n_tx = sum(G[hub][v]["n"] for v in nb)
        rings.append({"hub": hub, "hub_kind": "merchant" if str(hub).startswith("M") else "client", "hub_degree": len(nb),
                      "size": len(nb) + 1, "clients": sum(1 for x in nb if str(x).startswith("C")),
                      "merchants": sum(1 for x in nb if str(x).startswith("M")), "tx": int(n_tx), "amount": float(amount),
                      "density": 0.0, "pattern": "star"})
    G.remove_nodes_from(stars)
    for comp in nx.connected_components(G):
        if len(comp) < min_size:
            continue
        H = G.subgraph(comp)
        hub, deg = max(H.degree, key=lambda x: x[1])
        amount = sum(d["amount"] for _, _, d in H.edges(data=True))
        n_tx = sum(d["n"] for _, _, d in H.edges(data=True))
        rings.append({"hub": hub, "hub_kind": "merchant" if str(hub).startswith("M") else "client", "hub_degree": int(deg),
                      "size": len(comp), "clients": sum(1 for x in comp if str(x).startswith("C")),
                      "merchants": sum(1 for x in comp if str(x).startswith("M")), "tx": int(n_tx), "amount": float(amount),
                      "density": round(nx.density(H), 4), "pattern": "group"})
    rings.sort(key=lambda r: (-r["hub_degree"], -r["amount"]))
    st = [r for r in rings if r["pattern"] == "star"][:15]
    gr = [r for r in rings if r["pattern"] == "group"][:top]
    return st + gr


def counterparty_summary(res: pd.DataFrame, cp: str) -> dict:
    d = res[res["cp"] == cp]
    return {"incoming_tx": int(len(d)), "senders": int(d["client_id"].nunique()), "fraud_tx": int(d["is_fraud"].sum()),
            "volume": float(d["amount"].sum()), "mean_risk": float(d["risk_score"].mean()) if len(d) else 0.0}


HOT = 50.0  # внутренний порог «явно подозрительной» операции для поиска дропов (не зависит от настроек интерфейса)


def laundering_network(df: pd.DataFrame, hot: np.ndarray, max_rounds: int = 12, seed_k: int = 3,
                       seed_share: float = 0.4, net_share: float = 0.5) -> dict:
    """Сеть вывода денег: жертва → «дроп» → «сборщик» → подставной магазин / конечный счёт.

    Строится только по структуре переводов, без идентификаторов:
    1. опорные дропы — получатели, которым ≥ 3 разных клиентов сделали явно подозрительные переводы
       и таких переводов ≥ 40% от всех входящих (популярные получатели так отсекаются);
    2. сборщики — счета, получающие переводы от ≥ 2 счетов сети, причём ≥ 50% их входящих идёт из сети;
    3. новые дропы — счета с небольшой собственной активностью, которые сами получают переводы и
       ≥ 50% своих исходящих переводов отправляют сборщикам (так находятся дропы с одной жертвой
       и «незаметные» переводы обычных сумм);
    4. шаги 2–3 повторяются до сходимости;
    5. подставные магазины — ≥ 50% платежей от счетов сети, плательщиков из сети ≥ 3.

    Возвращает множества счетов и массивы-маски по строкам df: victim (перевод жертвы дропу) и
    launder (движение денег внутри сети и платежи в подставные магазины)."""
    snd = df["client_id"].astype(str).values
    rcv = df["cp"].astype(str).values
    isp = df["is_p2p"].values == 1
    p = pd.DataFrame({"s": snd[isp], "r": rcv[isp], "hot": np.asarray(hot)[isp]})
    empty = {"mules": set(), "collectors": set(), "shells": set(), "seed": set(),
             "victim": np.zeros(len(df), bool), "launder": np.zeros(len(df), bool)}
    if p.empty:
        return empty
    tot_in = p.groupby("r").size()
    out_tot = p.groupby("s").size()
    own_cnt = pd.Series(snd).value_counts()
    fl = p[p["hot"]].groupby("r").agg(n=("s", "size"), k=("s", "nunique"))
    seed = set(fl[(fl["k"] >= seed_k) & (fl["n"] / tot_in.reindex(fl.index) >= seed_share)].index)
    if not seed:
        return empty
    mules, coll = set(seed), set()
    for _ in range(max_rounds):
        net = mules | coll
        fn = p[p["s"].isin(net)]
        k = fn.groupby("r")["s"].nunique()
        c = fn.groupby("r").size()
        new_coll = set(k[(k >= 2) & (c / tot_in.reindex(c.index) >= net_share)].index) - mules
        tc = p[p["r"].isin(coll | new_coll)].groupby("s").size()
        share = tc / out_tot.reindex(tc.index)
        cand = set(share[share >= net_share].index) - coll - new_coll
        new_mules = {a for a in cand if a in tot_in.index and own_cnt.get(a, 0) <= 60}
        if new_coll <= coll and new_mules <= mules:
            break
        coll |= new_coll
        mules |= new_mules
    net = mules | coll
    pay = pd.DataFrame({"s": snd[~isp], "r": rcv[~isp]})
    ptot = pay.groupby("r").size()
    pn = pay[pay["s"].isin(net)].groupby("r").agg(n=("s", "size"), k=("s", "nunique"))
    shells = set(pn[(pn["k"] >= 3) & (pn["n"] / ptot.reindex(pn.index) >= net_share)].index)
    s_net = pd.Series(snd).isin(net).values
    r_mule = pd.Series(rcv).isin(mules).values
    r_net = pd.Series(rcv).isin(net).values
    victim = isp & r_mule & ~s_net
    launder = (isp & s_net & r_net) | (~isp & pd.Series(rcv).isin(shells).values)
    return {"mules": mules, "collectors": coll, "shells": shells, "seed": seed, "victim": victim, "launder": launder}


def scam_shops(df: pd.DataFrame) -> set:
    """Магазины-однодневки: начали принимать платежи сразу после подключения, ни один клиент не вернулся
    за второй покупкой, а суммы выше обычных для покупателей. Обычные новые магазины (есть повторные
    покупки, суммы типичные) под правило не попадают."""
    pay = df[df["is_p2p"] == 0]
    if pay.empty:
        return set()
    cp = pay["cp"].astype(str)
    g = pay.groupby(cp).agg(n=("amount", "size"), cl=("client_id", "nunique"), medz=("amt_z", "median"), age=("m_age_d", "min"))
    per = pay.groupby([cp, pay["client_id"].astype(str)]).size()
    g["rep"] = (per > 1).groupby(level=0).mean().reindex(g.index)
    return set(g[(g["age"] < 14) & (g["cl"] >= 8) & (g["rep"] <= 0.05) & (g["medz"] >= 0.4)].index)
