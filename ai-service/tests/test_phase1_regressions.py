import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QDRANT_HOST", "127.0.0.1")
os.environ.setdefault("QDRANT_PORT", "63999")
os.environ.setdefault("NEO4J_URI", "bolt://127.0.0.1:63998")
os.environ.setdefault("EXPRESS_API_URL", "http://127.0.0.1:59999")
os.environ.setdefault("EMBEDDING_PROVIDER", "hash")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("FORMATEX_API_KEY", None)

AI_SERVICE_DIR = Path(__file__).resolve().parent.parent
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from services import qdrant_service
from services.graph_service import neo4j_client
from services.formatex_service import FormaTeXService
from rag.hybrid_retriever import bm25_search, reciprocal_rank_fusion, retrieve_hybrid, query_knowledge_graph
from agents.verification.claim_verifier import verify_claim, verify_section_claims
from agents.router import qa_node


class Phase1RegressionTests(unittest.TestCase):
    def setUp(self):
        qdrant_service.fallback_store.clear()
        neo4j_client.in_memory_graphs.clear()

    def test_feature_hash_preserves_lexical_cosine_similarity(self):
        v1 = qdrant_service.get_fast_fallback_embedding(
            "Retrieval augmented generation improves factual grounding in academic synthesis",
            dim=384,
        )
        v_near = qdrant_service.get_fast_fallback_embedding(
            "Retrieval augmented generation improves factual attribution in scholarly synthesis",
            dim=384,
        )
        v_far = qdrant_service.get_fast_fallback_embedding(
            "Quantum chromodynamics lattice gauge simulation at finite temperature",
            dim=384,
        )
        import numpy as np
        sim_near = float(np.dot(v1, v_near))
        sim_far = float(np.dot(v1, v_far))
        self.assertGreater(sim_near, 0.5)
        self.assertLess(sim_far, 0.25)

    def test_search_relevant_chunks_propagates_chunk_index_and_scroll(self):
        chunks = [
            {"chunk_index": 0, "page_number": 1, "text_content": "Neural machine translation uses self attention."},
            {"chunk_index": 1, "page_number": 2, "text_content": "Exact acronym XYZQ99 appears only in lexical chunk."},
        ]
        qdrant_service.index_chunks("proj-1", "paper-a", chunks)
        hits = qdrant_service.search_relevant_chunks("proj-1", "self attention translation", limit=2)
        self.assertEqual(len(hits), 2)
        self.assertIsNotNone(hits[0]["chunk_index"])

        scrolled = qdrant_service.scroll_project_chunks("proj-1")
        self.assertEqual(len(scrolled), 2)
        self.assertEqual({c["chunk_index"] for c in scrolled}, {0, 1})

    def test_bm25_consistent_tokenization_with_punctuation(self):
        chunks = [
            {"paper_id": "p1", "chunk_index": 0, "text_content": "Multi-agent attention, attention! outperforms baselines."},
            {"paper_id": "p2", "chunk_index": 1, "text_content": "Conventional recurrent sequence modeling on audio frames."},
        ]
        ranked = bm25_search(chunks, "attention")
        self.assertEqual(ranked[0]["paper_id"], "p1")
        self.assertGreater(ranked[0]["keyword_score"], 0.0)
        self.assertEqual(ranked[1]["keyword_score"], 0.0)

    def test_hybrid_retriever_discovers_lexical_only_match_from_full_corpus(self):
        # Index 5 chunks; dense search limit*2 with limit=1 only grabs top 2 vector hits,
        # while lexical target chunk contains an uncommon token placed outside top dense hits.
        chunks = [
            {"chunk_index": 0, "page_number": 1, "text_content": "Distributed cognitive agents coordinate literature search."},
            {"chunk_index": 1, "page_number": 2, "text_content": "Distributed multi-agent systems coordinate paper review."},
            {"chunk_index": 2, "page_number": 3, "text_content": "Autonomous cognitive multi-agent pipelines for science."},
            {"chunk_index": 3, "page_number": 4, "text_content": "Distributed multi-agent cognitive literature synthesis pipeline."},
            {"chunk_index": 4, "page_number": 5, "text_content": "Appendix note on FZX7719 protocol synchronization benchmark."},
        ]
        qdrant_service.index_chunks("proj-cr1", "paper-lex", chunks)
        # Query combining broad semantic phrase + exact rare token FZX7719
        res = retrieve_hybrid("proj-cr1", "FZX7719", limit=2)
        self.assertTrue(any(r["chunk_index"] == 4 for r in res), f"Expected lexical chunk 4, got {res}")

    def test_knowledge_graph_boost_works_in_memory(self):
        neo4j_client.sync_graph(
            "proj-kg",
            nodes=[
                {"id": "paper_p1", "label": "Paper 1", "type": "paper", "val": 2},
                {"id": "paper_p2", "label": "Paper 2", "type": "paper", "val": 2},
                {"id": "ent_graph", "label": "GraphRAG", "type": "method", "val": 3},
            ],
            links=[{"source": "ent_graph", "target": "paper_p2", "label": "uses"}],
        )
        boosted = query_knowledge_graph("proj-kg", "How does GraphRAG help?")
        self.assertEqual(boosted, ["p2"])

        v = [{"paper_id": "p1", "chunk_index": 0, "text_content": "A"}, {"paper_id": "p2", "chunk_index": 0, "text_content": "B"}]
        fused = reciprocal_rank_fusion(v, [], boosted, k=60, kg_boost=1.3)
        self.assertEqual(fused[0]["paper_id"], "p2")

    def test_claim_verifier_numeric_refutation_and_post_draft_qa(self):
        ev = [{"text_content": "Our retriever achieved 78.5% Recall@5 over 100 benchmark queries.", "confidence_score": 0.9}]
        ok = verify_claim("The retriever achieved 78.5% Recall@5 on 100 benchmark queries.", ev, allow_llm=False)
        self.assertEqual(ok["status"], "verified")

        bad_num = verify_claim("The retriever achieved 99.4% Recall@5 over 500 benchmark queries.", ev, allow_llm=False)
        self.assertEqual(bad_num["status"], "refuted")

        state = {
            "run_id": "",
            "project_id": "proj-qa",
            "query": "Hybrid RAG",
            "paper_sections": [
                {"heading": "1. Introduction", "content": "Our retriever achieved 78.5% Recall@5 over 100 queries [1]. Unsupported hallucinated claim without any grounding context whatsoever [99]."}
            ],
            "citations": [{"title": "Paper 1", "authors": ["A"], "year": 2024}],
            "research_gaps": [],
            "fact_checks": [],
            "literature_reviews": [],
            "research_context": [{"paper_id": "p1", "page_number": 1, "text_content": "Our retriever achieved 78.5% Recall@5 over 100 benchmark queries."}],
            "logs": [],
        }
        updated = qa_node(state)
        qa = updated["final_output"]["qa_summary"]
        self.assertEqual(qa["valid_citation_refs"], 1)
        self.assertEqual(qa["invalid_citation_refs"], 1)
        self.assertGreaterEqual(qa["total_claims"], 2)

    def test_formatex_requires_env_key_without_hardcoded_secret(self):
        from services import formatex_service
        source_text = Path(formatex_service.__file__).read_text(encoding="utf-8")
        self.assertNotIn("fex_", source_text)
        prev_env = os.environ.pop("FORMATEX_API_KEY", None)
        prev_mod = formatex_service.API_KEY
        formatex_service.API_KEY = ""
        try:
            _, err = FormaTeXService._call_api("format", {"latex": "test"})
            self.assertIsNotNone(err)
            self.assertIn("FORMATEX_API_KEY", err)
        finally:
            formatex_service.API_KEY = prev_mod
            if prev_env is not None:
                os.environ["FORMATEX_API_KEY"] = prev_env

    def test_pdfplumber_table_extraction_returns_structured_tables(self):
        import tempfile
        import fitz
        from utils.pdf_processor import extract_tables_with_pdfplumber

        doc = fitz.open()
        page = doc.new_page()
        # Draw a clean 3x3 ruled table so pdfplumber line detection captures it cleanly
        x_coords = [50, 180, 310, 440]
        y_coords = [60, 90, 120, 150]
        for x in x_coords:
            page.draw_line((x, y_coords[0]), (x, y_coords[-1]))
        for y in y_coords:
            page.draw_line((x_coords[0], y), (x_coords[-1], y))
        rows = [
            ["System", "Recall@5", "MRR"],
            ["BM25", "0.71", "0.62"],
            ["HybridKG", "0.86", "0.78"],
        ]
        for r_i, row in enumerate(rows):
            for c_i, val in enumerate(row):
                page.insert_text((x_coords[c_i] + 10, y_coords[r_i] + 20), val)

        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            pdf_path = tf.name
        try:
            doc.save(pdf_path)
            doc.close()
            tables = extract_tables_with_pdfplumber(pdf_path)
            self.assertGreaterEqual(len(tables), 1)
            self.assertEqual(tables[0]["row_count"], 3)
            self.assertEqual(tables[0]["rows"][0][0], "System")
        finally:
            if os.path.exists(pdf_path):
                os.remove(pdf_path)

    def test_strict_user_keys_and_429_resilience_during_pdf_processing(self):
        import tempfile
        import fitz
        from unittest.mock import patch, MagicMock
        from agents import router
        from utils import pdf_processor
        from services import graph_service

        # Even if personal .env keys exist, call_model must refuse to use them when user_api_keys is empty
        prev_env = {k: os.environ.get(k) for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY")}
        os.environ["GEMINI_API_KEY"] = "env_personal_gemini_key"
        os.environ["GROQ_API_KEY"] = "env_personal_groq_key"
        os.environ["OPENAI_API_KEY"] = "env_personal_openai_key"
        os.environ["ANTHROPIC_API_KEY"] = "env_personal_anthropic_key"
        try:
            with self.assertRaises(ValueError):
                router.call_model("writer", "system", "user", user_api_keys={"is_owner": True})

            # Verify call_model cascades from user Groq 429 -> user Gemini key (never .env keys)
            seen_urls = []
            def fake_post(url, headers=None, json=None, timeout=None):
                seen_urls.append((url, (headers or {}).get("Authorization", "")))
                resp = MagicMock()
                if "groq.com" in url:
                    resp.status_code = 429
                    resp.text = "rate_limit"
                    return resp
                resp.status_code = 200
                resp.text = "{}"
                resp.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "user_gemini_ok"}]}}]}
                return resp

            with patch("agents.router.requests.post", side_effect=fake_post), patch("agents.router.time.sleep"):
                out = router.call_model(
                    "writer",
                    "system",
                    "hello",
                    user_api_keys={"groq": "user_groq_123", "gemini": "user_gemini_456", "is_owner": True},
                )
            self.assertEqual(out, "user_gemini_ok")
            self.assertTrue(any("key=user_gemini_456" in u for u, _ in seen_urls))
            self.assertFalse(any("env_personal" in u or "env_personal" in auth for u, auth in seen_urls))

            # Verify PDF extraction + chunking + indexing + graph succeed even if user API returns 429
            doc = fitz.open()
            page = doc.new_page()
            page.insert_text((72, 72), "GraphRAG Paper Title\nAbstract: We study multi-hop retrieval.")
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                pdf_path = tf.name
            try:
                doc.save(pdf_path)
                doc.close()

                def always_429(url, headers=None, json=None, timeout=None):
                    resp = MagicMock()
                    resp.status_code = 429
                    resp.text = "rate_limit_exceeded"
                    return resp

                with patch("utils.pdf_processor.requests.post", side_effect=always_429), \
                     patch("services.qdrant_service.requests.post", side_effect=always_429), \
                     patch("services.graph_service.requests.post", side_effect=always_429), \
                     patch("time.sleep"):
                    parsed = pdf_processor.extract_pdf_content(pdf_path, user_api_keys={"gemini": "user_gemini_456"})
                    chunks = pdf_processor.chunk_text(parsed["pages"], metadata=parsed["metadata"])
                    indexed = qdrant_service.index_chunks("proj-429", "paper-429", chunks, user_api_keys={"gemini": "user_gemini_456"})
                    graph = graph_service.build_project_graph(
                        "proj-429",
                        [{"_id": "paper-429", "title": parsed["metadata"]["title"], "abstract": "Transformer RAG", "authors": ["Alice"]}],
                        user_api_keys={"gemini": "user_gemini_456"},
                    )
                self.assertGreaterEqual(len(indexed), 1)
                self.assertGreaterEqual(len(graph["nodes"]), 1)
            finally:
                if os.path.exists(pdf_path):
                    os.remove(pdf_path)
        finally:
            for k, v in prev_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_agent_run_accepts_non_string_values_in_user_api_keys_and_json_list_prompts(self):
        from fastapi.testclient import TestClient
        from agents import router
        import main

        self.assertFalse(router._wants_json_object("You must output a JSON list of objects."))
        self.assertTrue(router._wants_json_object("Return strictly as a JSON object."))
        unwrapped = router.parse_json_list_of_dicts('{"gaps": [{"title": "Gap A", "description": "Details"}]}')
        self.assertEqual(unwrapped[0]["title"], "Gap A")

        with patch.object(main, "run_agent_workflow_in_background") as mock_bg:
            client = TestClient(main.app)
            resp = client.post(
                "/api/agent/run",
                json={
                    "run_id": "run-123",
                    "project_id": "proj-123",
                    "query": "Multi-Agent GraphRAG",
                    "workflow_type": "paper",
                    "format": "IEEE",
                    "pages": 5,
                    "user_api_keys": {
                        "groq": "user_groq",
                        "gemini": "user_gemini",
                        "openai": "user_openai",
                        "anthropic": "user_anthropic",
                        "is_owner": False,
                    },
                },
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json().get("status"), "running")
            mock_bg.assert_called_once()

        # Also exercise the real compiled LangGraph `agent_workflow` end-to-end with `user_api_keys`
        callbacks = []

        def fake_report_progress(run_id, step_name, status, logs="", output=None, overall_status=None, result=None):
            callbacks.append({
                "run_id": run_id,
                "step_name": step_name,
                "status": status,
                "overall_status": overall_status,
                "result": result,
            })

        def fake_call_model(role, system_prompt, user_prompt, user_api_keys=None):
            if role == "planner":
                return '["Subtopic A", "Subtopic B"]'
            if role == "literature_review":
                return '[{"author": "Alice", "year": 2025, "method": "GraphRAG", "dataset": "HotpotQA", "results": "94%", "limitation": "Latency"}]'
            if role == "methodology_extraction":
                return '[{"paper": "GraphRAG", "architecture": "Hierarchical", "dataset": "HotpotQA", "algorithm": "BFS"}]'
            if role == "comparison":
                return '[{"paper": "GraphRAG", "accuracy": "94%", "latency": "120ms", "parameters": "1M", "strengths": "Recall", "weaknesses": "Cost"}]'
            if role == "trend_analysis":
                return '[{"trend": "Graph indexing", "evidence": "Higher recall", "confidence": 0.9}]'
            if role == "gap_analysis":
                return '[{"title": "Scalability", "description": "Detailed gap description.", "evidence": ["Evidence 1"], "category": "methodological", "impactScore": 8, "feasibilityScore": 7}]'
            if role == "contradiction_detection":
                return '[{"conflict_area": "Chunking", "paper_a": "A", "claim_a": "Small", "paper_b": "B", "claim_b": "Large", "resolution": "Adaptive"}]'
            if role == "fact_verification":
                return '[{"claim": "Recall improved", "status": "verified", "confidenceScore": 0.9, "analysis": "Supported", "sources": [{"paperTitle": "GraphRAG", "pageNumber": 1, "snippet": "Improved recall", "confidenceScore": 0.9}]}]'
            if role == "reviewer":
                return "Strong methodology and coherent structure."
            return "## Title\nSample Title\n\n## Abstract\nSample abstract content for testing.\n\n## 1. Introduction\nDetailed introduction content with verified claims."

        with patch.object(router, "report_progress", side_effect=fake_report_progress), \
             patch.object(router, "call_model", side_effect=fake_call_model), \
             patch.object(router, "search_academic_papers", return_value=[]), \
             patch.object(router, "get_project_papers", return_value=[]):
            main.run_agent_workflow_in_background(
                "run-e2e",
                "proj-e2e",
                "Multi-Agent GraphRAG",
                workflow_type="paper",
                format="IEEE",
                pages=5,
                user_api_keys={
                    "groq": "user_groq",
                    "gemini": "user_gemini",
                    "openai": "user_openai",
                    "anthropic": "user_anthropic",
                },
            )
        completed = [c for c in callbacks if c["overall_status"] == "completed"]
        failed = [c for c in callbacks if c["overall_status"] == "failed"]
        self.assertEqual(failed, [])
        self.assertEqual(len(completed), 1)
        self.assertIn("sections", completed[0]["result"])
        self.assertIn("comparison_matrix", completed[0]["result"])
        self.assertIn("methodologies", completed[0]["result"])

    def test_graph_entity_dedup_and_comparison_matrix_parsing(self):
        from unittest.mock import MagicMock
        from fastapi.testclient import TestClient
        from services import graph_service
        import main

        papers = [
            {
                "_id": "p1",
                "title": "Sparse RAG over Knowledge Graphs",
                "authors": ["Alice Smith", "Bob Lee"],
                "metadata": {"year": 2024, "method": "GraphRAG", "dataset": "HotpotQA", "results": "92.4% F1"},
                "abstract": "Method: GraphRAG with Transformer encoder. Dataset: HotpotQA. Results: 92.4% F1 score.",
            },
            {
                "_id": "p2",
                "title": "Hybrid Retrieval with Dense Re-rankers",
                "authors": ["Carol Tan"],
                "metadata": {"year": 2025, "method": "GraphRAG", "dataset": "HotpotQA", "results": "94.1% F1"},
                "abstract": "Method: GraphRAG and BERT reranker. Dataset: HotpotQA.",
            },
        ]

        # Test fallback deterministic extraction merges shared canonical entities
        with patch("services.graph_service.requests.post", side_effect=RuntimeError("offline")):
            graph = graph_service.build_project_graph("proj-dedup", papers, user_api_keys={"gemini": "k"})

        method_nodes = [n for n in graph["nodes"] if n["type"] == "method" and n["label"].lower() == "graphrag"]
        dataset_nodes = [n for n in graph["nodes"] if n["type"] == "dataset" and n["label"].lower() == "hotpotqa"]
        self.assertEqual(len(method_nodes), 1)
        self.assertEqual(len(dataset_nodes), 1)
        # Shared canonical entities should link to both papers
        m_id = method_nodes[0]["id"]
        m_links = [l for l in graph["links"] if l["target"] == m_id]
        self.assertEqual(len(m_links), 2)
        ds_id = dataset_nodes[0]["id"]
        ds_links = [l for l in graph["links"] if l["target"] == ds_id]
        self.assertEqual(len(ds_links), 2)

        client = TestClient(main.app)

        def fake_get_paper(url, timeout=15):
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = papers[0] if url.endswith("/p1") else papers[1]
            return resp

        # Wrapped JSON object response should parse cleanly
        with patch("main.requests.get", side_effect=fake_get_paper), \
             patch("main.call_llm", return_value='```json\n{"rows": [{"Title": "Paper X", "Authors": "Alice", "Year": 2025, "Accuracy": "95%", "Method/Models": "GraphRAG", "Dataset": "MMLU", "Strengths": "Fast", "Weaknesses": "Memory"}]}\n```'):
            resp = client.post(
                "/api/comparison/matrix",
                json={"project_id": "proj-dedup", "paper_ids": ["p1", "p2"], "user_api_keys": {"gemini": "k"}},
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["rows"][0]["Method/Models"], "GraphRAG")

        # Fallback path should use structured metadata rather than 'Heuristic Extraction'
        with patch("main.requests.get", side_effect=fake_get_paper), \
             patch("main.call_llm", side_effect=RuntimeError("offline")):
            resp_fb = client.post(
                "/api/comparison/matrix",
                json={"project_id": "proj-dedup", "paper_ids": ["p1", "p2"], "user_api_keys": {"gemini": "k"}},
            )
        self.assertEqual(resp_fb.status_code, 200)
        fb_rows = resp_fb.json()["rows"]
        self.assertEqual(len(fb_rows), 2)
        self.assertNotEqual(fb_rows[0]["Method/Models"], "Heuristic Extraction")
        self.assertEqual(fb_rows[0]["Dataset"], "HotpotQA")

    def test_router_skips_synthetic_agent_papers_for_citations(self):
        from agents import router

        synthetic_papers = [
            {
                "title": "Prior Research by Unknown (2025)",
                "authors": ["Unknown"],
                "metadata": {"source": "agent_literature_review"},
            },
            {
                "title": "Attention Is All You Need",
                "authors": ["Vaswani A.", "Shazeer N."],
                "metadata": {"source": "upload", "year": 2017, "journal": "NeurIPS"},
            },
        ]
        state = {
            "run_id": "run-cit",
            "project_id": "proj-cit",
            "query": "Transformers",
            "user_api_keys": {"groq": "k"},
            "collected_papers": [],
            "literature_reviews": [{"author": "Synthetic Review", "year": 2025}],
            "draft_content": "Section text",
            "logs": [],
        }
        with patch.object(router, "get_project_papers", return_value=synthetic_papers), \
             patch.object(router, "report_progress"), \
             patch.object(
                 router,
                 "search_academic_papers",
                 return_value=[{
                     "title": "External Baseline Paper",
                     "authors": ["Vaswani A."],
                     "journal": "NeurIPS",
                     "year": 2017,
                     "publish_date": "2017",
                     "volume": "",
                     "issue": "",
                     "pages": "",
                     "publisher": "NeurIPS",
                     "doi": "10.1000/ext",
                     "url": "https://example.org",
                     "abstract": "",
                 }],
             ):
            out = router.citation_verification_node(state)

        titles = [c["title"] for c in out["citations"]]
        self.assertNotIn("Prior Research by Unknown (2025)", titles)
        self.assertIn("Attention Is All You Need", titles)
        self.assertIn("External Baseline Paper", titles)

    def test_strict_no_personal_or_env_keys_in_visual_formatex_or_ai_endpoints(self):
        from pathlib import Path
        from fastapi.testclient import TestClient
        from services import napkin_service, qwen_image_service, visual_generator, formatex_service, academic_service
        import main

        for leaked_key in ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "QWEN_API_KEY", "DASHSCOPE_API_KEY", "NAPKIN_API_KEY", "FORMATEX_API_KEY"):
            self.assertNotIn(leaked_key, os.environ, f"Personal .env key {leaked_key} must be scrubbed from os.environ after startup")

        for mod in (napkin_service, qwen_image_service, formatex_service, academic_service, visual_generator):
            src = Path(mod.__file__).read_text(encoding="utf-8")
            self.assertNotIn("sk-", src, f"Hardcoded sk- token found in {mod.__name__}")
            self.assertNotIn("fex_", src, f"Hardcoded fex_ token found in {mod.__name__}")
            self.assertNotIn('os.getenv("NAPKIN_API', src)
            self.assertNotIn('os.getenv("QWEN_API', src)
            self.assertNotIn('os.getenv("DASHSCOPE_API', src)
            self.assertNotIn('os.getenv("FORMATEX_API_KEY', src)
            self.assertNotIn('os.getenv("OPENALEX_API_KEY', src)

        env_keys = {
            "NAPKIN_API_KEY": "env_personal_napkin",
            "QWEN_API_KEY": "env_personal_qwen",
            "DASHSCOPE_API_KEY": "env_personal_dash",
            "FORMATEX_API_KEY": "env_personal_formatex",
            "GEMINI_API_KEY": "env_personal_gemini",
            "GROQ_API_KEY": "env_personal_groq",
            "OPENAI_API_KEY": "env_personal_openai",
            "ANTHROPIC_API_KEY": "env_personal_anthropic",
        }
        prev = {k: os.environ.get(k) for k in env_keys}
        for k, v in env_keys.items():
            os.environ[k] = v

        try:
            with patch("services.napkin_service.requests.post", side_effect=AssertionError("Must not call Napkin without user key")), \
                 patch("services.qwen_image_service.requests.post", side_effect=AssertionError("Must not call Qwen without user key")):
                self.assertIsNone(napkin_service.generate_diagram("test flow"))
                self.assertIsNone(qwen_image_service.generate_qwen_image("test flow"))
                self.assertIsNone(visual_generator.generate_visual("test flow", user_api_keys=None))
                _, fmt_err = formatex_service.FormaTeXService._call_api("format", {"latex": "test"})
                self.assertIsNotNone(fmt_err)

            # With user-supplied LLM key, visual generator creates sanitized SVG via user key
            svg_sample = '<svg width="400" height="200"><script>alert(1)</script><rect width="100" height="50"/></svg>'
            with patch("agents.router.call_model", return_value=svg_sample) as mock_call_model:
                out_path = visual_generator.generate_visual(
                    "Architecture schematic",
                    visual_type="diagram",
                    user_api_keys={"groq": "user_supplied_groq_1234"},
                )
            mock_call_model.assert_called_once()
            self.assertIsNotNone(out_path)
            self.assertTrue(out_path.endswith(".svg"))
            # Verify <script> stripped cleanly
            uploads_candidate = Path("uploads") / Path(out_path).name
            server_candidate = Path(__file__).resolve().parents[2] / "server" / "uploads" / Path(out_path).name
            saved = uploads_candidate if uploads_candidate.exists() else server_candidate
            if saved.exists():
                svg_disk = saved.read_text(encoding="utf-8")
                self.assertNotIn("<script", svg_disk.lower())
                saved.unlink(missing_ok=True)

            client = TestClient(main.app)
            r_agent = client.post("/api/agent/run", json={"run_id": "r1", "project_id": "p1", "query": "test", "user_api_keys": {}})
            self.assertEqual(r_agent.status_code, 402)

            r_desc = client.post("/api/project/generate-description", json={"name": "Proj", "user_api_keys": None})
            self.assertFalse(r_desc.json().get("success"))
            self.assertIn("API_KEY_REQUIRED", r_desc.json().get("error", ""))

            r_vis = client.post("/api/visuals/generate", json={"prompt": "Diagram", "user_api_keys": {}})
            self.assertFalse(r_vis.json().get("success"))
            self.assertIn("API_KEY_REQUIRED", r_vis.json().get("error", ""))

            class _MockPaperRes:
                status_code = 200
                def json(self_inner):
                    return {"title": "Study X", "authors": ["Author A"], "year": 2024, "abstract": "Method: GNN. Results: 92%."}

            with patch("main.requests.get", return_value=_MockPaperRes()), \
                 patch("main.call_llm", side_effect=AssertionError("Comparison matrix must not call LLM without user keys")):
                r_cmp = client.post("/api/comparison/matrix", json={"project_id": "p1", "paper_ids": ["id1"], "user_api_keys": {}})
                self.assertEqual(r_cmp.status_code, 200)
                self.assertEqual(len(r_cmp.json().get("rows", [])), 1)

            # Verify live quota probe uses strictly passed user keys (ignores env) and sets real published baselines
            r_probe = client.post("/api/user/probe-quotas", json={"user_api_keys": {"gemini": "fake_user_gem_key", "qwen": "fake_user_qwen_key"}})
            self.assertEqual(r_probe.status_code, 200)
            q_map = r_probe.json().get("quotas", {})
            self.assertEqual(q_map.get("gemini", {}).get("limit_tokens"), 250000)
            self.assertEqual(q_map.get("qwen", {}).get("limit_tokens"), 1000000)
            self.assertNotIn("openai", q_map)
            self.assertNotIn("groq", q_map)
        finally:
            for k, old in prev.items():
                if old is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
