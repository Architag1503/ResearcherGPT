"""IEEE Figure, Diagram & TikZ Manager (bounded column sizing, bottom captions)."""

from __future__ import annotations

import base64
import hashlib
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from .schema import FigureAsset


def escape_tikz_label(text: str) -> str:
    clean = re.sub(r"<[^>]+>", " ", str(text or "")).replace("\t", " ")
    clean = re.sub(r"\s+", " ", clean).strip()
    for ch, rep in [
        ("\\", ""),
        ("&", r"\&"),
        ("%", r"\%"),
        ("_", r"\_"),
        ("#", r"\#"),
        ("$", r"\$"),
        ("{", "("),
        ("}", ")"),
        ("^", r"\textasciicircum{}"),
    ]:
        clean = clean.replace(ch, rep)
    # Wrap long labels onto multiple TikZ lines for compact column width
    if len(clean) > 22 and "\\\\" not in clean:
        words = clean.split()
        lines: List[str] = []
        cur: List[str] = []
        for w in words:
            if sum(len(x) for x in cur) + len(w) + len(cur) > 20 and cur:
                lines.append(" ".join(cur))
                cur = [w]
            else:
                cur.append(w)
        if cur:
            lines.append(" ".join(cur))
        clean = r"\\".join(lines[:3])
    return clean


def ascii_diagram_to_tikz(ascii_text: str) -> Tuple[str, bool]:
    """
    Convert ASCII flowchart box-drawing grids (e.g. `┌────┐ -> ┌────┐`) cleanly to TikZ.
    Returns (tikz_code, span_two_columns).
    """
    raw_lines = [line.rstrip() for line in ascii_text.splitlines() if line.strip()]
    if not raw_lines:
        return "", False

    # Reconstruct multi-line Unicode boxes: boxes delimited by ┌...┐ and └...┘ or `[Label]`
    nodes: List[Dict[str, object]] = []
    connections: List[Tuple[str, str]] = []

    # First check bracketed `[Node]` pattern
    bracket_found = False
    for r_idx, line in enumerate(raw_lines):
        for m in re.finditer(r"\[([^\[\]\n]{2,50})\]", line):
            bracket_found = True
            nid = f"n{len(nodes)}"
            nodes.append({"id": nid, "label": m.group(1).strip(), "row": r_idx, "start": m.start(), "end": m.end()})

    if not bracket_found:
        # Parse Unicode box cells between ┌...┐ and └...┘ (allowing junction glyphs ┬┴▼▲┼)
        active_boxes: List[Dict[str, object]] = []
        for r_idx, line in enumerate(raw_lines):
            for m in re.finditer(r"┌[─┬┴▼▲┼]+┐", line):
                active_boxes.append(
                    {"c0": m.start(), "c1": m.end() - 1, "r0": r_idx, "lines": [], "closed": False}
                )
            for b in active_boxes:
                if int(b["r0"]) < r_idx and not b["closed"]:
                    c0, c1 = int(b["c0"]), int(b["c1"])
                    if len(line) > c0:
                        seg = line[c0 : min(len(line), c1 + 1)]
                        if "└" in seg and "┘" in seg:
                            label = " ".join(str(x).strip() for x in b["lines"] if str(x).strip())
                            if label:
                                nid = f"n{len(nodes)}"
                                nodes.append(
                                    {
                                        "id": nid,
                                        "label": label,
                                        "row": int(b["r0"]),
                                        "row_end": r_idx,
                                        "start": c0,
                                        "end": c1,
                                    }
                                )
                            b["closed"] = True
                        elif "│" in seg:
                            inner = seg.replace("│", " ").strip()
                            if inner:
                                b["lines"].append(inner)
            active_boxes = [b for b in active_boxes if not b["closed"]]

    if not nodes:
        return "", False

    for n in nodes:
        n.setdefault("row_end", int(n["row"]))

    # Organize nodes into visual horizontal tiers by vertical span overlap (so 1-row staggered arrows stay in same tier)
    nodes_sorted_v = sorted(nodes, key=lambda x: (int(x["row"]), int(x["start"])))
    tier_nodes: List[List[Dict[str, object]]] = []
    tier_bounds: List[Tuple[int, int]] = []
    for n in nodes_sorted_v:
        nr0, nr1 = int(n["row"]), int(n["row_end"])
        placed = False
        for idx_t, (tr0, tr1) in enumerate(tier_bounds):
            if nr0 <= tr1 and nr1 >= tr0:
                tier_nodes[idx_t].append(n)
                tier_bounds[idx_t] = (min(tr0, nr0), max(tr1, nr1))
                placed = True
                break
        if not placed:
            tier_nodes.append([n])
            tier_bounds.append((nr0, nr1))

    for row_list in tier_nodes:
        row_list.sort(key=lambda x: int(x["start"]))

    # Connect nodes accurately: only add horizontal/vertical edges supported by explicit ASCII connectors
    for t_i, row_list in enumerate(tier_nodes):
        tr0, tr1 = tier_bounds[t_i]
        # Horizontal edges within tier
        for c_i in range(len(row_list) - 1):
            left_n, right_n = row_list[c_i], row_list[c_i + 1]
            c_left = int(left_n["end"]) + 1
            c_right = int(right_n["start"])
            if c_right <= c_left:
                continue
            seg_between = ""
            for rl in raw_lines[tr0 : min(len(raw_lines), tr1 + 1)]:
                seg_between += rl[c_left:c_right]
            if any(tok in seg_between for tok in ("<", "◄", ">", "►", "─", "--")):
                if "<" in seg_between or "◄" in seg_between:
                    connections.append((str(right_n["id"]), str(left_n["id"])))
                else:
                    connections.append((str(left_n["id"]), str(right_n["id"])))

        # Vertical / fan-out edges to next tier (strictly validated by vertical stem glyphs)
        if t_i + 1 < len(tier_nodes):
            next_list = tier_nodes[t_i + 1]
            ntr0, _ = tier_bounds[t_i + 1]
            inter_lines = raw_lines[tr1 : min(len(raw_lines), ntr0 + 1)]
            added_vert = False
            for s in row_list:
                s0, s1 = int(s["start"]), int(s["end"])
                for d in next_list:
                    d0, d1 = int(d["start"]), int(d["end"])
                    overlap0, overlap1 = max(s0, d0), min(s1, d1)
                    if overlap1 >= overlap0:
                        stem_chars = "".join(
                            ln[overlap0 : overlap1 + 1]
                            for ln in inter_lines[1:-1] if len(ln) > overlap0
                        )
                        border_chars = (
                            (inter_lines[0][overlap0 : overlap1 + 1] if inter_lines and len(inter_lines[0]) > overlap0 else "")
                            + (inter_lines[-1][overlap0 : overlap1 + 1] if inter_lines and len(inter_lines[-1]) > overlap0 else "")
                        )
                        if any(ch in stem_chars for ch in ("│", "▼", "▲", "|", "v")) or (
                            len(inter_lines) <= 2 and any(ch in border_chars for ch in ("┬", "┴", "▼", "▲"))
                        ):
                            connections.append((str(s["id"]), str(d["id"])))
                            added_vert = True
            # Explicit 1 -> N broadcast via horizontal splitter bar (`┬`) between 1 parent and multiple children
            if not added_vert and len(row_list) == 1 and len(next_list) >= 1:
                splitter_row = "\n".join(inter_lines)
                if "┬" in splitter_row or "│" in splitter_row or "▼" in splitter_row:
                    for nxt in next_list:
                        connections.append((str(row_list[0]["id"]), str(nxt["id"])))
            elif not added_vert and len(row_list) > 1 and len(next_list) == 1:
                d = next_list[0]
                d0, d1 = int(d["start"]), int(d["end"])
                for s in row_list:
                    s0, s1 = int(s["start"]), int(s["end"])
                    ov0, ov1 = max(s0, d0), min(s1, d1)
                    if ov1 >= ov0 and any(
                        any(ch in ln[ov0 : ov1 + 1] for ch in ("│", "▼", "|"))
                        for ln in inter_lines if len(ln) > ov0
                    ):
                        connections.append((str(s["id"]), str(d["id"])))

    n_count = len(nodes)
    max_cols = max((len(t) for t in tier_nodes), default=1)
    span_two_col = n_count >= 5 or max_cols >= 3

    tikz = [
        r"\begin{tikzpicture}[",
        r"  nodebox/.style={draw=black!80, fill=black!3, rectangle, rounded corners=2pt, minimum width=2.3cm, minimum height=0.80cm, align=center, font=\scriptsize, thick},",
        r"  arrow/.style={->, >=stealth, thick, draw=black!80}",
        r"]",
    ]

    for t_i, row_list in enumerate(tier_nodes):
        k = len(row_list)
        y = -t_i * 1.65
        for c_i, n in enumerate(row_list):
            x = (c_i - (k - 1) / 2.0) * 3.25 if k > 1 else 0.0
            lbl = escape_tikz_label(str(n["label"]))
            tikz.append(f"\\node ({n['id']}) [nodebox] at ({x:.2f}, {y:.2f}) {{{lbl}}};")

    seen_conn = set()
    for u, v in connections:
        if u != v and (u, v) not in seen_conn:
            seen_conn.add((u, v))
            tikz.append(f"\\draw [arrow] ({u}) -- ({v});")

    tikz.append(r"\end{tikzpicture}")
    return "\n".join(tikz), span_two_col


def mermaid_to_tikz(mermaid_code: str) -> Tuple[str, bool]:
    """Convert Mermaid flowchart/graph code cleanly to bounded TikZ diagram."""
    lines = [ln.strip() for ln in mermaid_code.splitlines() if ln.strip()]
    if not lines:
        return "", False

    nodes: Dict[str, str] = {}
    edges: List[Tuple[str, str, str]] = []

    for ln in lines:
        if re.match(r"^(graph|flowchart|subgraph|end|style|classDef)\b", ln, re.I):
            continue
        # Parse node definitions like A[Text] or B(Text)
        for m in re.finditer(r"([A-Za-z0-9_]+)\s*(?:\[([^\]]+)\]|\(([^)]+)\)|\{([^}]+)\})", ln):
            nid = m.group(1)
            lbl = m.group(2) or m.group(3) or m.group(4) or nid
            nodes[nid] = lbl.strip()
        # Parse edges A --> B or A -->|lbl| B
        for m in re.finditer(r"([A-Za-z0-9_]+)(?:\[[^\]]+\]|\([^)]+\))?\s*--+[->]+\s*(?:\|([^|]+)\|)?\s*([A-Za-z0-9_]+)(?:\[[^\]]+\]|\([^)]+\))?", ln):
            u, elbl, v = m.group(1), (m.group(2) or "").strip(), m.group(3)
            nodes.setdefault(u, u)
            nodes.setdefault(v, v)
            edges.append((u, v, elbl))

    if not nodes:
        return "", False

    # Compute topological layer depths
    layer = {k: 0 for k in nodes}
    for _ in range(len(nodes)):
        for u, v, _ in edges:
            if layer[v] <= layer[u]:
                layer[v] = layer[u] + 1

    is_top_down = any(re.match(r"^(?:graph|flowchart)\s+(?:TD|TB)\b", ln, re.I) for ln in lines)

    groups: Dict[int, List[str]] = {}
    for k, lyr in layer.items():
        groups.setdefault(lyr, []).append(k)

    max_layer = max(groups.keys()) if groups else 0
    max_parallel = max((len(v) for v in groups.values()), default=1)
    span_two_col = (max_parallel >= 3) if is_top_down else (max_layer >= 3 or len(nodes) >= 5)

    tikz = [
        r"\begin{tikzpicture}[",
        r"  nodebox/.style={draw=black!80, fill=black!3, rectangle, rounded corners=2pt, minimum width=2.1cm, minimum height=0.75cm, align=center, font=\scriptsize, thick},",
        r"  arrow/.style={->, >=stealth, thick, draw=black!80}",
        r"]",
    ]
    for lyr, nids in sorted(groups.items()):
        k = len(nids)
        for i, nid in enumerate(nids):
            if is_top_down:
                x = (i - (k - 1) / 2.0) * 3.15 if k > 1 else 0.0
                y = -lyr * 1.45
            else:
                x = lyr * 3.35
                y = (i - (k - 1) / 2.0) * 1.65 if k > 1 else 0.0
            tikz.append(f"\\node ({nid}) [nodebox] at ({x:.2f}, {y:.2f}) {{{escape_tikz_label(nodes[nid])}}};")

    seen_edges = set()
    for u, v, elbl in edges:
        if (u, v) in seen_edges:
            continue
        seen_edges.add((u, v))
        elbl_clean = escape_tikz_label(elbl)
        mid = f" node[above, font=\\tiny] {{{elbl_clean}}}" if elbl_clean else ""
        if layer[u] < layer[v]:
            tikz.append(f"\\draw [arrow] ({u}) --{mid} ({v});")
        elif layer[u] == layer[v]:
            tikz.append(f"\\draw [arrow] ({u}) to[bend left=20]{mid} ({v});")
        else:
            tikz.append(f"\\draw [arrow] ({u}) to[bend right=25]{mid} ({v});")

    tikz.append(r"\end{tikzpicture}")
    return "\n".join(tikz), span_two_col


def resolve_local_image_asset(raw_src: str, extra_dirs: Optional[List[Path]] = None) -> Optional[Path]:
    """Locate an image file on disk or decode a base64 URI into uploads cache."""
    if not raw_src:
        return None
    if raw_src.startswith("data:image"):
        try:
            _, b64 = raw_src.split(",", 1)
            img_bytes = base64.b64decode(b64)
            digest = hashlib.md5(img_bytes).hexdigest()[:12]
            out_dir = Path("uploads")
            out_dir.mkdir(parents=True, exist_ok=True)
            target = out_dir / f"img_{digest}.png"
            if not target.exists():
                target.write_bytes(img_bytes)
            return target.resolve()
        except Exception:
            return None

    clean_name = os.path.basename(raw_src.split("?")[0])
    candidates = [
        Path(raw_src),
        Path("uploads") / clean_name,
        Path("ai-service") / "uploads" / clean_name,
        Path("server") / "uploads" / clean_name,
        Path(__file__).resolve().parent.parent.parent / "uploads" / clean_name,
        Path(__file__).resolve().parent.parent.parent.parent / "server" / "uploads" / clean_name,
    ]
    if extra_dirs:
        for d in extra_dirs:
            candidates.append(d / clean_name)

    for c in candidates:
        if c.exists() and c.is_file():
            return c.resolve()
    return None


def render_figure_latex(
    fig: FigureAsset,
    escape_fn,
    *,
    resolved_filename: Optional[str] = None,
) -> str:
    r"""
    Render an IEEE-compliant figure or figure* environment.
    Rules enforced:
    - Caption ALWAYS comes AFTER graphic (`caption_position: bottom`).
    - Scale bounded cleanly to `\columnwidth` or `\textwidth` (preserving aspect ratio via `!`).
    """
    env = "figure*" if fig.span_two_columns else "figure"
    cap_escaped = escape_fn(fig.caption.rstrip(".") + ".")
    label = fig.label or f"fig:{fig.fig_id}"

    lines = [f"\\begin{{{env}}}[{fig.placement or '!t'}]", r"\centering"]

    if fig.tikz_code:
        width_expr = r"0.92\textwidth" if fig.span_two_columns else r"0.94\columnwidth"
        lines.append(f"\\resizebox{{{width_expr}}}{{!}}{{")
        lines.append(fig.tikz_code.strip())
        lines.append("}")
    elif resolved_filename:
        width_expr = f"{min(max(fig.width_ratio, 0.5), 0.96):.2f}" + (
            r"\textwidth" if fig.span_two_columns else r"\columnwidth"
        )
        lines.append(f"\\includegraphics[width={width_expr},keepaspectratio]{{{resolved_filename}}}")
    else:
        return ""

    lines.append(f"\\caption{{{cap_escaped}}}")
    lines.append(f"\\label{{{label}}}")
    lines.append(f"\\end{{{env}}}")
    return "\n".join(lines)
