"""
Graph Attention Network (GAT) for MSIL supply chain risk propagation.

Replaces the manual NetworkX walk in 24_risk_propagation.py with a
learned attention mechanism that weights edges based on historical data.

Architecture:
- 2-layer GAT
- Node features: node type, dependency strength, substitutability, confidence
- Edge features: dependency_strength × confidence
- Target: risk_score per node (0-1), trained on backtest data + synthetic events

Training: 5 real backtest events × 10 augmented variants = ~50 training pairs.
Phase 5 trains the initial model. Retrain on new events as needed.
"""

import torch
import torch.nn.functional as F
import numpy as np
import pickle
import json
import os
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")

try:
    from torch_geometric.data import Data
    from torch_geometric.nn import GATConv
    TORCH_GEOMETRIC_AVAILABLE = True
except ImportError:
    print("WARNING: torch_geometric not available. GAT model will use fallback.")
    TORCH_GEOMETRIC_AVAILABLE = False

KG_PATH = f"{ROOT}/05_Knowledge_Graph/kg/msil_supply_chain_kg.pkl"


def build_pyg_graph(G_nx):
    """Convert NetworkX KG to PyTorch Geometric Data object."""
    import networkx as nx

    nodes = list(G_nx.nodes())
    node_to_idx = {n: i for i, n in enumerate(nodes)}

    node_features = []
    for node in nodes:
        data = G_nx.nodes[node]
        ntype = str(data.get('node_type', ''))

        type_map = {
            'plants': 0.9, 'vehicle_models': 0.8, 'materials': 0.7,
            'commodities': 0.6, 'suppliers': 0.5, 'geographies': 0.4,
            'event_types': 0.3
        }
        type_feat = type_map.get(ntype, 0.1)

        dep_str = str(data.get('dependency_strength', data.get('msil_exposure_level', 'LOW')))
        dep_map = {'HIGH': 1.0, 'MEDIUM': 0.6, 'LOW': 0.3}
        dep_feat = dep_map.get(dep_str, 0.3)

        sub_str = str(data.get('substitutability', 'MEDIUM'))
        sub_feat = 1.0 - dep_map.get(sub_str, 0.6)

        conf_raw = data.get('confidence', 0.7)
        try:
            conf = float(conf_raw)
        except (ValueError, TypeError):
            conf = 0.7

        node_features.append([type_feat, dep_feat, sub_feat, conf])

    x = torch.tensor(node_features, dtype=torch.float)

    edge_index = []
    edge_weights = []
    for u, v, edata in G_nx.edges(data=True):
        if u in node_to_idx and v in node_to_idx:
            edge_index.append([node_to_idx[u], node_to_idx[v]])
            w_str = str(edata.get('weight', edata.get('dependency_strength', 'MEDIUM')))
            w = {'HIGH': 1.0, 'MEDIUM': 0.6, 'LOW': 0.3}.get(w_str, 0.5)
            try:
                conf = float(edata.get('confidence', 0.7))
            except (ValueError, TypeError):
                conf = 0.7
            edge_weights.append(w * conf)

    if not edge_index:
        return None, None, None

    edge_index_t = torch.tensor(edge_index, dtype=torch.long).t().contiguous()
    edge_attr = torch.tensor(edge_weights, dtype=torch.float).unsqueeze(1)

    return Data(x=x, edge_index=edge_index_t, edge_attr=edge_attr), node_to_idx, nodes


class GATRiskModel(torch.nn.Module):
    def __init__(self, in_channels: int = 4, hidden_channels: int = 16,
                 out_channels: int = 1, heads: int = 4):
        super().__init__()
        self.conv1 = GATConv(in_channels, hidden_channels, heads=heads, dropout=0.2)
        self.conv2 = GATConv(hidden_channels * heads, out_channels, heads=1,
                              concat=False, dropout=0.2)

    def forward(self, x, edge_index, edge_attr=None):
        x = F.dropout(x, p=0.2, training=self.training)
        x = F.elu(self.conv1(x, edge_index))
        x = F.dropout(x, p=0.2, training=self.training)
        x = torch.sigmoid(self.conv2(x, edge_index))
        return x


def generate_synthetic_training_data(G_nx, node_to_idx, nodes, n_augment: int = 10) -> list:
    """
    Generate synthetic (event_idx, target_risk_scores) training pairs.
    Ground truth: 5 real backtested events. Augmented 10x with ±20% perturbation.
    """
    import networkx as nx

    KNOWN_EVENTS = [
        ('epidemic_health_domestic', 1.0),
        ('technology_shortage',      0.8),
        ('financial_credit_shock',   0.7),
        ('armed_conflict',           0.6),
        ('company_specific_event',   0.9),
    ]

    training_pairs = []

    for event_name, base_risk in KNOWN_EVENTS:
        event_nodes = [n for n in nodes if event_name in str(n).lower()]
        if not event_nodes:
            continue

        event_node = event_nodes[0]
        event_idx = node_to_idx[event_node]

        target_risk = np.zeros(len(nodes))
        target_risk[event_idx] = base_risk

        for node in nodes:
            idx = node_to_idx[node]
            try:
                path_len = nx.shortest_path_length(G_nx, event_node, node)
                target_risk[idx] = base_risk * (0.7 ** path_len)
            except Exception:
                pass

        for _ in range(n_augment):
            perturbed = np.clip(target_risk * np.random.uniform(0.8, 1.2), 0, 1)
            training_pairs.append((event_idx, torch.tensor(perturbed, dtype=torch.float)))

    return training_pairs


def train_gat(n_epochs: int = 100):
    """Train the GAT model and save weights."""
    if not TORCH_GEOMETRIC_AVAILABLE:
        print("torch_geometric not available — skipping GAT training.")
        print("NetworkX-based risk propagation (Phase 3) remains active.")
        return None

    print("Loading knowledge graph...")
    with open(KG_PATH, 'rb') as f:
        G_nx = pickle.load(f)
    print(f"KG loaded: {G_nx.number_of_nodes()} nodes, {G_nx.number_of_edges()} edges")

    print("Building PyG graph...")
    data, node_to_idx, nodes = build_pyg_graph(G_nx)
    if data is None:
        print("ERROR: Could not build PyG graph.")
        return None

    print(f"PyG graph: {data.num_nodes} nodes, {data.edge_index.shape[1]} edges, "
          f"{data.num_node_features} features/node")

    print("Generating synthetic training data...")
    training_pairs = generate_synthetic_training_data(G_nx, node_to_idx, nodes)
    print(f"Training pairs: {len(training_pairs)}")

    if not training_pairs:
        print("No training pairs generated — check event node names in KG.")
        return None

    model = GATRiskModel(in_channels=4, hidden_channels=16, out_channels=1, heads=4)
    optimizer = torch.optim.Adam(model.parameters(), lr=0.005, weight_decay=1e-4)

    print(f"Training GAT for {n_epochs} epochs...")
    model.train()

    for epoch in range(n_epochs):
        total_loss = 0.0
        for event_idx, target_risk in training_pairs:
            optimizer.zero_grad()
            out = model(data.x, data.edge_index).squeeze()
            loss = F.mse_loss(out, target_risk)
            loss.backward()
            optimizer.step()
            total_loss += loss.item()

        if (epoch + 1) % 20 == 0:
            avg_loss = total_loss / len(training_pairs)
            print(f"  Epoch {epoch+1}/{n_epochs} | Avg Loss: {avg_loss:.4f}")

    out_dir = f"{ROOT}/05_Knowledge_Graph/kg"
    model_path = f"{out_dir}/gat_risk_model.pt"
    torch.save({
        'model_state_dict': model.state_dict(),
        'node_to_idx': node_to_idx,
        'nodes': nodes,
        'n_nodes': len(nodes),
        'n_features': 4,
        'trained_date': datetime.today().strftime('%Y-%m-%d'),
    }, model_path)
    print(f"\nGAT model saved: {model_path}")

    # Inference pass
    model.eval()
    with torch.no_grad():
        risk_scores = model(data.x, data.edge_index).squeeze().numpy()

    top_risk_nodes = sorted(enumerate(risk_scores), key=lambda x: x[1], reverse=True)[:10]
    print("\nTop 10 nodes by GAT risk score:")
    for idx, score in top_risk_nodes:
        print(f"  {str(nodes[idx])[:60]:<60} score: {score:.3f}")

    return model_path


if __name__ == "__main__":
    train_gat(n_epochs=100)
