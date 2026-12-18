from typing import Any, Dict, List, Optional
from rag.hybrid_retriever import retrieve_hybrid


def retrieve_evidence(
    project_id: str,
    claims: List[str],
    user_api_keys: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    For each claim, queries the vector database to retrieve the top supporting evidence chunks
    strictly using the user's supplied API keys when dense embeddings are enabled.
    """
    evidence_map = {}
    for claim in claims:
        results = retrieve_hybrid(project_id, claim, limit=3, user_api_keys=user_api_keys)
        evidence_map[claim] = results
    return evidence_map
