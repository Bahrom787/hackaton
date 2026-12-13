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
