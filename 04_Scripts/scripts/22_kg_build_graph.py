"""
22_kg_build_graph.py
=====================
PURPOSE : Load all node/edge CSV tables, build NetworkX MultiDiGraph,
          serialize to GraphML and pickle.

OUTPUT
    05_Knowledge_Graph/kg/msil_supply_chain_kg.graphml
    05_Knowledge_Graph/kg/msil_supply_chain_kg.pkl
"""

from __future__ import annotations
import sys, pickle
from pathlib import Path
import pandas as pd
import networkx as nx

sys.path.insert(0, str(Path(__file__).parent))
from config import DATA_ROOT

KG_DIR    = DATA_ROOT / "kg"
NODES_DIR = KG_DIR / "nodes"
EDGES_DIR = KG_DIR / "edges"


def clean_attrs(row: dict) -> dict:
    """Convert None/NaN to empty string for GraphML compatibility."""
    result = {}
    for k, v in row.items():
        if v is None or (isinstance(v, float) and pd.isna(v)):
            result[k] = ""
        elif isinstance(v, bool):
            result[k] = str(v)
        else:
            result[k] = v
    return result


def load_nodes(G: nx.MultiDiGraph) -> int:
    total = 0
    for fpath in sorted(NODES_DIR.glob("*.csv")):
        df = pd.read_csv(fpath)
        ntype = fpath.stem
        for _, row in df.iterrows():
            node_id = str(row.get("node_id", row.iloc[0]))
            attrs   = clean_attrs(row.to_dict())
            attrs["node_type"] = ntype
            G.add_node(node_id, **attrs)
        total += len(df)
        print(f"  Loaded {len(df):>3} nodes from {fpath.name}")
    return total


def load_edges(G: nx.MultiDiGraph) -> int:
    total = 0
    for fpath in sorted(EDGES_DIR.glob("*.csv")):
        try:
            df = pd.read_csv(fpath)
        except Exception:
            print(f"  WARN: {fpath.name} unreadable — skipping")
            continue
        if "from_node" not in df.columns or "to_node" not in df.columns:
            print(f"  WARN: {fpath.name} missing from_node/to_node — skipping")
            continue
        for _, row in df.iterrows():
            frm   = str(row["from_node"])
            to    = str(row["to_node"])
            attrs = clean_attrs(row.to_dict())
            G.add_edge(frm, to, **attrs)
        total += len(df)
        print(f"  Loaded {len(df):>3} edges from {fpath.name}")
    return total


def main() -> None:
    print("=" * 60)
    print("Phase 2 — Building NetworkX Knowledge Graph Object")
    print("=" * 60)

    G = nx.MultiDiGraph()

    print("\nLoading nodes:")
    n_nodes = load_nodes(G)

    print("\nLoading edges:")
    n_edges = load_edges(G)

    # Serialize
    graphml_path = KG_DIR / "msil_supply_chain_kg.graphml"
    pkl_path     = KG_DIR / "msil_supply_chain_kg.pkl"

    print("\nSerializing graph …")
    nx.write_graphml(G, str(graphml_path))
    with open(pkl_path, "wb") as f:
        pickle.dump(G, f)

    print(f"\n{'='*60}")
    print("KNOWLEDGE GRAPH SUMMARY")
    print(f"{'='*60}")
    print(f"  Total nodes : {G.number_of_nodes()}")
    print(f"  Total edges : {G.number_of_edges()}")
    type_counts = {}
    for n, d in G.nodes(data=True):
        nt = d.get("node_type", "unknown")
        type_counts[nt] = type_counts.get(nt, 0) + 1
    print("  Node type breakdown:")
    for nt, cnt in sorted(type_counts.items()):
        print(f"    {nt}: {cnt}")
    print(f"\n  GraphML : {graphml_path}")
    print(f"  Pickle  : {pkl_path}")

    # Reachability test from armed_conflict
    event_nodes = [n for n in G.nodes if "armed_conflict" in str(n)]
    if event_nodes:
        try:
            reachable = nx.descendants(G, event_nodes[0])
            print(f"\n  From 'armed_conflict' → {len(reachable)} reachable nodes")
            print(f"  Sample: {list(reachable)[:8]}")
        except Exception as e:
            print(f"  Reachability check failed: {e}")

    # Weakly connected?
    try:
        connected = nx.is_weakly_connected(G)
        print(f"\n  Weakly connected: {connected}")
        if not connected:
            comps = list(nx.weakly_connected_components(G))
            print(f"  Number of components: {len(comps)}")
            sizes = sorted([len(c) for c in comps], reverse=True)
            print(f"  Component sizes: {sizes[:10]}")
    except Exception:
        pass


if __name__ == "__main__":
    main()
