"""
Generates a board-ready PDF assessment combining:
- LLM narrative sections
- Monte Carlo impact chart
- Plant-level risk table
- 12-week outlook table
- Data source citations and confidence disclosure

Uses reportlab (already installed from Phase 3).
Output: 05_Knowledge_Graph/processed/reports/MSIL_SC_Assessment_{event}_{date}.pdf
"""

import sys, os, json
from datetime import datetime

ROOT = os.environ.get("MSIL_ROOT", os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, f"{ROOT}/04_Scripts/scripts")
from env_loader import load_project_env
load_project_env(ROOT)
os.environ.setdefault("MPLCONFIGDIR", os.path.join(ROOT, ".matplotlib-cache"))
os.makedirs(os.environ["MPLCONFIGDIR"], exist_ok=True)

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                TableStyle, Image, HRFlowable, PageBreak,
                                KeepTogether, Preformatted)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY

REPORTS = f"{ROOT}/05_Knowledge_Graph/processed/reports"

# ─── Colour palette ───────────────────────────────────────────
MSIL_BLUE   = colors.HexColor("#003087")
MSIL_SILVER = colors.HexColor("#8C9196")
RISK_COLORS = {
    "LOW":      colors.HexColor("#27ae60"),
    "MEDIUM":   colors.HexColor("#f39c12"),
    "HIGH":     colors.HexColor("#e74c3c"),
    "CRITICAL": colors.HexColor("#8e44ad"),
}


def _pdf_clean(value) -> str:
    """Keep ReportLab Helvetica output readable by replacing unsupported glyphs."""
    text = str(value or "")
    return (
        text
        .replace("₹", "Rs.")
        .replace("–", "-")
        .replace("—", "-")
        .replace("•", "-")
        .replace("■", "-")
        .replace("▪", "-")
        .replace("→", "->")
        .replace("×", "x")
        .replace("“", '"') 
        .replace("”", '"') 
        .replace("‘", "'") 
        .replace("’", "'")
    )

def make_mc_chart(mc_data: dict, tmp_path: str) -> str:
    """Render Monte Carlo distribution bar chart, save to tmp PNG."""
    labels = ["Optimistic", "Better than\nexpected", "Base Case", "Worse than\nexpected", "Adverse"]
    values = [
        mc_data["revenue_impact_inr_cr"].get("P10", 0),
        mc_data["revenue_impact_inr_cr"].get("P25", 0),
        mc_data["revenue_impact_inr_cr"].get("P50", 0),
        mc_data["revenue_impact_inr_cr"].get("P75", 0),
        mc_data["revenue_impact_inr_cr"].get("P90", 0),
    ]
    bar_colors = ["#27ae60", "#2ecc71", "#f39c12", "#e74c3c", "#c0392b"]

    fig, ax = plt.subplots(figsize=(7, 3))
    bars = ax.bar(labels, values, color=bar_colors, width=0.5, edgecolor='white')
    for bar, val in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(values) * 0.02,
                f"Rs.{val:.0f}Cr", ha='center', va='bottom', fontsize=8, fontweight='bold')
    ax.set_ylabel("Revenue Impact (Rs. Crore)", fontsize=9)
    ax.set_title("Monte Carlo Impact Distribution (10,000 trials)", fontsize=10, fontweight='bold')
    ax.set_ylim(0, max(values) * 1.2 if max(values) > 0 else 1)
    ax.spines[['top', 'right']].set_visible(False)
    plt.tight_layout()
    plt.savefig(tmp_path, dpi=150, bbox_inches='tight')
    plt.close()
    return tmp_path


def make_radar_chart(radar_scores: dict, tmp_path: str) -> str:
    """
    Render a spider/radar chart — Impact by Supply Chain Dimension.
    Axes are scored 0–1 from actual event data; chart style mirrors board-level risk dashboards.
    """
    labels = list(radar_scores.keys())
    values = list(radar_scores.values())
    N = len(labels)

    angles = [n / float(N) * 2 * np.pi for n in range(N)]
    angles_closed = angles + [angles[0]]
    values_closed = values + [values[0]]

    fig, ax = plt.subplots(figsize=(5.2, 4.4), subplot_kw=dict(polar=True))
    fig.patch.set_facecolor('white')
    ax.set_facecolor('white')

    # Grid styling — subtle gray concentric rings
    ax.set_ylim(0, 1.0)
    ax.set_yticks([0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_yticklabels([])
    ax.yaxis.grid(color='#cccccc', linestyle='-', linewidth=0.5)
    ax.xaxis.grid(color='#cccccc', linestyle='-', linewidth=0.5)
    ax.spines['polar'].set_color('#cccccc')
    ax.spines['polar'].set_linewidth(0.5)

    # Color each ring segment to give a heat gradient background (faint)
    for level, alpha in [(1.0, 0.03), (0.8, 0.03), (0.6, 0.03)]:
        ax.fill(angles_closed, [level] * (N + 1), color='#e74c3c', alpha=alpha)

    # Main data polygon — MSIL red fill
    RED = '#c0392b'
    ax.plot(angles_closed, values_closed, color=RED, linewidth=1.8, linestyle='-', zorder=3)
    ax.fill(angles_closed, values_closed, color=RED, alpha=0.18, zorder=2)

    # Dots at each axis vertex
    ax.scatter(angles, values, color=RED, s=38, zorder=5, linewidths=0)

    # Axis labels — clean sans-serif, outside the polygon
    ax.set_xticks(angles)
    ax.set_xticklabels(labels, size=7.8, color='#222222')
    ax.tick_params(axis='x', pad=8)

    # Score annotations just inside each vertex dot
    for angle, val in zip(angles, values):
        ha = 'left' if np.cos(angle) > 0.1 else ('right' if np.cos(angle) < -0.1 else 'center')
        va = 'bottom' if np.sin(angle) > 0 else 'top'
        ax.text(angle, val + 0.08, f"{val:.0%}",
                ha=ha, va=va, fontsize=6.2, color='#555555', zorder=6)

    # Title — left-aligned, matching board report style
    fig.text(0.02, 0.97, "IMPACT BY SUPPLY CHAIN DIMENSION",
             ha='left', va='top', fontsize=8, fontweight='bold',
             color='#1a1a1a', transform=fig.transFigure)

    plt.tight_layout(rect=[0, 0, 1, 0.93])
    plt.savefig(tmp_path, dpi=150, bbox_inches='tight', facecolor='white')
    plt.close()
    return tmp_path


def make_consequence_ribbon_chart(ribbon: dict, tmp_path: str) -> str:
    """Render a compact weighted consequence ribbon for the PDF."""
    import textwrap
    from matplotlib.path import Path
    from matplotlib.patches import FancyBboxPatch, PathPatch

    nodes = ribbon.get("nodes", []) or []
    links = ribbon.get("links", []) or []
    if not nodes or not links:
        return ""

    stage_x = {
        "Event": 0.04,
        "Material / input": 0.24,
        "Named supplier / gap": 0.49,
        "Plant / output": 0.73,
        "Demand channel": 0.28,
        "Action channel": 0.50,
        "Model families": 0.72,
        "Financial impact": 0.90,
    }
    stage_groups = {}
    for node in nodes:
        stage_groups.setdefault(node.get("stage", ""), []).append(node)

    pos = {}
    for node in nodes:
        stage = node.get("stage", "")
        group = stage_groups.get(stage, [node])
        idx = group.index(node)
        y = 0.50 if len(group) == 1 else 0.12 + idx * (0.76 / max(len(group) - 1, 1))
        pos[node["id"]] = (stage_x.get(stage, 0.50), y)

    max_val = max(float(link.get("value", 0) or 0) for link in links) or 1
    fig, ax = plt.subplots(figsize=(7.8, 4.6))
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    ax.set_xlim(0, 1)
    ax.set_ylim(1, 0)
    ax.axis("off")

    ax.text(
        0.01, 0.03, _pdf_clean(ribbon.get("title", "Consequence Ribbon")).upper(),
        ha="left", va="bottom", fontsize=8.4, fontweight="bold", color="#003087"
    )
    ax.text(
        0.01, 0.075, _pdf_clean(ribbon.get("subtitle", "")),
        ha="left", va="bottom", fontsize=6.4, color="#5A6A7E"
    )

    def _rgb(color):
        if isinstance(color, str) and color.startswith("#") and len(color) == 7:
            return tuple(int(color[i:i+2], 16) / 255 for i in (1, 3, 5))
        return (0.0, 0.18, 0.53)

    # Draw links behind nodes as Bezier ribbons.
    for link in links:
        if link.get("source") not in pos or link.get("target") not in pos:
            continue
        x1, y1 = pos[link["source"]]
        x2, y2 = pos[link["target"]]
        val = float(link.get("value", 0) or 0)
        lw = 1.4 + 9.0 * (val / max_val)
        verts = [
            (x1 + 0.035, y1),
            (x1 + (x2 - x1) * 0.45, y1),
            (x1 + (x2 - x1) * 0.55, y2),
            (x2 - 0.035, y2),
        ]
        path = Path(verts, [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4])
        patch = PathPatch(
            path,
            facecolor="none",
            edgecolor="#4B79C9",
            linewidth=lw,
            alpha=0.22,
            capstyle="round",
            joinstyle="round",
        )
        ax.add_patch(patch)

    # Draw nodes and compact labels.
    for node in nodes:
        x, y = pos[node["id"]]
        color = _rgb(node.get("color", "#003087"))
        box_w = 0.125
        box_h = 0.055
        rect = FancyBboxPatch(
            (x - box_w/2, y - box_h/2), box_w, box_h,
            boxstyle="round,pad=0.006,rounding_size=0.012",
            linewidth=0.8,
            edgecolor=color,
            facecolor=(*color, 0.10),
        )
        ax.add_patch(rect)
        label = "\n".join(textwrap.wrap(_pdf_clean(node.get("label", "")), width=15)[:2])
        ax.text(
            x, y, label,
            ha="center", va="center", fontsize=5.8,
            color="#0A1628", fontweight="bold"
        )

    # Stage labels along bottom, intentionally small to avoid crowding.
    stages_seen = []
    for node in nodes:
        stage = node.get("stage", "")
        if stage and stage not in stages_seen:
            stages_seen.append(stage)
            ax.text(
                stage_x.get(stage, 0.5), 0.965, stage,
                ha="center", va="top", fontsize=5.6,
                color="#6B7A90", fontweight="bold"
            )

    plt.tight_layout(pad=0.5)
    plt.savefig(tmp_path, dpi=190, bbox_inches="tight", facecolor="white")
    plt.close()
    return tmp_path


def make_propagation_chart(reasoning: dict, tmp_path: str) -> str:
    """
    Render supply chain risk propagation as a clean PNG for the PDF.
    Uses the same tier layout as the interactive Streamlit graph but on a white background.
    """
    NODE_COLORS = {
        "event":    ("#7c3aed", "#f3eeff", "#4c1d95"),
        "HIGH":     ("#ef4444", "#fff0f0", "#991b1b"),
        "MEDIUM":   ("#f97316", "#fff7ed", "#9a3412"),
        "LOW":      ("#ca8a04", "#fefce8", "#78350f"),
        "saving":   ("#16a34a", "#f0fdf4", "#14532d"),
        "supplier": ("#6366f1", "#eef2ff", "#3730a3"),
        "gap":      ("#ca8a04", "#fffbeb", "#78350f"),
        "plant":    ("#0ea5e9", "#f0f9ff", "#0c4a6e"),
        "impact":   ("#059669", "#ecfdf5", "#064e3b"),
    }
    EDGE_COLORS = {
        "red":    "#ef4444", "orange": "#f97316",
        "yellow": "#ca8a04", "green":  "#16a34a", "blue":   "#0ea5e9",
    }
    TIER = {"event":0,"HIGH":1,"MEDIUM":1,"LOW":1,"saving":1,"supplier":2,"gap":2,"plant":3,"impact":4}
    NODE_W = {"event":380,"impact":380}
    NODE_W_DEF = 205
    NODE_H = 116
    W, H = 1800, 960
    TITLE_H = 145
    PAD_B = 120
    usable_h = H - TITLE_H - PAD_B

    import re as _re
    import textwrap as _textwrap
    def _clean(s):
        """Strip emoji/non-ASCII for matplotlib rendering."""
        return _re.sub(r'[^\x00-\x7F]+', '', str(s or '')).strip(' ·—-').strip()

    def _wrap(s, width=18, lines=2):
        parts = _textwrap.wrap(str(s or ""), width=width, break_long_words=False)
        if len(parts) > lines:
            parts = parts[:lines]
            parts[-1] = parts[-1][:max(1, width - 3)].rstrip() + "..."
        return "\n".join(parts)

    # Build node/edge lists
    nodes, edges = [], []
    ev = reasoning["event_node"]
    nodes.append({"id":"event","label":_clean(ev["label"]),"sub":_clean(ev.get("sub","")),"badge":_clean(ev.get("badge","")),"type":"event"})
    for m in reasoning.get("material_nodes",[]):
        nodes.append({**m, "label":_clean(m.get("label","")), "sub":_clean(m.get("sub","")), "badge":_clean(m.get("badge",""))})
    for s in reasoning.get("supplier_nodes",[]):
        nodes.append({**s, "label":_clean(s.get("label","")), "sub":_clean(s.get("sub","")), "badge":_clean(s.get("badge",""))})
    for p in reasoning.get("plant_nodes",[]):
        nodes.append({**p, "label":_clean(p.get("label","")), "sub":_clean(p.get("sub","")), "badge":_clean(p.get("badge",""))})
    imp = reasoning["impact_node"]
    nodes.append({"id":"impact","label":_clean(imp["label"]),
                  "sub":_clean(imp["plain"]["plain_summary"][:70])+"...","type":"impact"})
    for e in reasoning["edges"]["event_to_material"]:    edges.append(e)
    for e in reasoning["edges"].get("event_to_supplier", []):    edges.append(e)
    for e in reasoning["edges"]["material_to_supplier"]: edges.append(e)
    for e in reasoning["edges"]["supplier_to_plant"]:    edges.append(e)
    for e in reasoning["edges"].get("supplier_to_impact", []):   edges.append(e)
    for e in reasoning["edges"].get("plant_to_impact", []):      edges.append(e)

    # Compute tier layout
    tiers = {}
    for n in nodes:
        t = TIER.get(n.get("type",""), 2)
        tiers.setdefault(t, []).append(n)
    tier_list = sorted(tiers.keys())
    for ri, tier in enumerate(tier_list):
        group = tiers[tier]
        n_nodes = len(group)
        yf = ri / max(len(tier_list) - 1, 1)
        cy = TITLE_H + yf * usable_h
        for i, nd in enumerate(group):
            nw = NODE_W.get(nd.get("type",""), NODE_W_DEF)
            ep = nw / 2 + 52
            uw = max(1, W - 2 * ep)
            cx = ep + (uw / 2 if n_nodes == 1 else (i / max(n_nodes - 1, 1)) * uw)
            nd["_x"] = cx; nd["_y"] = cy; nd["_w"] = nw; nd["_h"] = NODE_H

    # Landscape appendix-sized figure: no need to squeeze into portrait body.
    fig, ax = plt.subplots(figsize=(27/2.54, 15.2/2.54))
    ax.set_xlim(0, W); ax.set_ylim(H, 0)  # y=0 at top
    ax.axis('off')
    fig.patch.set_facecolor('white')
    ax.set_facecolor('white')

    id_to_node = {n["id"]: n for n in nodes if "_x" in n}

    # Title
    ax.text(W/2, 34, "SUPPLY CHAIN RISK PROPAGATION", ha='center', va='center',
            fontsize=12, fontweight='bold', color='#003087',
            fontfamily='DejaVu Sans')
    ax.axhline(y=68, color='#003087', linewidth=1.6, xmin=0.02, xmax=0.98)

    # Draw edges first (behind nodes)
    for e in edges:
        fn = id_to_node.get(e.get("from",""))
        tn = id_to_node.get(e.get("to",""))
        if not fn or not tn: continue
        x1, y1 = fn["_x"], fn["_y"] + fn["_h"]/2
        x2, y2 = tn["_x"], tn["_y"] - tn["_h"]/2
        col = EDGE_COLORS.get(e.get("color","blue"), "#0ea5e9")
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(
                        arrowstyle="-|>",
                        color=col, lw=0.95, alpha=0.62,
                        connectionstyle="arc3,rad=0.0"
                    ))

    # Draw nodes
    for n in nodes:
        if "_x" not in n: continue
        lx = n["_x"] - n["_w"]/2
        ty_top = n["_y"] - n["_h"]/2
        ntype = n.get("type","supplier")
        border_col, fill_col, text_col = NODE_COLORS.get(ntype, ("#6366f1","#eef2ff","#3730a3"))

        from matplotlib.patches import FancyBboxPatch
        rect = FancyBboxPatch(
            (lx + 2, ty_top + 2), n["_w"] - 4, n["_h"] - 4,
            boxstyle="round,pad=2",
            facecolor=fill_col, edgecolor=border_col, linewidth=1.5
        )
        ax.add_patch(rect)

        label = _wrap(n.get("label",""), width=27 if ntype in ("event", "impact") else 22, lines=2)
        ax.text(n["_x"], n["_y"] - 26, label,
                ha='center', va='center', color=text_col,
                fontsize=7.2, fontweight='bold', linespacing=1.05)

        badge = str(n.get("badge",""))
        if badge:
            badge = _wrap(badge, width=31, lines=2)
            ax.text(n["_x"], n["_y"] + 14, badge,
                    ha='center', va='center', color=border_col,
                    fontsize=5.5, linespacing=0.95)

        sub = str(n.get("sub",""))
        if sub and ntype not in ("event","impact"):
            sub = _wrap(sub, width=32, lines=2)
            ax.text(n["_x"], n["_y"] + 43, sub,
                    ha='center', va='center', color='#64748b',
                    fontsize=4.6, linespacing=0.95)

    # Legend
    legend_items = [
        ("●", "#ef4444", "High Risk"), ("●", "#f97316", "Moderate Risk"),
        ("●", "#ca8a04", "Low Risk"),  ("●", "#16a34a", "Opportunity"),
        ("●", "#0ea5e9", "Revenue Impact"),
    ]
    lx_start = 30
    ax.text(lx_start, H - 32, "Thread colours:", fontsize=6, color='#64748b', fontstyle='italic')
    for k, (sym, col, lbl) in enumerate(legend_items):
        ax.text(lx_start + k * 300, H - 14, f"{sym} {lbl}",
                fontsize=5.8, color=col, fontweight='bold')

    plt.tight_layout(pad=0.3)
    plt.savefig(tmp_path, dpi=150, bbox_inches='tight', facecolor='white')
    plt.close()
    return tmp_path


def percentile_explainer() -> str:
    return (
        "Scenario range: Optimistic / P10 means a better-than-expected outcome; "
        "Base Case / P50 is the central estimate; Adverse / P90 is a severe but "
        "plausible downside case. These are modelled scenarios, not guarantees."
    )


def _node_definition_rows(reasoning: dict, para_style) -> list:
    rows = [[
        Paragraph("Layer", para_style),
        Paragraph("Node", para_style),
        Paragraph("What it means", para_style),
    ]]

    def add(layer, node):
        label = str(node.get("label", "") or node.get("id", ""))
        detail = str(node.get("detail", "") or "")
        if not detail and isinstance(node.get("plain"), dict):
            detail = node["plain"].get("plain_summary", "")
        sub = str(node.get("sub", "") or "")
        badge = str(node.get("badge", "") or "")
        explanation = " ".join(x for x in [badge, sub, detail] if x).strip() or "No additional node explanation available."
        rows.append([
            Paragraph(_pdf_clean(layer), para_style),
            Paragraph(_pdf_clean(label), para_style),
            Paragraph(_pdf_clean(explanation), para_style),
        ])

    add("Event", reasoning.get("event_node", {}))
    for n in reasoning.get("material_nodes", []):
        add("Material / Input Cost", n)
    for n in reasoning.get("supplier_nodes", []):
        add("Supplier / Network", n)
    for n in reasoning.get("plant_nodes", []):
        add("Plant / Production", n)
    for n in reasoning.get("model_nodes", []):
        add("Vehicle Models / Output", n)
    add("Financial Impact", reasoning.get("impact_node", {}))
    return rows


def _edge_definition_rows(reasoning: dict, para_style) -> list:
    nodes = {}
    for key in ["event_node", "impact_node"]:
        n = reasoning.get(key, {})
        if n:
            nodes[n.get("id")] = n
    for key in ["material_nodes", "supplier_nodes", "plant_nodes", "model_nodes"]:
        for n in reasoning.get(key, []):
            nodes[n.get("id")] = n

    rows = [[
        Paragraph("From", para_style),
        Paragraph("To", para_style),
        Paragraph("Why linked", para_style),
    ]]
    edges = reasoning.get("edges", {})
    for group in ["event_to_material", "event_to_supplier", "material_to_supplier", "supplier_to_plant", "supplier_to_impact", "plant_to_model", "supplier_to_model", "model_to_impact", "plant_to_impact"]:
        for e in edges.get(group, []):
            src = nodes.get(e.get("from"), {}).get("label", e.get("from", ""))
            dst = nodes.get(e.get("to"), {}).get("label", e.get("to", ""))
            reason = e.get("reason", "") or "Modelled propagation link."
            rows.append([
                Paragraph(_pdf_clean(src), para_style),
                Paragraph(_pdf_clean(dst), para_style),
                Paragraph(_pdf_clean(reason), para_style),
            ])
    return rows


def _build_propagation_appendix(reasoning: dict, appendix_path: str, chart_path: str) -> str:
    styles = getSampleStyleSheet()
    title = ParagraphStyle("AppendixTitle", parent=styles["Title"], textColor=MSIL_BLUE, fontSize=16, spaceAfter=6)
    body = ParagraphStyle("AppendixBody", parent=styles["Normal"], fontSize=8, leading=10)
    cell = ParagraphStyle("AppendixCell", parent=styles["Normal"], fontSize=6.2, leading=7.3)
    hdr = ParagraphStyle("AppendixHdr", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")

    doc = SimpleDocTemplate(
        appendix_path,
        pagesize=landscape(A4),
        rightMargin=1 * cm, leftMargin=1 * cm,
        topMargin=0.9 * cm, bottomMargin=0.8 * cm,
    )
    story = [
        Paragraph("Appendix: Supply Chain Risk Propagation Map", title),
        Paragraph(
            _pdf_clean("Full-size event propagation view. This is separated from the main report so the "
            "node labels, supplier categories, plant links, and financial-impact pathway are not compressed."),
            body,
        ),
        Spacer(1, 0.25 * cm),
        Image(chart_path, width=27.2 * cm, height=15.3 * cm),
        PageBreak(),
        Paragraph("Appendix: Propagation Node Definitions", title),
        Spacer(1, 0.2 * cm),
    ]

    node_rows = _node_definition_rows(reasoning, cell)
    node_rows[0] = [Paragraph("Layer", hdr), Paragraph("Node", hdr), Paragraph("What it means", hdr)]
    node_table = Table(node_rows, colWidths=[4.2 * cm, 5.5 * cm, 18.0 * cm], repeatRows=1)
    node_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), MSIL_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8e2ee")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(node_table)
    story.append(PageBreak())
    story.append(Paragraph("Appendix: Propagation Link Explanations", title))
    story.append(Paragraph(_pdf_clean("Each row explains why the model connects one layer of the map to the next."), body))
    story.append(Spacer(1, 0.2 * cm))
    edge_rows = _edge_definition_rows(reasoning, cell)
    edge_rows[0] = [Paragraph("From", hdr), Paragraph("To", hdr), Paragraph("Why linked", hdr)]
    edge_table = Table(edge_rows, colWidths=[7.0 * cm, 7.0 * cm, 13.7 * cm], repeatRows=1)
    edge_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), MSIL_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#d8e2ee")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(edge_table)
    doc.build(story)
    return appendix_path


def _merge_pdfs(parts: list, output_path: str) -> None:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for part in parts:
        reader = PdfReader(part)
        for page in reader.pages:
            writer.add_page(page)
    with open(output_path, "wb") as fh:
        writer.write(fh)


def build_pdf(scoring_result: dict, narrative: dict, output_path: str,
              reasoning: dict = None) -> str:
    """Build the full board-ready PDF."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    main_pdf_path = output_path + ".main.pdf" if reasoning else output_path

    doc = SimpleDocTemplate(
        main_pdf_path, pagesize=A4,
        rightMargin=2 * cm, leftMargin=2 * cm,
        topMargin=2 * cm, bottomMargin=2 * cm
    )

    styles = getSampleStyleSheet()

    title_style   = ParagraphStyle('Title2', parent=styles['Title'],
                                   textColor=MSIL_BLUE, fontSize=18, spaceAfter=6)
    heading_style = ParagraphStyle('Heading2', parent=styles['Heading2'],
                                   textColor=MSIL_BLUE, fontSize=12, spaceBefore=12, spaceAfter=4)
    body_style    = ParagraphStyle('Body', parent=styles['Normal'],
                                   fontSize=9, leading=14, alignment=TA_JUSTIFY)
    caption_style = ParagraphStyle('Caption', parent=styles['Normal'],
                                   fontSize=7, textColor=MSIL_SILVER, italic=True)

    story = []

    # ─── Cover ────────────────────────────────────────────────
    meta   = scoring_result.get("metadata", {})
    kn     = scoring_result.get("key_numbers", {})
    rating = scoring_result.get("overall_risk_rating", "MEDIUM")
    decision = scoring_result.get("decision_support", {})

    story.append(Paragraph("MSIL Supply Chain Intelligence System", caption_style))
    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph("Supply Chain Impact Assessment", title_style))
    story.append(HRFlowable(width="100%", thickness=2, color=MSIL_BLUE))
    story.append(Spacer(1, 0.3 * cm))

    rating_color = RISK_COLORS.get(rating, colors.grey)
    header_data = [
        ["Event",        _pdf_clean(meta.get("event_description", ""))],
        ["Date",         _pdf_clean(
            (f"Event: {meta['event_date']} | " if meta.get('event_date') else "") +
            f"Analysis: {meta.get('analysis_date', datetime.today().strftime('%Y-%m-%d'))}"
        )],
        ["Type",         _pdf_clean(f"{meta.get('event_type', '').replace('_', ' ').title()} | Geography: {meta.get('affected_geography', meta.get('geography', ''))}")],
        ["Overall Risk", _pdf_clean(rating)],
    ]
    header_table = Table(header_data, colWidths=[3.5 * cm, 13 * cm])
    header_table.setStyle(TableStyle([
        ('FONTNAME',    (0, 0), (-1, -1), 'Helvetica'),
        ('FONTSIZE',    (0, 0), (-1, -1), 9),
        ('FONTNAME',    (0, 0), (0, -1),  'Helvetica-Bold'),
        ('TEXTCOLOR',   (0, 0), (0, -1),  MSIL_BLUE),
        ('ROWBACKGROUNDS', (0, 0), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
        # Row 3 (Overall Risk) must come AFTER ROWBACKGROUNDS to override alternating background
        ('BACKGROUND',  (1, 3), (1, 3),   rating_color),
        ('TEXTCOLOR',   (1, 3), (1, 3),   colors.white),
        ('FONTNAME',    (1, 3), (1, 3),   'Helvetica-Bold'),
        ('FONTSIZE',    (1, 3), (1, 3),   10),
        ('GRID',        (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
        ('PADDING',     (0, 0), (-1, -1), 6),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 0.5 * cm))

    # ─── CXO Question Brief ──────────────────────────────────
    cxo_brief = decision.get("cxo_brief", {})
    cxo_rows = cxo_brief.get("questions", [])
    if cxo_rows:
        story.append(Paragraph("CXO Decision Brief", heading_style))
        story.append(Paragraph(_pdf_clean(
            f"<b>Verdict:</b> {cxo_brief.get('verdict', 'Review required')}"
        ), body_style))
        story.append(Spacer(1, 0.12 * cm))
        cxo_cell = ParagraphStyle('CXOCell', parent=body_style,
                                  fontSize=7.4, leading=9.5, spaceAfter=0)
        cxo_hdr = ParagraphStyle('CXOHdr', parent=body_style,
                                 fontSize=7.4, leading=9.5, spaceAfter=0,
                                 textColor=colors.white, fontName='Helvetica-Bold')
        cxo_data = [[
            Paragraph("Question", cxo_hdr),
            Paragraph("Management answer", cxo_hdr),
        ]]
        for row in cxo_rows:
            cxo_data.append([
                Paragraph(_pdf_clean(row.get("Management question", "")), cxo_cell),
                Paragraph(_pdf_clean(row.get("Answer", "")), cxo_cell),
            ])
        cxo_table = Table(cxo_data, colWidths=[3.4 * cm, 13.6 * cm], repeatRows=1)
        cxo_table.setStyle(TableStyle([
            ('BACKGROUND',     (0, 0), (-1, 0),  MSIL_BLUE),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
            ('GRID',           (0, 0), (-1, -1), 0.45, colors.HexColor("#dee2e6")),
            ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING',     (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING',  (0, 0), (-1, -1), 4),
            ('LEFTPADDING',    (0, 0), (-1, -1), 4),
            ('RIGHTPADDING',   (0, 0), (-1, -1), 4),
        ]))
        story.append(cxo_table)
        if cxo_brief.get("validity_note"):
            story.append(Spacer(1, 0.12 * cm))
            story.append(Paragraph(_pdf_clean(cxo_brief.get("validity_note", "")), caption_style))
        story.append(Spacer(1, 0.35 * cm))

    # ─── Key Numbers ──────────────────────────────────────────
    story.append(Paragraph("Key Impact Metrics", heading_style))
    metrics_data = [
        ["Units at Risk (Base Case)", "Revenue Impact (Base Case)", "Revenue Impact (Adverse)", "% of Annual Revenue"],
        [
            f"{kn.get('units_at_risk_P50', 0):,.0f} units",
            f"Rs.{kn.get('revenue_impact_P50_inr_cr', 0)} Cr",
            f"Rs.{kn.get('revenue_impact_P90_inr_cr', 0)} Cr",
            f"{kn.get('pct_annual_revenue_P50', 0)}%",
        ]
    ]
    metrics_table = Table(metrics_data, colWidths=[4.25 * cm] * 4)
    metrics_table.setStyle(TableStyle([
        ('FONTNAME',  (0, 0), (-1, 0),  'Helvetica-Bold'),
        ('FONTSIZE',  (0, 0), (-1, -1), 9),
        ('FONTSIZE',  (0, 1), (-1, 1),  11),
        ('TEXTCOLOR', (0, 0), (-1, 0),  MSIL_SILVER),
        ('TEXTCOLOR', (0, 1), (-1, 1),  MSIL_BLUE),
        ('ALIGN',     (0, 0), (-1, -1), 'CENTER'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#f0f4f8")),
        ('GRID',      (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
        ('PADDING',   (0, 0), (-1, -1), 8),
    ]))
    story.append(metrics_table)
    story.append(Spacer(1, 0.12 * cm))
    story.append(Paragraph(percentile_explainer(), body_style))
    story.append(Spacer(1, 0.4 * cm))

    # ─── Radar Chart — Impact by Supply Chain Dimension ───────
    radar_scores = narrative.get("radar_scores", {}) if narrative else {}
    if radar_scores:
        radar_tmp = f"{REPORTS}/tmp_radar_chart.png"
        try:
            make_radar_chart(radar_scores, radar_tmp)
            if os.path.exists(radar_tmp):
                # Place chart left-aligned; right half stays white (breathing room)
                story.append(Image(radar_tmp, width=9.5 * cm, height=8 * cm))
            story.append(Spacer(1, 0.3 * cm))
        except Exception as _re:
            print(f"  WARNING: Radar chart failed: {_re}")

    # ─── Consequence Ribbon — quantified flow ─────────────────
    ribbon = narrative.get("consequence_ribbon", {}) if narrative else {}
    if ribbon and ribbon.get("nodes") and ribbon.get("links"):
        ribbon_tmp = f"{REPORTS}/tmp_consequence_ribbon.png"
        try:
            make_consequence_ribbon_chart(ribbon, ribbon_tmp)
            if os.path.exists(ribbon_tmp):
                story.append(PageBreak())
                story.append(Paragraph("Consequence Ribbon — Where Impact Concentrates", heading_style))
                story.append(Paragraph(_pdf_clean(
                    ribbon.get("subtitle", "Ribbon width is proportional to estimated business impact.") +
                    " Supplier nodes are public-data matches until internal BOM/supplier master confirms exact linkage."
                ), body_style))
                story.append(Spacer(1, 0.12 * cm))
                story.append(Image(ribbon_tmp, width=16.5 * cm, height=9.2 * cm))
                story.append(Spacer(1, 0.35 * cm))
        except Exception as _ribbon_err:
            print(f"  WARNING: Consequence ribbon failed: {_ribbon_err}")

    # ─── Risk Areas Assessed ──────────────────────────────────
    risk_areas = narrative.get("risk_areas", []) if narrative else []
    if risk_areas:
        story.append(Paragraph("Risk Areas Assessed", heading_style))
        _RA_COLORS = {
            "HIGH":   colors.HexColor("#fff0f0"),
            "MEDIUM": colors.HexColor("#fff8ec"),
            "LOW":    colors.HexColor("#f0fff4"),
            "NONE":   colors.HexColor("#f8f9fa"),
        }
        _RA_TEXT = {
            "HIGH":   colors.HexColor("#c0392b"),
            "MEDIUM": colors.HexColor("#d35400"),
            "LOW":    colors.HexColor("#27ae60"),
            "NONE":   MSIL_SILVER,
        }
        _ra_cell = ParagraphStyle('RACell', parent=body_style,
                                  fontSize=7.5, leading=10, spaceAfter=0)
        ra_data = [["Risk Area", "Rating", "Evidence & Reasoning"]]
        for row in risk_areas:
            ra_data.append([
                Paragraph(_pdf_clean(row["area"]), _ra_cell),
                row["rating"],
                Paragraph(_pdf_clean(row["evidence"]), _ra_cell),
            ])
        ra_table = Table(ra_data, colWidths=[4.0*cm, 1.5*cm, 11.5*cm], repeatRows=1)
        ra_style = [
            ('FONTNAME',   (0, 0), (-1, 0),  'Helvetica-Bold'),
            ('FONTSIZE',   (0, 0), (-1, -1), 7.5),
            ('BACKGROUND', (0, 0), (-1, 0),  MSIL_BLUE),
            ('TEXTCOLOR',  (0, 0), (-1, 0),  colors.white),
            ('GRID',       (0, 0), (-1, -1), 0.4, colors.HexColor("#dee2e6")),
            ('VALIGN',     (0, 0), (-1, -1), 'TOP'),
            ('PADDING',    (0, 0), (-1, -1), 5),
        ]
        for i, row in enumerate(risk_areas, start=1):
            r = row["rating"]
            ra_style.append(('BACKGROUND', (0, i), (0, i), colors.HexColor("#f5f7fa")))
            ra_style.append(('BACKGROUND', (1, i), (1, i), _RA_COLORS.get(r, colors.white)))
            ra_style.append(('TEXTCOLOR',  (1, i), (1, i), _RA_TEXT.get(r, colors.black)))
            ra_style.append(('FONTNAME',   (1, i), (1, i), 'Helvetica-Bold'))
        ra_table.setStyle(TableStyle(ra_style))
        story.append(ra_table)
        story.append(Spacer(1, 0.5 * cm))

    # ─── Narrative ────────────────────────────────────────────
    if narrative and "executive_summary" in narrative:
        story.append(Paragraph("Executive Summary", heading_style))
        story.append(Paragraph(_pdf_clean(narrative.get("executive_summary", "")), body_style))
        story.append(Spacer(1, 0.3 * cm))

        # Risk trail — how we got from event to financial impact
        risk_trail = narrative.get("risk_trail", "")
        if risk_trail:
            trail_style = ParagraphStyle(
                "TrailStyle", parent=body_style,
                fontSize=8, leading=11,
                backColor=colors.HexColor("#f0f4f8"),
                borderColor=colors.HexColor("#b0c4d8"),
                borderWidth=0.5, borderPadding=6,
                textColor=colors.HexColor("#2c3e50"),
            )
            trail_lines = [_pdf_clean(l.strip()) for l in risk_trail.split("\n") if l.strip()]
            if trail_lines:
                trail_para = Paragraph("<br/>".join(trail_lines), trail_style)
                story.append(KeepTogether([
                    Spacer(1, 0.2 * cm),
                    Paragraph("<b>How we reached this assessment:</b>", body_style),
                    Spacer(1, 0.1 * cm),
                    trail_para,
                ]))
            story.append(Spacer(1, 0.3 * cm))

        story.append(Paragraph("Impact Assessment", heading_style))
        for para in narrative.get("impact_assessment", "").split("\n\n"):
            if para.strip():
                story.append(Paragraph(_pdf_clean(para.strip()), body_style))
                story.append(Spacer(1, 0.15 * cm))

        # ── Risk Quantification Logic ──────────────────────────
        quant = narrative.get("quant_logic", "")
        if quant:
            story.append(Spacer(1, 0.3 * cm))
            story.append(Paragraph("Risk Quantification — How the Numbers Are Derived", heading_style))
            mono_style = ParagraphStyle(
                "MonoBox", parent=body_style, fontSize=7.8, leading=11,
                fontName="Courier",
                backColor=colors.HexColor("#f8fafc"),
                borderColor=colors.HexColor("#c8d6e8"),
                borderWidth=0.5, borderPadding=7,
                textColor=colors.HexColor("#1a2b3c"),
            )
            # Preformatted preserves newlines and leading-space indentation
            story.append(Preformatted(_pdf_clean(quant), mono_style))
            story.append(Spacer(1, 0.3 * cm))

        # ── Plant & Vehicle Impact ─────────────────────────────
        veh_rows = narrative.get("vehicle_impact", [])
        if veh_rows:
            story.append(Paragraph("Plant & Vehicle Model Impact", heading_style))
            story.append(Paragraph(_pdf_clean(
                "Production at-risk broken down by plant, with the vehicle model lines "
                "affected and corresponding revenue exposure."
            ), body_style))
            story.append(Spacer(1, 0.15 * cm))
            veh_cell = ParagraphStyle("VehicleCell", parent=body_style, fontSize=7.1, leading=8.6, alignment=TA_LEFT)
            veh_hdr = ParagraphStyle("VehicleHdr", parent=veh_cell, fontName="Helvetica-Bold", textColor=colors.white)
            veh_data = [[
                Paragraph("Plant", veh_hdr),
                Paragraph("Models at Risk", veh_hdr),
                Paragraph("Annual<br/>Capacity", veh_hdr),
                Paragraph("Units at Risk<br/>(Base Case)", veh_hdr),
                Paragraph("Capacity<br/>% Exposed", veh_hdr),
                Paragraph("Revenue<br/>Exposure", veh_hdr),
            ]]
            for r in veh_rows:
                veh_data.append([
                    Paragraph(_pdf_clean(r["plant"]), veh_cell),
                    Paragraph(_pdf_clean(r["models"]), veh_cell),
                    Paragraph(f"{r['annual_capacity'] // 1000}K/yr", veh_cell),
                    Paragraph(f"{r['units_at_risk']:,}", veh_cell),
                    Paragraph(f"{r['pct_capacity']:.1f}%", veh_cell),
                    Paragraph(f"Rs.{r['revenue_cr']:,.0f} Cr", veh_cell),
                ])
            veh_table = Table(veh_data, colWidths=[3.1*cm, 5.8*cm, 1.7*cm, 1.9*cm, 1.7*cm, 2.0*cm], repeatRows=1)
            veh_table.setStyle(TableStyle([
                ('FONTNAME',   (0, 0), (-1, 0),  'Helvetica-Bold'),
                ('FONTSIZE',   (0, 0), (-1, -1), 7.5),
                ('BACKGROUND', (0, 0), (-1, 0),  MSIL_BLUE),
                ('TEXTCOLOR',  (0, 0), (-1, 0),  colors.white),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
                ('GRID',       (0, 0), (-1, -1), 0.4, colors.HexColor("#dee2e6")),
                ('ALIGN',      (2, 0), (-1, -1), 'CENTER'),
                ('VALIGN',     (0, 0), (-1, -1), 'TOP'),
                ('PADDING',    (0, 0), (-1, -1), 5),
            ]))
            story.append(veh_table)
            story.append(Spacer(1, 0.4 * cm))

    else:
        story.append(Paragraph("Narrative", heading_style))
        story.append(Paragraph(_pdf_clean(
            f"Event classified as {rating} risk. Estimated revenue exposure: "
            f"Rs.{kn.get('revenue_impact_P50_inr_cr', 0)} Cr (Base Case) to "
            f"Rs.{kn.get('revenue_impact_P90_inr_cr', 0)} Cr (Adverse Scenario)."), body_style))

    story.append(Spacer(1, 0.5 * cm))

    # ─── Supplier Risk Exposure Table ─────────────────────────
    supplier_rows = narrative.get("supplier_impact", []) if narrative else []
    if supplier_rows:
        story.append(Paragraph("Supplier Risk Exposure", heading_style))
        story.append(Paragraph(_pdf_clean(
            "Named suppliers from the MSIL knowledge graph matched against at-risk materials. "
            "Suppliers in the affected geography or with LOW substitutability require immediate action."
        ), body_style))
        story.append(Spacer(1, 0.2 * cm))

        # Cell styles — Paragraph objects ensure long text wraps within column width
        _s_cell = ParagraphStyle('SuppCell', parent=body_style,
                                 fontSize=7.5, leading=10, spaceAfter=0)
        _s_hdr  = ParagraphStyle('SuppHdr',  parent=body_style,
                                 fontSize=7.5, leading=10, spaceAfter=0,
                                 fontName='Helvetica-Bold', textColor=colors.white)
        _s_low  = ParagraphStyle('SuppLow',  parent=body_style,
                                 fontSize=7.5, leading=10, spaceAfter=0,
                                 fontName='Helvetica-Bold',
                                 textColor=colors.HexColor("#c0392b"))

        tbl_data = [[
            Paragraph("Supplier",         _s_hdr),
            Paragraph("Material",         _s_hdr),
            Paragraph("Risk",             _s_hdr),
            Paragraph("Owner / Timing",   _s_hdr),
            Paragraph("Required Action",  _s_hdr),
            Paragraph("Why It Matters",   _s_hdr),
            Paragraph("Proof / Data Gap", _s_hdr),
        ]]
        for r in supplier_rows:
            risk     = r.get("risk", "")
            owner_t  = f"{r.get('owner', '')}<br/>{r.get('timing', '')}"
            proof    = r.get("proof_needed", "")
            if r.get("location"):
                proof = f"{proof} Location proxy: {r.get('location')}."
            tbl_data.append([
                Paragraph(_pdf_clean(r.get("name", "")),                   _s_cell),
                Paragraph(_pdf_clean(r.get("material", "")),               _s_cell),
                Paragraph(_pdf_clean(risk), _s_low if risk == "HIGH" else _s_cell),
                Paragraph(_pdf_clean(owner_t),                              _s_cell),
                Paragraph(_pdf_clean(r.get("action", "")),                 _s_cell),
                Paragraph(_pdf_clean(r.get("why_it_matters", "")),         _s_cell),
                Paragraph(_pdf_clean(proof),                                _s_cell),
            ])

        col_w = [2.8*cm, 1.9*cm, 1.3*cm, 2.3*cm, 3.4*cm, 2.8*cm, 2.5*cm]
        s_table = Table(tbl_data, colWidths=col_w, repeatRows=1)
        style_cmds = [
            ('FONTSIZE',   (0, 0), (-1, -1), 7.5),
            ('BACKGROUND', (0, 0), (-1, 0),  MSIL_BLUE),
            ('GRID',       (0, 0), (-1, -1), 0.4, colors.HexColor("#dee2e6")),
            ('VALIGN',     (0, 0), (-1, -1), 'TOP'),
            ('PADDING',    (0, 0), (-1, -1), 5),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
        ]
        # Background highlights — these work regardless of cell content type
        for i, r in enumerate(supplier_rows, start=1):
            if r.get("geo_exposed"):
                style_cmds.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor("#fff3cd")))
            if r.get("substitutability") == "LOW" or r.get("risk") == "HIGH":
                style_cmds.append(('BACKGROUND', (2, i), (2, i), colors.HexColor("#ffe4e4")))
        s_table.setStyle(TableStyle(style_cmds))
        story.append(s_table)
        story.append(Spacer(1, 0.15 * cm))
        story.append(Paragraph(_pdf_clean(
            "Key: Yellow row = supplier located in affected geography (direct exposure). "
            "RED substitutability = no pre-qualified alternate source — highest escalation priority."
        ), ParagraphStyle("Caption2", parent=body_style, fontSize=7, textColor=colors.HexColor("#555555"))))
        story.append(Spacer(1, 0.4 * cm))

    # ─── Decision Support ─────────────────────────────────────
    decision = scoring_result.get("decision_support", {})
    if decision:
        story.append(Paragraph("Management Decision Support", heading_style))
        story.append(Paragraph(_pdf_clean(
            f"<b>Recommended mode:</b> {decision.get('recommended_mode', 'Monitor')}<br/>"
            f"<b>Confidence:</b> {decision.get('confidence_band', 'MEDIUM')} "
            f"({decision.get('confidence_score', 0)}/100)<br/>"
            f"<b>Decision rule:</b> {decision.get('decision_rule', '')}"),
            body_style,
        ))
        story.append(Spacer(1, 0.2 * cm))

        _cell_style = ParagraphStyle('ActionCell', parent=body_style,
                                        fontSize=7.5, leading=10, spaceAfter=0)
        _hdr_style  = ParagraphStyle('ActionHdr', parent=body_style,
                                        fontSize=7.5, leading=10, spaceAfter=0,
                                        textColor=colors.white, fontName='Helvetica-Bold')
        action_rows = [[
            Paragraph("Owner",   _hdr_style),
            Paragraph("Timing",  _hdr_style),
            Paragraph("Decision / action",  _hdr_style),
            Paragraph("Evidence / trigger", _hdr_style),
        ]]
        for row in decision.get("action_plan", [])[:5]:
            decision_action = row.get("specific action", row.get("action", "")) or ""
            if row.get("decision question"):
                decision_action = f"{row.get('decision question')}<br/>{decision_action}"
            evidence_trigger = row.get("trigger", "") or ""
            if row.get("evidence needed"):
                evidence_trigger = f"Evidence: {row.get('evidence needed')}<br/>Trigger: {evidence_trigger}"
            if row.get("target / exposure"):
                evidence_trigger = f"{evidence_trigger}<br/>Target: {row.get('target / exposure')}"
            action_rows.append([
                Paragraph(_pdf_clean(row.get("owner",   "") or ""), _cell_style),
                Paragraph(_pdf_clean(row.get("timing",  "") or ""), _cell_style),
                Paragraph(_pdf_clean(decision_action), _cell_style),
                Paragraph(_pdf_clean(evidence_trigger), _cell_style),
            ])
        if len(action_rows) > 1:
            action_table = Table(action_rows, colWidths=[2.4 * cm, 2.1 * cm, 6.2 * cm, 6.3 * cm])
            action_table.setStyle(TableStyle([
                ('BACKGROUND',   (0, 0), (-1, 0),  MSIL_BLUE),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
                ('GRID',         (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
                ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING',   (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING',(0, 0), (-1, -1), 5),
                ('LEFTPADDING',  (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(action_table)
            story.append(Spacer(1, 0.4 * cm))

        action_impact = decision.get("action_impact", {})
        impact_rows = action_impact.get("rows", [])
        if impact_rows:
            story.append(Paragraph("Controllable Action Impact", heading_style))
            story.append(Paragraph(_pdf_clean(
                f"<b>Baseline:</b> {action_impact.get('baseline', 'N/A')}<br/>"
                f"<b>Estimated controllable impact:</b> Rs.{action_impact.get('controllable_total_inr_cr', 0):,.1f} Cr<br/>"
                f"<b>Residual after actions:</b> Rs.{action_impact.get('residual_inr_cr', 0):,.1f} Cr<br/>"
                f"{action_impact.get('note', '')}"
            ), body_style))
            story.append(Spacer(1, 0.15 * cm))
            impact_table_rows = [[
                Paragraph("Owner", _hdr_style),
                Paragraph("Controllable lever", _hdr_style),
                Paragraph("Impact if taken", _hdr_style),
                Paragraph("Residual", _hdr_style),
                Paragraph("Rationale", _hdr_style),
            ]]
            for row in impact_rows[:5]:
                impact_table_rows.append([
                    Paragraph(_pdf_clean(row.get("owner", "")), _cell_style),
                    Paragraph(_pdf_clean(row.get("controllable lever", row.get("estimated effect", ""))), _cell_style),
                    Paragraph(_pdf_clean(row.get("impact if taken", "")), _cell_style),
                    Paragraph(_pdf_clean(row.get("residual after action", "")), _cell_style),
                    Paragraph(_pdf_clean(row.get("rationale", "")), _cell_style),
                ])
            impact_table = Table(
                impact_table_rows,
                colWidths=[2.2 * cm, 3.5 * cm, 3.8 * cm, 3.4 * cm, 4.1 * cm],
                repeatRows=1,
            )
            impact_table.setStyle(TableStyle([
                ('BACKGROUND',   (0, 0), (-1, 0),  MSIL_BLUE),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
                ('GRID',         (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
                ('VALIGN',       (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING',   (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING',(0, 0), (-1, -1), 5),
                ('LEFTPADDING',  (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(impact_table)
            story.append(Spacer(1, 0.4 * cm))

        coverage_rows = decision.get("impact_coverage", [])
        if coverage_rows:
            story.append(Paragraph("Full Impact Coverage", heading_style))
            story.append(Paragraph(_pdf_clean(
                "The propagation map shows the active causal path. This checklist shows all layers "
                "scanned by the model, including impacted, watchlist, opportunity, not-material and "
                "data-gap areas."), body_style))
            story.append(Spacer(1, 0.15 * cm))
            cov_cell = ParagraphStyle('CoverageCell', parent=body_style,
                                      fontSize=7.0, leading=9, spaceAfter=0)
            cov_hdr = ParagraphStyle('CoverageHdr', parent=body_style,
                                     fontSize=7.0, leading=9, spaceAfter=0,
                                     textColor=colors.white, fontName='Helvetica-Bold')
            cov_data = [[
                Paragraph("Layer checked", cov_hdr),
                Paragraph("Status", cov_hdr),
                Paragraph("Items checked", cov_hdr),
                Paragraph("Interpretation / next action", cov_hdr),
            ]]
            for row in coverage_rows:
                cov_data.append([
                    Paragraph(_pdf_clean(row.get("Layer checked", "")), cov_cell),
                    Paragraph(_pdf_clean(row.get("Status", "")), cov_cell),
                    Paragraph(_pdf_clean(row.get("Items checked", "")), cov_cell),
                    Paragraph(_pdf_clean(row.get("Interpretation / next action", "")), cov_cell),
                ])
            cov_table = Table(cov_data, colWidths=[3.2 * cm, 2.2 * cm, 5.2 * cm, 6.4 * cm], repeatRows=1)
            cov_table.setStyle(TableStyle([
                ('BACKGROUND',     (0, 0), (-1, 0),  MSIL_BLUE),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
                ('GRID',           (0, 0), (-1, -1), 0.45, colors.HexColor("#dee2e6")),
                ('VALIGN',         (0, 0), (-1, -1), 'TOP'),
                ('TOPPADDING',     (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING',  (0, 0), (-1, -1), 4),
                ('LEFTPADDING',    (0, 0), (-1, -1), 4),
                ('RIGHTPADDING',   (0, 0), (-1, -1), 4),
            ]))
            story.append(cov_table)
            story.append(Spacer(1, 0.4 * cm))

    # The propagation map is appended at the end as a full landscape appendix.
    # Keeping it out of the portrait body avoids clipped labels and missing nodes.

    # ─── Monte Carlo Chart ────────────────────────────────────
    story.append(Paragraph("Probabilistic Impact Distribution", heading_style))
    mc_tmp = f"{REPORTS}/tmp_mc_chart.png"
    make_mc_chart(scoring_result.get("monte_carlo", {}), mc_tmp)
    if os.path.exists(mc_tmp):
        story.append(Image(mc_tmp, width=14 * cm, height=6 * cm))
    story.append(Spacer(1, 0.3 * cm))

    # ─── Plant Impact Table ───────────────────────────────────
    story.append(Paragraph("Plant-Level Risk Exposure", heading_style))
    plant_data = [["Plant", "RSI Score", "% Capacity at Risk", "Units/Month at Risk"]]
    for plant, impact in scoring_result.get("plant_impact", {}).items():
        plant_data.append([
            plant,
            f"{impact.get('adjusted_RSI', 0):.3f}",
            f"{impact.get('pct_capacity_at_risk', 0)}%",
            f"{impact.get('units_at_risk_monthly', 0):,}",
        ])
    plant_table = Table(plant_data, colWidths=[4 * cm, 3 * cm, 4.5 * cm, 5.5 * cm])
    plant_table.setStyle(TableStyle([
        ('FONTNAME',     (0, 0), (-1, 0),  'Helvetica-Bold'),
        ('FONTSIZE',     (0, 0), (-1, -1), 9),
        ('BACKGROUND',   (0, 0), (-1, 0),  MSIL_BLUE),
        ('TEXTCOLOR',    (0, 0), (-1, 0),  colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
        ('GRID',         (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
        ('ALIGN',        (1, 0), (-1, -1), 'CENTER'),
        ('PADDING',      (0, 0), (-1, -1), 6),
    ]))
    story.append(plant_table)
    story.append(Spacer(1, 0.5 * cm))

    # ─── Per-model demand impact (only when demand module is applicable) ──
    di = scoring_result.get("demand_impact", {})
    model_impacts = di.get("model_impacts", {})
    if di.get("applicable") and model_impacts:
        story.append(Paragraph("Customer Demand Impact by Vehicle Model", heading_style))
        demand_dir = di.get("demand_direction", "negative")
        direction_label = "Demand uplift (opportunity)" if demand_dir == "positive" else "Demand reduction (risk)"
        story.append(Paragraph(_pdf_clean(
            f"{direction_label} — {di.get('duration_months', 0)} months duration. "
            f"Total vehicles affected: "
            f"{di.get('demand_uplift_units', di.get('total_units_at_risk', 0)):,}"),
            body_style
        ))
        story.append(Spacer(1, 0.2 * cm))
        # Sort by absolute units affected and keep the table concise.
        sorted_models = sorted(model_impacts.items(), key=lambda x: abs(x[1].get("units_at_risk", 0)), reverse=True)[:12]
        model_data = [["Vehicle Model", "Demand Impact %", "Vehicles Affected", "Sensitivity"]]
        for model_name, mi in sorted_models:
            score = mi.get("demand_impact_score", 0)
            units = mi.get("units_at_risk", 0)
            if abs(score) < 0.001:
                continue
            if score >= 0.10:   sens_label = "High"
            elif score >= 0.05: sens_label = "Medium"
            else:               sens_label = "Low"
            model_data.append([
                _pdf_clean(model_name),
                f"{score * 100:.1f}%",
                f"{int(abs(units)):,}",
                sens_label,
            ])
        if len(model_data) > 1:
            m_table = Table(model_data, colWidths=[5.0 * cm, 3.0 * cm, 4.5 * cm, 4.5 * cm])
            m_table.setStyle(TableStyle([
                ('FONTNAME',       (0, 0), (-1, 0),  'Helvetica-Bold'),
                ('FONTSIZE',       (0, 0), (-1, -1), 9),
                ('BACKGROUND',     (0, 0), (-1, 0),  MSIL_BLUE),
                ('TEXTCOLOR',      (0, 0), (-1, 0),  colors.white),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fa")]),
                ('GRID',           (0, 0), (-1, -1), 0.5, colors.HexColor("#dee2e6")),
                ('ALIGN',          (1, 0), (-1, -1), 'CENTER'),
                ('PADDING',        (0, 0), (-1, -1), 6),
            ]))
            story.append(m_table)
        story.append(Spacer(1, 0.5 * cm))

    # ─── Action Plan + Watchlist ──────────────────────────────
    if narrative and "mitigation_recommendations" in narrative:
        story.append(Paragraph("Action Plan", heading_style))

        section_heading_style = ParagraphStyle(
            "ActionSection", parent=body_style,
            fontSize=9, leading=13,
            fontName="Helvetica-Bold",
            textColor=colors.HexColor("#1a3a5c"),
            spaceAfter=2,
        )
        bullet_style = ParagraphStyle(
            "ActionBullet", parent=body_style,
            fontSize=8.5, leading=12,
            leftIndent=10,
            spaceAfter=3,
        )
        _SECTION_KEYWORDS = (
            "IMMEDIATE ACTIONS",
            "SHORT-TERM ACTIONS",
            "MEDIUM-TERM ACTIONS",
            "LONG-TERM",
        )
        mit_lines = [l.strip() for l in narrative.get("mitigation_recommendations", "").split("\n") if l.strip()]
        idx = 0
        while idx < len(mit_lines):
            stripped = mit_lines[idx]
            if any(stripped.upper().startswith(kw) for kw in _SECTION_KEYWORDS):
                # Keep heading + first bullet together to prevent orphan section headings
                group = [Spacer(1, 0.15 * cm), Paragraph(_pdf_clean(stripped), section_heading_style)]
                idx += 1
                if idx < len(mit_lines) and not any(mit_lines[idx].upper().startswith(kw) for kw in _SECTION_KEYWORDS):
                    group.append(Paragraph(_pdf_clean(mit_lines[idx]), bullet_style))
                    idx += 1
                story.append(KeepTogether(group))
            else:
                story.append(Paragraph(_pdf_clean(stripped), bullet_style))
                idx += 1
        story.append(Spacer(1, 0.3 * cm))

        story.append(Paragraph("Watchlist — Next 30 Days", heading_style))
        for line in narrative.get("watchlist", "").split("\n"):
            if line.strip():
                story.append(Paragraph(_pdf_clean(line.strip()), body_style))
        story.append(Spacer(1, 0.3 * cm))

    # ─── Confidence Disclosure ────────────────────────────────
    story.append(HRFlowable(width="100%", thickness=1, color=MSIL_SILVER))
    story.append(Spacer(1, 0.2 * cm))
    story.append(Paragraph("Confidence & Data Limitations", heading_style))

    if narrative and "confidence_disclosure" in narrative:
        for line in narrative.get("confidence_disclosure", "").split("\n"):
            if line.strip():
                story.append(Paragraph(_pdf_clean(line.strip()), body_style))
                story.append(Spacer(1, 0.05 * cm))
    else:
        story.append(Paragraph(_pdf_clean(
            "This assessment uses public data only: World Bank Commodity Price data, "
            "MCX historical prices, FRED FX rates, BSE production filings, FADA retail data, "
            "and GDELT news events. Supplier relationships are inferred from public disclosures "
            "and may be incomplete. Impact figures are scenario estimates (Optimistic / Base Case / Adverse), not "
            "verified actuals. Accuracy improves significantly with: SIAM model-level data "
            "(Rs.4,400/month), Bloomberg commodity terminal, internal MSIL inventory buffer data, "
            "and confirmed Tier-2 supplier locations."), body_style))

    story.append(Spacer(1, 0.3 * cm))
    story.append(Paragraph(
        f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | "
        f"Data: Public sources only | "
        f"System: MSIL Supply Chain Intelligence System",
        caption_style))

    doc.build(story)

    appendix_path = None
    prop_tmp = None
    if reasoning:
        try:
            prop_tmp = f"{REPORTS}/tmp_prop_chart.png"
            appendix_path = f"{REPORTS}/tmp_prop_appendix.pdf"
            make_propagation_chart(reasoning, prop_tmp)
            _build_propagation_appendix(reasoning, appendix_path, prop_tmp)
            _merge_pdfs([main_pdf_path, appendix_path], output_path)
        except Exception as _ann_err:
            import traceback
            print(f"  WARNING: Annexure generation failed: {_ann_err}")
            traceback.print_exc()
            if main_pdf_path != output_path and os.path.exists(main_pdf_path):
                with open(main_pdf_path, "rb") as src, open(output_path, "wb") as dst:
                    dst.write(src.read())

    # Clean up temp files after build
    _radar_tmp = f"{REPORTS}/tmp_radar_chart.png"
    _ribbon_tmp = f"{REPORTS}/tmp_consequence_ribbon.png"
    for _tmp in [mc_tmp, _radar_tmp, _ribbon_tmp, prop_tmp, appendix_path, main_pdf_path if main_pdf_path != output_path else None]:
        if not _tmp:
            continue
        if os.path.exists(_tmp):
            try: os.remove(_tmp)
            except: pass
    return output_path


def generate_full_report(event_dict: dict, use_llm: bool = False) -> str:
    """End-to-end: event → score → narrative → PDF."""
    from scoring_engine import score_event_with_forecast

    print("Step 1/3: Running scoring engine...")
    result = score_event_with_forecast(event_dict)

    print("Step 2/3: Generating narrative (template_v1 engine)...")
    from narrative_engine import generate_narrative
    narrative = generate_narrative(result)
    if use_llm and os.environ.get("ANTHROPIC_API_KEY"):
        print("         LLM override available — switch to 37_llm_narrative.py for v2.")

    print("Step 3/3: Building PDF...")
    event_slug = event_dict.get("event_type", "event").replace("_", "-")
    date_slug  = datetime.today().strftime("%Y%m%d")
    out_path   = f"{REPORTS}/MSIL_SC_Assessment_{event_slug}_{date_slug}.pdf"

    build_pdf(result, narrative, out_path)
    print(f"PDF saved: {out_path}")
    return out_path


# Alias so 39_e2e_test.py can import from board_pdf
generate_full_report = generate_full_report


if __name__ == "__main__":
    test_event = {
        "event_description": "Iran-Israel armed conflict escalates; Strait of Hormuz at risk",
        "event_type": "armed_conflict",
        "affected_geography": "Middle East",
        "affected_commodity": "crude_oil",
        "event_date": "2026-05-01",
        "severity": "HIGH",
        "expected_duration_weeks": 8,
    }
    path = generate_full_report(test_event, use_llm=bool(os.environ.get("ANTHROPIC_API_KEY")))
    size_kb = os.path.getsize(path) / 1024
    print(f"Report: {path}")
    print(f"File size: {size_kb:.0f} KB")
