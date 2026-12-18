import os
import re
import json
import requests
from typing import Dict, Any, List, Optional
import networkx as nx
from neo4j import GraphDatabase

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "research_password_123")

class Neo4jClient:
    def __init__(self):
        self.driver = None
        self.in_memory_graphs: Dict[str, Dict[str, Any]] = {}
        try:
            self.driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
            self.driver.verify_connectivity()
            print("Connected to Neo4j graph database.")
        except Exception as e:
            print(f"Neo4j connectivity failed: {str(e)}. Falling back to local NetworkX structures.")
            self.driver = None

    def close(self):
        if self.driver:
            self.driver.close()

    def sync_graph(self, project_id: str, nodes: List[Dict[str, Any]], links: List[Dict[str, Any]]):
        self.in_memory_graphs[project_id] = {
            "nodes": [dict(n) for n in nodes],
            "links": [dict(l) for l in links],
        }
        if not self.driver:
            return
        
        query_delete = "MATCH (n {projectId: $projectId}) DETACH DELETE n"
        query_create_node = """
        MERGE (n:Entity {id: $id, projectId: $projectId})
        SET n.label = $label, n.type = $type, n.val = $val
        """
        query_create_link = """
        MATCH (s:Entity {id: $sourceId, projectId: $projectId})
        MATCH (t:Entity {id: $targetId, projectId: $projectId})
        MERGE (s)-[r:RELATION {label: $label}]->(t)
        """
        
        try:
            with self.driver.session() as session:
                # Delete existing project sub-graph
                session.run(query_delete, projectId=project_id)
                
                # Write nodes
                for n in nodes:
                    session.run(query_create_node, id=n["id"], projectId=project_id, label=n["label"], type=n["type"], val=n.get("val", 1))
                
                # Write links
                for l in links:
                    session.run(query_create_link, sourceId=l["source"], targetId=l["target"], projectId=project_id, label=l["label"])
                    
            print(f"Synced {len(nodes)} nodes and {len(links)} edges to Neo4j.")
        except Exception as e:
            print(f"Neo4j sync transaction failed: {e}")

    def query_papers_by_terms(self, project_id: str, words: List[str]) -> List[str]:
        if not words:
            return []
        word_set = {w.strip().lower() for w in words if w and w.strip()}
        if self.driver:
            query_cypher = """
            MATCH (e:Entity {projectId: $projectId})
            WHERE toLower(e.label) IN $words AND NOT e.type = 'paper'
            MATCH (e)-[:RELATION]-(p:Entity {type: 'paper', projectId: $projectId})
            RETURN DISTINCT p.id as paperId
            """
            paper_ids = []
            try:
                with self.driver.session() as session:
                    res = session.run(query_cypher, projectId=project_id, words=list(word_set))
                    for record in res:
                        p_id = record["paperId"]
                        if p_id.startswith("paper_"):
                            paper_ids.append(p_id.replace("paper_", ""))
                        else:
                            paper_ids.append(p_id)
                return paper_ids
            except Exception as e:
                print(f"[graph_service] KG search failed: {e}")

        # In-memory NetworkX / graph fallback
        graph_data = self.in_memory_graphs.get(project_id)
        if not graph_data:
            return []
        nodes_by_id = {n["id"]: n for n in graph_data.get("nodes", []) if "id" in n}
        matching_entities = {
            nid for nid, node in nodes_by_id.items()
            if node.get("type") != "paper" and any(w in str(node.get("label", "")).lower() for w in word_set)
        }
        if not matching_entities:
            return []
        paper_ids = []
        for link in graph_data.get("links", []):
            src, tgt = link.get("source"), link.get("target")
            if src in matching_entities and nodes_by_id.get(tgt, {}).get("type") == "paper":
                paper_ids.append(tgt.replace("paper_", ""))
            elif tgt in matching_entities and nodes_by_id.get(src, {}).get("type") == "paper":
                paper_ids.append(src.replace("paper_", ""))
        return list(dict.fromkeys(paper_ids))

neo4j_client = Neo4jClient()

def _extract_user_key(user_api_keys: Optional[Dict[str, str]], *names: str) -> Optional[str]:
    if not user_api_keys or not isinstance(user_api_keys, dict):
        return None
    for name in names:
        val = user_api_keys.get(name)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def extract_graph_gemini(
    paper_title: str,
    abstract: str,
    user_api_keys: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    # Strictly use ONLY user-provided API keys (never personal .env keys)
    gemini_key = _extract_user_key(user_api_keys, "gemini", "geminiApiKey", "GEMINI_API_KEY")
    if not gemini_key or "your_gemini_api_key" in gemini_key:
        return {}

    preferred = os.getenv("GEMINI_MODEL")
    models_to_try = [preferred] if preferred else []
    for m in ["gemini-2.5-flash", "gemini-flash-latest", "gemini-flash-lite-latest"]:
        if m not in models_to_try:
            models_to_try.append(m)

    headers = {"Content-Type": "application/json"}
    
    prompt = f"""
    Analyze the following research paper title and abstract:
    Title: {paper_title}
    Abstract: {abstract}
    
    Extract key scientific entities and semantic relationships between them.
    Entities should belong to these types: paper, author, institution, method, dataset, concept, technology, metric, result.
    Relationships can be: authored_by, affiliated_with, uses, improves, compares, evaluated_on, achieves, references, relates_to.
    
    Format the output strictly as a JSON object with:
    1. "entities": list of objects with keys: "id" (unique lowercase string), "label" (display name), "type" (entity type).
    2. "relations": list of objects with keys: "source" (entity id), "target" (entity id), "label" (relationship type).
    
    Only output the JSON object, no markdown code block backticks.
    """

    payload = {
        "contents": [{"parts": [{"text": prompt}]}]
    }

    from services.token_tracker import report_token_usage, estimate_tokens_from_text
    for gemini_model in models_to_try:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent?key={gemini_key}"
            res = requests.post(url, headers=headers, json=payload, timeout=12)
            if res.status_code == 200:
                res_data = res.json()
                text = res_data["candidates"][0]["content"]["parts"][0]["text"].strip()
                meta = res_data.get("usageMetadata") or {}
                p_tok = meta.get("promptTokenCount") or estimate_tokens_from_text(prompt)
                c_tok = meta.get("candidatesTokenCount") or estimate_tokens_from_text(text)
                report_token_usage("gemini", model=gemini_model, prompt_tokens=p_tok, completion_tokens=c_tok, total_tokens=meta.get("totalTokenCount") or (p_tok + c_tok), operation="Knowledge Graph Extraction")
                if text.startswith("```json"):
                    text = text.replace("```json", "").replace("```", "").strip()
                elif text.startswith("```"):
                    text = text.replace("```", "").strip()
                return json.loads(text)
        except Exception as e:
            print(f"[graph_service] Fast fallback from Gemini graph extraction on {gemini_model}: {e}")
    return {}

def _slugify_entity(prefix: str, text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_")
    return f"{prefix}_{cleaned[:60]}" if cleaned else f"{prefix}_unknown"


def _split_clean_items(raw: str) -> List[str]:
    if not raw:
        return []
    parts = re.split(r"[,;/]|(?:\band\b)", raw)
    items = []
    for part in parts:
        val = part.strip(" .:-")
        if len(val) >= 2 and val.lower() not in {"n/a", "na", "none", "unknown", "unknown author"}:
            items.append(val)
    return items


def extract_entities_heuristics(paper: Dict[str, Any]) -> Dict[str, List[str]]:
    title = paper.get("title", "") or ""
    abstract = paper.get("abstract", "") or ""
    authors = paper.get("authors", []) or []
    meta = paper.get("metadata") or {}

    entities: Dict[str, List[str]] = {
        "authors": [str(a).strip() for a in authors if str(a).strip() and str(a).strip().lower() != "unknown author"],
        "methods": [],
        "datasets": [],
        "keywords": [],
        "metrics": [],
    }

    # Parse structured metadata & structured literature-review abstracts
    if isinstance(meta, dict):
        if meta.get("method"):
            entities["methods"].extend(_split_clean_items(str(meta.get("method")))[:3])
        if meta.get("dataset"):
            entities["datasets"].extend(_split_clean_items(str(meta.get("dataset")))[:3])
        if meta.get("accuracy"):
            entities["metrics"].append(str(meta.get("accuracy")).strip())

    method_match = re.search(r"Method:\s*([^.]+)", abstract, re.IGNORECASE)
    if method_match:
        entities["methods"].extend(_split_clean_items(method_match.group(1))[:3])

    dataset_match = re.search(r"Dataset:\s*([^.]+)", abstract, re.IGNORECASE)
    if dataset_match:
        entities["datasets"].extend(_split_clean_items(dataset_match.group(1))[:3])

    combined_text = f"{title} {abstract}"
    method_keywords = [
        "ResNet", "Transformer", "BERT", "GPT-3", "GPT-4", "LSTM", "CNN", "RNN",
        "Random Forest", "SVM", "Gradient Boosting", "Autoencoder", "Diffusion Model",
        "Retrieval-Augmented Generation", "RAG", "GraphRAG", "LangGraph", "Fine-Tuning",
        "Reinforcement Learning", "Multi-Agent", "Knowledge Graph", "Attention", "LoRA",
        "Chain-of-Thought", "ReAct", "BGE", "BM25", "Reciprocal Rank Fusion", "HNSW"
    ]
    for mk in method_keywords:
        if re.search(r'\b' + re.escape(mk) + r'\b', combined_text, re.IGNORECASE):
            entities["methods"].append(mk)

    dataset_keywords = [
        "MNIST", "ImageNet", "CIFAR-10", "SST-2", "GLUE", "SQuAD", "CoLA", "COCO",
        "IMDb", "Wikipedia", "Common Crawl", "LlamaIndex", "PubMed", "arXiv",
        "HotpotQA", "Natural Questions", "MS MARCO", "MMLU", "GSM8K", "OpenAlex"
    ]
    for dk in dataset_keywords:
        if re.search(r'\b' + re.escape(dk) + r'\b', combined_text, re.IGNORECASE):
            entities["datasets"].append(dk)

    concept_keywords = [
        "Deep Learning", "Natural Language Processing", "Computer Vision",
        "Graph Neural Networks", "Agentic Workflow", "Self-Supervised Learning",
        "Semantic Search", "Vector Embeddings", "Zero-Shot Learning",
        "Hallucination Mitigation", "Fact Verification", "Information Retrieval",
        "Large Language Models", "State Synchronization", "Citation Grounding"
    ]
    for ck in concept_keywords:
        if re.search(r'\b' + re.escape(ck) + r'\b', combined_text, re.IGNORECASE):
            entities["keywords"].append(ck)

    # Extract significant capitalized domain phrases from title when concepts/methods are sparse
    if not entities["keywords"] and title:
        stop_words = {"the", "and", "for", "with", "from", "using", "based", "study", "analysis", "approach", "system", "framework", "paper", "via", "into"}
        title_words = [
            w.strip(".,:;()[]") for w in title.split()
            if len(w.strip(".,:;()[]")) > 4 and w.strip(".,:;()[]").lower() not in stop_words
        ]
        for w in title_words[:3]:
            entities["keywords"].append(w)

    for key in entities:
        if isinstance(entities[key], list):
            seen = set()
            deduped = []
            for item in entities[key]:
                norm = item.strip().lower()
                if norm and norm not in seen:
                    seen.add(norm)
                    deduped.append(item.strip())
            entities[key] = deduped[:6]

    return entities

ENTITY_TYPE_CONFIG = {
    "paper": {"color": "#6366f1", "val": 4},
    "author": {"color": "#10b981", "val": 2.5},
    "method": {"color": "#f59e0b", "val": 3},
    "dataset": {"color": "#ec4899", "val": 2.5},
    "concept": {"color": "#06b6d4", "val": 2},
    "technology": {"color": "#8b5cf6", "val": 2.5},
    "metric": {"color": "#14b8a6", "val": 2},
    "result": {"color": "#22c55e", "val": 2},
    "institution": {"color": "#3b82f6", "val": 2.5},
    "keyword": {"color": "#06b6d4", "val": 2}
}

_paper_graph_cache: Dict[str, Any] = {}

def build_project_graph(
    project_id: str,
    papers: List[Dict[str, Any]],
    user_api_keys: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    G = nx.DiGraph()
    nodes: Dict[str, Dict[str, Any]] = {}
    canonical_map: Dict[tuple, str] = {}

    def ensure_node(node_id: str, label: str, ent_type: str, default_val: Optional[float] = None) -> str:
        norm_type = (ent_type or "concept").lower().strip()
        if norm_type not in ENTITY_TYPE_CONFIG:
            norm_type = "concept"
        clean_label = str(label or node_id or "Entity").strip()[:120]
        canon_key = (norm_type, clean_label.lower())
        if canon_key in canonical_map:
            return canonical_map[canon_key]
        cfg = ENTITY_TYPE_CONFIG.get(norm_type, {"color": "#06b6d4", "val": 2})
        final_id = node_id if node_id not in nodes else _slugify_entity(norm_type, clean_label)
        nodes[final_id] = {
            "id": final_id,
            "label": clean_label,
            "type": norm_type,
            "val": default_val if default_val is not None else cfg["val"],
            "color": cfg["color"]
        }
        canonical_map[canon_key] = final_id
        return final_id

    for paper in papers:
        paper_id = paper["_id"]
        paper_title = paper.get("title", "Untitled Paper")
        abstract = paper.get("abstract", "")

        # Add Paper Node
        p_node_id = f"paper_{paper_id}"
        nodes[p_node_id] = {
            "id": p_node_id,
            "label": str(paper_title)[:120],
            "type": "paper",
            "val": 4,
            "color": "#6366f1"
        }

        # Query user's Gemini for rich KG entities with caching
        pid_str = str(paper_id)
        if pid_str in _paper_graph_cache:
            gemini_graph = _paper_graph_cache[pid_str]
        else:
            gemini_graph = extract_graph_gemini(paper_title, abstract, user_api_keys=user_api_keys)
            if gemini_graph and gemini_graph.get("entities"):
                _paper_graph_cache[pid_str] = gemini_graph

        if gemini_graph and gemini_graph.get("entities"):
            local_id_map: Dict[str, str] = {}
            for ent in gemini_graph["entities"]:
                if not isinstance(ent, dict):
                    continue
                raw_id = str(ent.get("id") or ent.get("label") or ent.get("name") or "").strip()
                if not raw_id or raw_id == p_node_id:
                    continue
                ent_type = str(ent.get("type", "concept")).lower().strip()
                ent_label = str(ent.get("label") or ent.get("name") or raw_id).strip()
                # Skip duplicate paper node pointing to itself
                if ent_type == "paper" and ent_label.lower() == str(paper_title).lower():
                    local_id_map[raw_id] = p_node_id
                    local_id_map[ent_label.lower()] = p_node_id
                    continue
                canon_id = ensure_node(_slugify_entity(ent_type, ent_label), ent_label, ent_type)
                local_id_map[raw_id] = canon_id
                local_id_map[ent_label.lower()] = canon_id
                rel_name = "authored_by" if ent_type == "author" else "implements" if ent_type == "method" else "evaluates_on" if ent_type == "dataset" else "relates_to"
                G.add_edge(p_node_id, canon_id, label=rel_name)

            # Add internal relations extracted by Gemini
            for rel in gemini_graph.get("relations", []):
                if not isinstance(rel, dict):
                    continue
                raw_src = str(rel.get("source") or "").strip()
                raw_tgt = str(rel.get("target") or "").strip()
                src = local_id_map.get(raw_src) or local_id_map.get(raw_src.lower()) or (raw_src if raw_src in nodes else None)
                tgt = local_id_map.get(raw_tgt) or local_id_map.get(raw_tgt.lower()) or (raw_tgt if raw_tgt in nodes else None)
                rel_label = rel.get("label") or rel.get("type") or rel.get("relationship") or "relates_to"
                if src and tgt and src != tgt and src in nodes and tgt in nodes and not G.has_edge(tgt, src):
                    G.add_edge(src, tgt, label=str(rel_label))
        else:
            # Fallback to structured & heuristic extraction (merges shared entities across papers!)
            ents = extract_entities_heuristics(paper)

            for author in ents["authors"]:
                auth_id = ensure_node(_slugify_entity("author", author), author, "author", 2.2)
                G.add_edge(p_node_id, auth_id, label="authored_by")

            for method in ents["methods"]:
                method_id = ensure_node(_slugify_entity("method", method), method, "method", 2.8)
                G.add_edge(p_node_id, method_id, label="implements")

            for dataset in ents["datasets"]:
                ds_id = ensure_node(_slugify_entity("dataset", dataset), dataset, "dataset", 2.5)
                G.add_edge(p_node_id, ds_id, label="evaluates_on")

            for metric in ents.get("metrics", []):
                metric_id = ensure_node(_slugify_entity("metric", metric), metric, "metric", 2.0)
                G.add_edge(p_node_id, metric_id, label="achieves")

            for kw in ents["keywords"]:
                kw_id = ensure_node(_slugify_entity("concept", kw), kw, "concept", 2.0)
                G.add_edge(p_node_id, kw_id, label="relates_to")

    # Scale node size subtly by degree so hub nodes stand out cleanly
    for node_id, node_obj in nodes.items():
        if node_id in G:
            deg = G.degree(node_id)
            base_val = ENTITY_TYPE_CONFIG.get(node_obj["type"], {}).get("val", 2)
            node_obj["val"] = round(min(5.5, base_val + deg * 0.2), 2)

    # Format nodes and links
    formatted_nodes = list(nodes.values())
    formatted_links = []

    for u, v, d in G.edges(data=True):
        formatted_links.append({
            "source": u,
            "target": v,
            "label": d.get("label", "connected")
        })

    # Sync to Neo4j DB
    if neo4j_client:
        neo4j_client.sync_graph(project_id, formatted_nodes, formatted_links)

    return {
        "nodes": formatted_nodes,
        "links": formatted_links
    }
