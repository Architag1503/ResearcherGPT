import os
os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_TORCH", "1")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")
from pathlib import Path
from dotenv import load_dotenv

# Load .env from root project directory or local folder before any service imports
_root_env = Path(__file__).resolve().parent.parent / ".env"
if _root_env.exists():
    load_dotenv(dotenv_path=_root_env)
else:
    load_dotenv()

# Never keep personal AI API keys from .env in process environment;
# every AI feature must run strictly with user-provided keys.
for _personal_ai_env in (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GROQ_API_KEY",
    "QWEN_API_KEY",
    "DASHSCOPE_API_KEY",
    "NAPKIN_API_KEY",
    "FORMATEX_API_KEY",
    "SAMBANOVA_API_KEY",
    "OPENROUTER_API_KEY",
    "COHERE_API_KEY",
    "MISTRAL_API_KEY",
    "CEREBRAS_API_KEY",
    "DEEPSEEK_API_KEY",
    "KIMI_API_KEY",
    "SENSENOVA_API_KEY",
):
    os.environ.pop(_personal_ai_env, None)

import json
import asyncio
from typing import Dict, Any, List, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import requests

from utils.pdf_processor import extract_pdf_content, chunk_text
from services.qdrant_service import index_chunks, search_relevant_chunks, duplicate_paper_vectors
from services.graph_service import build_project_graph
from rag.hybrid_retriever import retrieve_hybrid
from agents.router import agent_workflow, call_llm, report_progress
from services.learning_service import generate_learning_node_details, answer_learning_node_question
from services.formatex_service import FormaTeXService
from services.token_tracker import set_token_context, reset_token_context, flush_token_reports
from detection.integrity_service import get_integrity_service

app = FastAPI(title="ResearcherGPT AI Service", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

EXPRESS_API_URL = os.getenv("EXPRESS_API_URL", "http://localhost:5000")


def _has_user_ai_key(user_api_keys: Optional[Dict[str, Any]], include_visual_providers: bool = False) -> bool:
    if not isinstance(user_api_keys, dict):
        return False
    candidate_fields = [
        "groq", "groqApiKey", "GROQ_API_KEY",
        "gemini", "geminiApiKey", "GEMINI_API_KEY",
        "openai", "openaiApiKey", "OPENAI_API_KEY",
        "anthropic", "anthropicApiKey", "ANTHROPIC_API_KEY",
        "qwen", "qwenApiKey", "dashscope", "dashscopeApiKey", "QWEN_API_KEY", "DASHSCOPE_API_KEY",
    ]
    if include_visual_providers:
        candidate_fields.extend([
            "napkin", "napkinApiKey", "NAPKIN_API_KEY",
        ])
    for key_name in candidate_fields:
        val = user_api_keys.get(key_name)
        if isinstance(val, str) and len(val.strip()) > 3 and "your_" not in val.lower():
            return True
    return False

# Request Models
class ProcessPDFRequest(BaseModel):
    paper_id: str
    project_id: str
    file_path: Optional[str] = None
    file_base64: Optional[str] = None
    storage_url: Optional[str] = None
    reuse_paper_id: Optional[str] = None
    user_gemini_key: Optional[str] = None  # Per-user Gemini API key to avoid server quota exhaustion
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

class GenerateGraphRequest(BaseModel):
    project_id: str
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

class ChatStreamRequest(BaseModel):
    query: str
    project_id: str
    session_id: str
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

class AgentRunRequest(BaseModel):
    run_id: str
    project_id: str
    query: str
    workflow_type: str = "paper"
    format: str = "IEEE"
    ieee_profile: Optional[str] = "ieee_conference"
    pages: int = 5
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None


class ComparisonRequest(BaseModel):
    project_id: str
    paper_ids: List[str]
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/pdf/process")
def process_pdf(req: ProcessPDFRequest):
    ctx_tok = set_token_context(user_id=req.user_id, operation="PDF Parsing & Indexing", project_id=req.project_id)
    try:
        # Stage 11: Deduplication — Reuse existing vectors
        if req.reuse_paper_id:
            print(f"Reusing existing vectors from paper {req.reuse_paper_id}...")
            indexed_chunks = duplicate_paper_vectors(req.reuse_paper_id, req.paper_id, req.project_id)
            return {
                "success": True,
                "chunks": indexed_chunks,
                "metadata": {}
            }

        is_temp_file = False
        file_path = req.file_path or ""

        # If base64 content is provided directly, decode it
        if req.file_base64:
            print("Decoding base64 PDF payload...")
            try:
                import base64
                import tempfile
                pdf_data = base64.b64decode(req.file_base64)
                tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
                tmp_file.write(pdf_data)
                tmp_file.close()
                file_path = tmp_file.name
                is_temp_file = True
                print(f"Successfully decoded base64 PDF to: {file_path}")
            except Exception as e:
                print(f"Error decoding base64 PDF: {str(e)}")

        # If storage_url is provided, download to a temp file
        if req.storage_url and not req.file_base64:
            print(f"Downloading PDF from storage URL: {req.storage_url}")
            try:
                import tempfile
                res = requests.get(req.storage_url, timeout=60, stream=True)
                if res.status_code == 200:
                    tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
                    for chunk in res.iter_content(chunk_size=8192):
                        tmp_file.write(chunk)
                    tmp_file.close()
                    file_path = tmp_file.name
                    is_temp_file = True
                    print(f"Successfully downloaded file to: {file_path}")
            except Exception as e:
                print(f"Error downloading PDF from storage URL: {str(e)}")

        # Fallback local path resolution if other methods failed
        if not is_temp_file and file_path:
            # Fallback relative to server if folder path varies
            if not os.path.exists(file_path):
                # Try server-side directory relative lookup
                base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
                server_path = os.path.join(base_dir, "server", file_path)
                docker_path = os.path.join("/usr/src/app", file_path)
                if os.path.exists(server_path):
                    file_path = server_path
                elif os.path.exists(docker_path):
                    file_path = docker_path

            if not os.path.exists(file_path):
                # Try downloading from Express server via HTTP
                filename = os.path.basename(file_path)
                download_url = f"{EXPRESS_API_URL}/uploads/{filename}"
                print(f"File not found locally. Attempting download from: {download_url}")
                try:
                    import tempfile
                    res = requests.get(download_url, timeout=30, stream=True)
                    if res.status_code == 200:
                        tmp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
                        for chunk in res.iter_content(chunk_size=8192):
                            tmp_file.write(chunk)
                        tmp_file.close()
                        file_path = tmp_file.name
                        is_temp_file = True
                        print(f"Successfully downloaded file to: {file_path}")
                except Exception as e:
                    print(f"Error downloading PDF file: {str(e)}")

        if not file_path or not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail=f"PDF file not found at path: {req.file_path}")

        effective_user_keys = dict(req.user_api_keys or {})
        if req.user_gemini_key and not (effective_user_keys.get("gemini") or effective_user_keys.get("geminiApiKey")):
            effective_user_keys["gemini"] = req.user_gemini_key

        # 1. Parse PDF
        try:
            parsed = extract_pdf_content(
                file_path,
                gemini_api_key=req.user_gemini_key or None,
                user_api_keys=effective_user_keys or None,
            )
        finally:
            if is_temp_file and os.path.exists(file_path):
                try:
                    os.unlink(file_path)
                except Exception as e:
                    print(f"Failed to delete temp file {file_path}: {e}")
        
        # 2. Chunk Text
        chunks = chunk_text(parsed["pages"], metadata=parsed["metadata"])
        
        # 3. Create Embeddings & Index in Qdrant (using ONLY user keys or local embeddings)
        indexed_chunks = index_chunks(
            req.project_id,
            req.paper_id,
            chunks,
            user_api_keys=effective_user_keys or None,
        )

        import gc
        gc.collect()
        flush_token_reports(1.0)
        reset_token_context(ctx_tok)

        return {
            "success": True,
            "chunks": indexed_chunks,
            "metadata": parsed["metadata"]
        }
    except Exception as e:
        import gc
        gc.collect()
        print(f"Error in process_pdf: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }

@app.post("/api/graph/generate")
def generate_graph(req: GenerateGraphRequest):
    set_token_context(user_id=req.user_id, operation="Knowledge Graph Generation", project_id=req.project_id)
    try:
        # Fetch papers from Express server
        res = requests.get(f"{EXPRESS_API_URL}/api/papers?projectId={req.project_id}", timeout=15)
        if res.status_code != 200:
            raise Exception("Failed to fetch papers from Express backend")
        
        papers = res.json()
        if not isinstance(papers, list):
            papers = []

        # Also incorporate citations if papers list is empty so generated-paper projects build a real graph
        if not papers:
            try:
                cit_res = requests.get(f"{EXPRESS_API_URL}/api/citations?projectId={req.project_id}", timeout=10)
                if cit_res.status_code == 200 and isinstance(cit_res.json(), list):
                    for idx, c in enumerate(cit_res.json()):
                        papers.append({
                            "_id": c.get("_id") or f"cit_{idx}",
                            "title": c.get("title") or "Referenced Study",
                            "authors": c.get("authors") or [],
                            "abstract": f"Journal: {c.get('journal', '')}. Year: {c.get('year', '')}.",
                            "year": c.get("year") or 2024,
                        })
            except Exception:
                pass
        
        # Build network graph using strictly user keys (with heuristic fallback)
        graph_data = build_project_graph(req.project_id, papers, user_api_keys=req.user_api_keys)
        
        return {
            "success": True,
            "nodes": graph_data["nodes"],
            "links": graph_data["links"]
        }
    except Exception as e:
        print(f"Error in generate_graph: {str(e)}")
        return {
            "success": False,
            "error": str(e)
        }

@app.post("/api/chat/stream")
def chat_stream(req: ChatStreamRequest):
    set_token_context(user_id=req.user_id, operation="AI RAG Chat", project_id=req.project_id)
    # Stage 7: Multi-Index Hybrid KG-boosted Retrieval
    try:
        sources = retrieve_hybrid(req.project_id, req.query, limit=5, user_api_keys=req.user_api_keys)
    except Exception as e:
        print(f"[chat_stream] Hybrid retrieval failed: {e}. Falling back to standard vector search.")
        sources = search_relevant_chunks(req.project_id, req.query, limit=5, user_api_keys=req.user_api_keys)
    
    async def event_generator():
        # Yield sources metadata first
        yield f"data: {json.dumps({'type': 'sources', 'sources': sources})}\n\n"
        await asyncio.sleep(0.01)

        # Build prompt
        context_str = "\n\n".join([f"Source Chunk: {s['text_content']}" for s in sources])
        prompt = f"Using these context chunks:\n{context_str}\n\nAnswer the user's question: {req.query}"
        system = "You are a helpful academic RAG chatbot assistant. Synthesize a concise response backed by the contexts. Include citation keys if relevant."

        # Query LLM strictly using user custom keys
        if not _has_user_ai_key(req.user_api_keys):
            yield f"data: {json.dumps({'type': 'error', 'error': 'API_KEY_REQUIRED', 'provider': 'LLM', 'message': 'Your personal API keys are required. Please configure your keys in Settings.'})}\n\n"
            return
        try:
            response_text = call_llm(system, prompt, user_api_keys=req.user_api_keys)
        except Exception as llm_err:
            err_str = str(llm_err)
            if "TOKEN_LIMIT_EXCEEDED" in err_str:
                parts = err_str.split(":", 2)
                provider = parts[1].strip() if len(parts) > 1 else "LLM"
                yield f"data: {json.dumps({'type': 'error', 'error': 'TOKEN_LIMIT_EXCEEDED', 'provider': provider, 'message': f'Your {provider} token quota was exhausted. Please update your key.'})}\n\n"
                return
            raise llm_err
        
        # Split into small parts/words to simulate streaming over SSE
        words = response_text.split(" ")
        for word in words:
            yield f"data: {json.dumps({'type': 'token', 'token': word + ' '})}\n\n"
            await asyncio.sleep(0.03)

    return StreamingResponse(event_generator(), media_type="text/event-stream")

def run_agent_workflow_in_background(run_id: str, project_id: str, query: str, workflow_type: str = "paper", format: str = "IEEE", pages: int = 5, user_api_keys: Optional[Dict[str, Any]] = None, user_id: Optional[str] = None, ieee_profile: Optional[str] = "ieee_conference"):
    op_label = {
        "proposal": "Proposal Generation",
        "survey": "Survey Generation",
        "review": "Peer Review Generation",
        "paper": f"Paper Generation ({format})",
    }.get(workflow_type, f"Agent Workflow ({workflow_type})")
    set_token_context(user_id=user_id, operation=op_label, project_id=project_id)
    if workflow_type == "proposal":
        report_progress(run_id, "Proposal Generation", "running", logs="Executing multi-agent proposal flow...")
        try:
            from workflows.proposal_workflow import execute_proposal_flow
            res = execute_proposal_flow(project_id, query, user_api_keys=user_api_keys)
            report_progress(run_id, "Proposal Generation", "completed", logs="Proposal generated successfully.", overall_status="completed", result=res["proposal"])
        except Exception as e:
            err_msg = str(e)
            provider = "LLM"
            if "TOKEN_LIMIT_EXCEEDED" in err_msg:
                parts = err_msg.split(":", 2)
                provider = parts[1].strip() if len(parts) > 1 else "LLM"
            report_progress(run_id, "Proposal Generation", "failed", logs=f"Proposal flow failed: {err_msg}", overall_status="failed", result={"error": "TOKEN_LIMIT_EXCEEDED" if "TOKEN_LIMIT_EXCEEDED" in err_msg else str(e), "provider": provider})
    elif workflow_type == "survey":
        report_progress(run_id, "Survey Generation", "running", logs="Executing multi-agent survey flow...")
        try:
            from workflows.survey_workflow import execute_survey_flow
            res = execute_survey_flow(project_id, query, user_api_keys=user_api_keys)
            report_progress(run_id, "Survey Generation", "completed", logs="Survey generated successfully.", overall_status="completed", result=res["survey"])
        except Exception as e:
            err_msg = str(e)
            provider = "LLM"
            if "TOKEN_LIMIT_EXCEEDED" in err_msg:
                parts = err_msg.split(":", 2)
                provider = parts[1].strip() if len(parts) > 1 else "LLM"
            report_progress(run_id, "Survey Generation", "failed", logs=f"Survey flow failed: {err_msg}", overall_status="failed", result={"error": "TOKEN_LIMIT_EXCEEDED" if "TOKEN_LIMIT_EXCEEDED" in err_msg else str(e), "provider": provider})
    elif workflow_type == "review":
        report_progress(run_id, "Reviewer Agent", "running", logs="Executing peer review agent flow...")
        try:
            from workflows.review_workflow import execute_review_flow
            # Fetch generated papers for this project to get the text to review
            paper_res = requests.get(f"{EXPRESS_API_URL}/api/projects/{project_id}/generated-papers", timeout=15)
            paper_text = ""
            if paper_res.status_code == 200 and paper_res.json():
                latest_paper = paper_res.json()[0]
                paper_text = "\n\n".join([f"{s['heading']}\n{s['content']}" for s in latest_paper.get("sections", [])])
            if not paper_text:
                paper_text = f"Manuscript draft regarding: {query}"
            
            res = execute_review_flow(paper_text, "IEEE", user_api_keys=user_api_keys)
            report_progress(run_id, "Reviewer Agent", "completed", logs="Review generated successfully.", overall_status="completed", result=res["review"])
        except Exception as e:
            err_msg = str(e)
            provider = "LLM"
            if "TOKEN_LIMIT_EXCEEDED" in err_msg:
                parts = err_msg.split(":", 2)
                provider = parts[1].strip() if len(parts) > 1 else "LLM"
            report_progress(run_id, "Reviewer Agent", "failed", logs=f"Review flow failed: {err_msg}", overall_status="failed", result={"error": "TOKEN_LIMIT_EXCEEDED" if "TOKEN_LIMIT_EXCEEDED" in err_msg else str(e), "provider": provider})
    else:
        # Prepare initial LangGraph state with user custom keys
        initial_state = {
            "project_id": project_id,
            "run_id": run_id,
            "query": query,
            "format": format,
            "ieee_profile": ieee_profile or "ieee_conference",
            "pages": pages,
            "user_api_keys": user_api_keys,
            "research_context": [],
            "academic_papers": [],
            "literature_reviews": [],
            "methodologies": [],
            "comparison_matrix": [],
            "trends": [],
            "contradictions": [],
            "critique": "",
            "research_gaps": [],
            "citations": [],
            "fact_checks": [],
            "paper_sections": [],
            "final_output": {},
            "current_agent": "Research Agent",
            "logs": ["LangGraph initialized."]
        }
        
        try:
            # Run state machine sequentially
            agent_workflow.invoke(initial_state, config={"recursion_limit": 50})
        except Exception as e:
            import re
            err_str = re.sub(r"(['\"](?:groq|gemini|openai|anthropic|api_key|token)['\"]\s*:\s*['\"])[^'\"]+(['\"])", r"\1[REDACTED]\2", str(e), flags=re.IGNORECASE)
            print(f"Workflow execution failure: {err_str}")
            provider = "LLM"
            is_token_limit = "TOKEN_LIMIT_EXCEEDED" in err_str
            if is_token_limit:
                parts = err_str.split(":", 2)
                provider = parts[1].strip() if len(parts) > 1 else "LLM"
            # Send failure callback to Express
            try:
                requests.post(
                    f"{EXPRESS_API_URL}/api/agents/{run_id}/step",
                    json={
                        "stepName": "Writing Agent",
                        "status": "failed",
                        "logs": f"Workflow failed: {err_str}",
                        "overallStatus": "failed",
                        "result": {
                            "error": "TOKEN_LIMIT_EXCEEDED" if is_token_limit else err_str,
                            "provider": provider,
                            "message": f"Your {provider} token quota was exhausted. Please update your API key in Settings." if is_token_limit else err_str
                        }
                    },
                    timeout=30
                )
            except:
                pass

@app.post("/api/agent/run")
def trigger_agent(req: AgentRunRequest, bg_tasks: BackgroundTasks):
    if not _has_user_ai_key(req.user_api_keys):
        raise HTTPException(
            status_code=402,
            detail="API_KEY_REQUIRED: User-entered AI API keys are required. Personal server keys are disabled.",
        )
    # Execute workflow in background task with user keys
    bg_tasks.add_task(run_agent_workflow_in_background, req.run_id, req.project_id, req.query, req.workflow_type, req.format, req.pages, req.user_api_keys, req.user_id, req.ieee_profile)
    return {"status": "running"}

def _safe_cell_str(val: Any, fallback: str = "N/A") -> str:
    if val is None:
        return fallback
    if isinstance(val, list):
        joined = ", ".join(str(v).strip() for v in val if v is not None and str(v).strip())
        return joined or fallback
    if isinstance(val, dict):
        joined = ", ".join(f"{k}: {v}" for k, v in val.items() if v is not None)
        return joined or fallback
    text = str(val).strip()
    return text if text else fallback


def _extract_structured_paper_row(p: Dict[str, Any]) -> Dict[str, Any]:
    import re
    title = _safe_cell_str(p.get("title"), "Untitled Study")
    authors = _safe_cell_str(p.get("authors"), "Unknown Author")
    year = p.get("year") or "N/A"
    abstract = str(p.get("abstract") or "")
    meta = p.get("metadata") if isinstance(p.get("metadata"), dict) else {}

    method = _safe_cell_str(meta.get("method"), "")
    dataset = _safe_cell_str(meta.get("dataset"), "")
    results = _safe_cell_str(meta.get("results"), "")
    limitation = _safe_cell_str(meta.get("limitation"), "")
    accuracy = _safe_cell_str(meta.get("accuracy"), "")

    if not method:
        m = re.search(r"Method:\s*([^.]+)", abstract, re.IGNORECASE)
        if m:
            method = m.group(1).strip()
    if not dataset:
        m = re.search(r"Dataset:\s*([^.]+)", abstract, re.IGNORECASE)
        if m:
            dataset = m.group(1).strip()
    if not results:
        m = re.search(r"Results:\s*([^.]+)", abstract, re.IGNORECASE)
        if m:
            results = m.group(1).strip()
    if not limitation:
        m = re.search(r"Limitation:\s*([^.]+)", abstract, re.IGNORECASE)
        if m:
            limitation = m.group(1).strip()

    if not accuracy:
        acc_m = re.search(r"(\d{1,3}(?:\.\d+)?%|\b0?\.\d+\s*(?:F1|BLEU|ROUGE|Recall|AUC)\b)", f"{results} {abstract}", re.IGNORECASE)
        accuracy = acc_m.group(1) if acc_m else ("Reported" if results else "N/A")

    return {
        "Title": title,
        "Authors": authors,
        "Year": year,
        "Accuracy": accuracy or "N/A",
        "Method/Models": method or title,
        "Dataset": dataset or "Domain Corpus",
        "Strengths": results or (abstract[:160].strip() + ("..." if len(abstract) > 160 else "") if abstract else "Synthesized in project corpus"),
        "Weaknesses": limitation or "Requires further domain scaling & cross-benchmark validation",
    }


def _normalize_matrix_row(raw: Dict[str, Any], fallback_paper: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    fb = _extract_structured_paper_row(fallback_paper) if fallback_paper else {}
    lower_map = {str(k).strip().lower(): v for k, v in raw.items()}

    def pick(*keys: str, default: str = "N/A") -> str:
        for k in keys:
            if k in raw and raw[k] not in (None, ""):
                return _safe_cell_str(raw[k], default)
            lk = k.lower()
            if lk in lower_map and lower_map[lk] not in (None, ""):
                return _safe_cell_str(lower_map[lk], default)
        return default

    year_val = raw.get("Year") or lower_map.get("year") or fb.get("Year", "N/A")
    return {
        "Title": pick("Title", "paper", "paper_title", default=str(fb.get("Title", "Untitled Study"))),
        "Authors": pick("Authors", "author", default=str(fb.get("Authors", "Unknown Author"))),
        "Year": year_val,
        "Accuracy": pick("Accuracy", "score", "metric", "performance", default=str(fb.get("Accuracy", "N/A"))),
        "Method/Models": pick("Method/Models", "Method", "Methods", "Models", "model", "architecture", default=str(fb.get("Method/Models", "N/A"))),
        "Dataset": pick("Dataset", "datasets", "corpus", default=str(fb.get("Dataset", "N/A"))),
        "Strengths": pick("Strengths", "strength", "Results", "findings", default=str(fb.get("Strengths", "N/A"))),
        "Weaknesses": pick("Weaknesses", "weakness", "Limitation", "limitations", default=str(fb.get("Weaknesses", "N/A"))),
    }


@app.post("/api/comparison/matrix")
def get_comparison_matrix(req: ComparisonRequest):
    set_token_context(user_id=req.user_id, operation="Literature Comparison Matrix", project_id=req.project_id)
    columns = ["Title", "Authors", "Year", "Accuracy", "Method/Models", "Dataset", "Strengths", "Weaknesses"]
    papers_info: List[Dict[str, Any]] = []
    try:
        for p_id in req.paper_ids:
            res = requests.get(f"{EXPRESS_API_URL}/api/papers/{p_id}", timeout=15)
            if res.status_code == 200:
                papers_info.append(res.json())

        if not papers_info:
            return {"columns": columns, "rows": []}

        # First check if all papers already carry rich structured metadata from AgentRun
        structured_rows = [_extract_structured_paper_row(p) for p in papers_info]

        if not _has_user_ai_key(req.user_api_keys):
            return {"columns": columns, "rows": structured_rows}

        from agents.router import parse_json_list_of_dicts
        system = (
            "You are an Academic Literature Comparison Assistant.\n"
            "Compare the list of papers provided in the prompt. "
            "Output ONLY a valid JSON array (list) of objects, one for each paper, with exact string values for keys:\n"
            "- Title\n"
            "- Authors\n"
            "- Year\n"
            "- Accuracy (numeric percentage or metric value from the abstract/results, or 'Reported' / 'N/A')\n"
            "- Method/Models (concise model/architecture/algorithm name)\n"
            "- Dataset (evaluation datasets or benchmarks)\n"
            "- Strengths (concise key result or strength)\n"
            "- Weaknesses (concise limitation or weakness)"
        )

        user_prompt = "Papers to compare:\n"
        for p in papers_info:
            user_prompt += (
                f"Paper: {p.get('title')}\n"
                f"Authors: {', '.join(p.get('authors', []))}\n"
                f"Year: {p.get('year')}\n"
                f"Abstract: {p.get('abstract', '')}\n\n"
            )

        res_text = call_llm(system, user_prompt, user_api_keys=req.user_api_keys)
        parsed_rows = parse_json_list_of_dicts(res_text)
        normalized_rows = [
            _normalize_matrix_row(r, papers_info[idx] if idx < len(papers_info) else None)
            for idx, r in enumerate(parsed_rows)
        ]

        return {"columns": columns, "rows": normalized_rows or structured_rows}
    except Exception as e:
        print(f"Error in comparison matrix: {e}")
        rows = [_extract_structured_paper_row(p) for p in papers_info]
        return {"columns": columns, "rows": rows}

# Graph Learning Node Models & Routes
class LearningNodeGenerateRequest(BaseModel):
    project_id: str
    node_id: str
    label: str
    node_type: str
    context_papers: List[Dict[str, Any]] = []
    connected_nodes: List[Dict[str, Any]] = []
    connected_links: List[Dict[str, Any]] = []
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

class LearningNodeAskRequest(BaseModel):
    project_id: str
    node_id: str
    label: str
    node_type: str
    question: str
    node_details: Dict[str, Any]
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/graph/learning-node")
def generate_node_learning(req: LearningNodeGenerateRequest):
    set_token_context(user_id=req.user_id, operation="Learning Node Generation", project_id=req.project_id)
    try:
        result = generate_learning_node_details(
            project_id=req.project_id,
            node_id=req.node_id,
            label=req.label,
            node_type=req.node_type,
            context_papers=req.context_papers,
            connected_nodes=req.connected_nodes,
            connected_links=req.connected_links,
            user_api_keys=req.user_api_keys
        )
        return result
    except Exception as e:
        print(f"Error generating learning node: {e}")
        return {"success": False, "error": str(e)}

@app.post("/api/graph/learning-node/ask")
def ask_node_learning(req: LearningNodeAskRequest):
    set_token_context(user_id=req.user_id, operation="Learning Tutor Q&A", project_id=req.project_id)
    if not _has_user_ai_key(req.user_api_keys):
        return {"success": False, "error": "API_KEY_REQUIRED: Please enter your AI API keys in Settings."}
    try:
        answer = answer_learning_node_question(
            label=req.label,
            node_type=req.node_type,
            question=req.question,
            node_details=req.node_details,
            user_api_keys=req.user_api_keys
        )
        return {"success": True, "answer": answer}
    except Exception as e:
        print(f"Error answering learning node question: {e}")
        return {"success": False, "error": str(e)}

class DescriptionGenerateRequest(BaseModel):
    name: str
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/project/generate-description")
def generate_project_description(req: DescriptionGenerateRequest):
    set_token_context(user_id=req.user_id, operation="Project Description Generation")
    if not _has_user_ai_key(req.user_api_keys):
        return {"success": False, "error": "API_KEY_REQUIRED: Please enter your AI API keys in Settings."}
    try:
        system = (
            "You are an Academic Workspace Description Assistant.\n"
            "Given the name of a research project, generate a concise, professional, and academically sound description of the project's scope, variables, and potential research directions. "
            "Output only the description itself in a single paragraph. Do not include any introductory phrases, bullet points, headers, or quotes. Keep it under 250 characters."
        )
        prompt = f"Generate a project description for the research project named: '{req.name}'"
        description = call_llm(system, prompt, user_api_keys=req.user_api_keys).strip()
        description = description.strip("\"'")
        return {"success": True, "description": description}
    except Exception as e:
        print(f"Error generating description: {e}")
        return {"success": False, "error": str(e)}

class GapsGenerateRequest(BaseModel):
    name: str
    description: str
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/project/generate-gaps")
def generate_project_gaps(req: GapsGenerateRequest):
    set_token_context(user_id=req.user_id, operation="Research Gap Generation")
    if not _has_user_ai_key(req.user_api_keys):
        return {"success": False, "error": "API_KEY_REQUIRED: Please enter your AI API keys in Settings."}
    try:
        system = (
            "You are an Academic Research Gap Assistant.\n"
            "Given the name and description of a research project, generate 3 potential research gaps/directions. "
            "Return the result STRICTLY as a JSON array of objects. Each object MUST have the following keys:\n"
            "- 'title': A short, clear title for the research gap.\n"
            "- 'description': A detailed explanation of the limitation, future work, or gap.\n"
            "- 'category': One of: 'methodological', 'empirical', 'theoretical', 'dataset', 'other'.\n"
            "- 'impactScore': An integer between 1 and 10 representing academic impact.\n"
            "- 'feasibilityScore': An integer between 1 and 10 representing execution feasibility.\n"
            "- 'evidence': A list of string quotes/statements representing hypothetical or extracted reference points (provide 1-2 realistic academic quotes).\n"
            "Do not output markdown code blocks, XML tags, or any text other than the valid JSON array."
        )
        prompt = f"Project Name: {req.name}\nProject Description: {req.description}"
        gaps_json_str = call_llm(system, prompt, user_api_keys=req.user_api_keys).strip()
        
        # Clean potential markdown output
        if gaps_json_str.startswith("```json"):
            gaps_json_str = gaps_json_str[7:]
        elif gaps_json_str.startswith("```"):
            gaps_json_str = gaps_json_str[3:]
        if gaps_json_str.endswith("```"):
            gaps_json_str = gaps_json_str[:-3]
        gaps_json_str = gaps_json_str.strip()
        
        import json
        gaps_list = json.loads(gaps_json_str)
        if isinstance(gaps_list, dict):
            if "gaps" in gaps_list:
                gaps_list = gaps_list["gaps"]
            elif "research_gaps" in gaps_list:
                gaps_list = gaps_list["research_gaps"]
            else:
                gaps_list = [gaps_list]
        
        # Normalize categories to match mongoose enums
        for g in gaps_list:
            cat = str(g.get("category", "other")).lower().strip()
            if cat.startswith("methodolog"):
                g["category"] = "methodological"
            elif cat.startswith("theor"):
                g["category"] = "theoretical"
            elif cat.startswith("empiric"):
                g["category"] = "empirical"
            elif cat in ["dataset", "data"]:
                g["category"] = "dataset"
            else:
                g["category"] = "other"

        return {"success": True, "gaps": gaps_list}
    except Exception as e:
        print(f"Error generating gaps: {e}")
        return {"success": False, "error": str(e)}

class SingleGapGenerateRequest(BaseModel):
    name: str
    description: str
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/project/generate-single-gap")
def generate_project_single_gap(req: SingleGapGenerateRequest):
    set_token_context(user_id=req.user_id, operation="Single Gap Generation")
    if not _has_user_ai_key(req.user_api_keys):
        return {"success": False, "error": "API_KEY_REQUIRED: Please enter your AI API keys in Settings."}
    try:
        system = (
            "You are an Academic Research Gap Assistant.\n"
            "Given the name and description of a research project, generate exactly ONE potential research gap/direction. "
            "Return the result STRICTLY as a JSON object with the following keys:\n"
            "- 'title': A short, clear title for the research gap.\n"
            "- 'description': A detailed explanation of the limitation, future work, or gap.\n"
            "- 'category': One of: 'methodological', 'empirical', 'theoretical', 'dataset', 'other'.\n"
            "- 'impactScore': An integer between 1 and 10 representing academic impact.\n"
            "- 'feasibilityScore': An integer between 1 and 10 representing execution feasibility.\n"
            "- 'evidence': A list of string quotes/statements representing hypothetical or extracted reference points (provide 1-2 realistic academic quotes).\n"
            "Do not output markdown code blocks, XML tags, or any text other than the valid JSON object."
        )
        prompt = f"Project Name: {req.name}\nProject Description: {req.description}"
        gap_json_str = call_llm(system, prompt, user_api_keys=req.user_api_keys).strip()
        
        # Clean potential markdown output
        if gap_json_str.startswith("```json"):
            gap_json_str = gap_json_str[7:]
        elif gap_json_str.startswith("```"):
            gap_json_str = gap_json_str[3:]
        if gap_json_str.endswith("```"):
            gap_json_str = gap_json_str[:-3]
        gap_json_str = gap_json_str.strip()
        
        import json
        gap_obj = json.loads(gap_json_str)
        # Normalize category
        cat = str(gap_obj.get("category", "other")).lower().strip()
        if cat.startswith("methodolog"):
            gap_obj["category"] = "methodological"
        elif cat.startswith("theor"):
            gap_obj["category"] = "theoretical"
        elif cat.startswith("empiric"):
            gap_obj["category"] = "empirical"
        elif cat in ["dataset", "data"]:
            gap_obj["category"] = "dataset"
        else:
            gap_obj["category"] = "other"
            
        return {"success": True, "gap": gap_obj}
    except Exception as e:
        print(f"Error generating single gap: {e}")
        return {"success": False, "error": str(e)}

# ==============================================================================
# FORMATEX API INTEGRATION ROUTES
# ==============================================================================

class FormaTexFormatRequest(BaseModel):
    manuscript: Any
    style: str = "IEEE"
    publication_type: Optional[str] = None
    strict: bool = False

class FormaTexCompileRequest(BaseModel):
    latex: str
    engine: str = "auto"
    bibtex: str = ""
    publication_type: Optional[str] = None

class FormaTexIEEEBuildRequest(BaseModel):
    manuscript: Any
    publication_type: Optional[str] = None
    strict: bool = False
    compile_pdf: bool = True
    max_retries: int = 3

class FormaTexValidateRequest(BaseModel):
    latex: str
    style: str = "IEEE"
    publication_type: Optional[str] = None

class FormaTexComplianceRequest(BaseModel):
    latex: str
    style: str
    publication_type: Optional[str] = None

@app.get("/api/formatex/ieee/profiles")
def formatex_ieee_profiles():
    try:
        from formatex.engine.template_manager import list_ieee_profiles
        return {"success": True, "profiles": list_ieee_profiles()}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/formatex/ieee/build")
def formatex_ieee_build(req: FormaTexIEEEBuildRequest):
    """End-to-end IEEE formatting, BibTeX generation, local TeX compile, PyMuPDF validation & auto-correction."""
    import base64
    import uuid
    from formatex.engine.template_manager import AmbiguousProfileError
    try:
        out = FormaTeXService.format_and_validate_ieee(
            req.manuscript,
            publication_type=req.publication_type,
            strict=req.strict,
            compile_pdf=req.compile_pdf,
            max_retries=req.max_retries,
        )
        pdf_bytes = out.get("pdf_bytes")
        file_path = None
        pdf_b64 = None
        if pdf_bytes:
            uploads_dir = "/usr/src/app/uploads" if os.path.exists("/usr/src/app/uploads") else "uploads"
            os.makedirs(uploads_dir, exist_ok=True)
            filename = f"paper_ieee_{uuid.uuid4().hex}.pdf"
            abs_out = os.path.join(uploads_dir, filename)
            with open(abs_out, "wb") as f:
                f.write(pdf_bytes)
            file_path = f"uploads/{filename}"
            pdf_b64 = base64.b64encode(pdf_bytes).decode("utf-8")

        report = out.get("validation_report") or {}
        # Only mark hard failure when PDF compilation itself failed (0 bytes). If PDF compiled cleanly,
        # return the PDF alongside the explicit PASS/WARNING/FAIL validationReport so users still receive their PDF.
        if req.compile_pdf and not pdf_bytes:
            return {
                "success": False,
                "error": "; ".join(report.get("errors") or ["IEEE PDF compilation failed."]),
                "profile": out.get("profile"),
                "latex": out.get("latex"),
                "bibtex": out.get("bibtex"),
                "filePath": file_path,
                "pdfBase64": pdf_b64,
                "validationReport": report,
            }

        return {
            "success": True,
            "profile": out.get("profile"),
            "latex": out.get("latex"),
            "bibtex": out.get("bibtex"),
            "filePath": file_path,
            "pdfBase64": pdf_b64,
            "validationReport": report,
        }
    except AmbiguousProfileError as ape:
        return {
            "success": False,
            "clarificationRequired": True,
            "error": str(ape),
            "options": ape.options,
        }
    except Exception as e:
        print(f"Error in /api/formatex/ieee/build: {e}")
        return {"success": False, "error": str(e)}

@app.post("/api/formatex/format")
def formatex_format(req: FormaTexFormatRequest):
    from formatex.engine.template_manager import AmbiguousProfileError
    try:
        style_methods = {
            "SPRINGER": FormaTeXService.formatSpringer,
            "ACM": FormaTeXService.formatACM,
            "ELSEVIER": FormaTeXService.formatElsevier,
            "HARVARD": FormaTeXService.formatHarvard,
            "APA": FormaTeXService.formatAPA
        }
        
        style_upper = req.style.upper() if isinstance(req.style, str) else "IEEE"
        if style_upper.startswith("IEEE") or req.publication_type:
            out = FormaTeXService.format_and_validate_ieee(
                req.manuscript,
                publication_type=req.publication_type or (req.style if style_upper != "IEEE" else None),
                strict=req.strict,
                compile_pdf=False,
            )
            return {
                "success": True,
                "latex": out["latex"],
                "bibtex": out["bibtex"],
                "profile": out["profile"],
                "validationReport": out["validation_report"],
            }

        style_fn = style_methods.get(style_upper, FormaTeXService.formatIEEE)
        latex = style_fn(req.manuscript)
        return {"success": True, "latex": latex}
    except AmbiguousProfileError as ape:
        return {"success": False, "clarificationRequired": True, "error": str(ape), "options": ape.options}
    except Exception as e:
        print(f"Error in /api/formatex/format: {e}")
        return {"success": False, "error": str(e)}

@app.post("/api/formatex/compile")
def formatex_compile(req: FormaTexCompileRequest):
    try:
        import base64
        pdf_bytes, errors = FormaTeXService.compile_latex(req.latex, req.engine, bibtex=req.bibtex)
        if not pdf_bytes:
            raise Exception(f"LaTeX compilation failed: {'; '.join(errors)}")
            
        # Save to uploads folder
        uploads_dir = "/usr/src/app/uploads"
        if not os.path.exists(uploads_dir):
            uploads_dir = "uploads"
            os.makedirs(uploads_dir, exist_ok=True)
            
        import uuid
        filename = f"paper_formatex_{uuid.uuid4().hex}.pdf"
        file_path = os.path.join(uploads_dir, filename)
        
        with open(file_path, "wb") as f:
            f.write(pdf_bytes)

        val_res = FormaTeXService.validate_formatting(
            req.latex, style="IEEE", publication_type=req.publication_type, pdf_bytes=pdf_bytes
        )
            
        return {
            "success": True, 
            "filePath": f"uploads/{filename}",
            "pdfBase64": base64.b64encode(pdf_bytes).decode("utf-8"),
            "errors": errors,
            "validationReport": val_res.get("report"),
        }
    except Exception as e:
        print(f"Error in /api/formatex/compile: {e}")
        return {"success": False, "error": str(e)}

@app.post("/api/formatex/validate")
def formatex_validate(req: FormaTexValidateRequest):
    try:
        result = FormaTeXService.validate_formatting(req.latex, style=req.style, publication_type=req.publication_type)
        return {"success": True, "result": result}
    except Exception as e:
        print(f"Error in /api/formatex/validate: {e}")
        return {"success": False, "error": str(e)}

@app.post("/api/formatex/compliance")
def formatex_compliance(req: FormaTexComplianceRequest):
    try:
        result = FormaTeXService.generate_compliance_report(req.latex, req.style, publication_type=req.publication_type)
        return {"success": True, "result": result}
    except Exception as e:
        print(f"Error in /api/formatex/compliance: {e}")
        return {"success": False, "error": str(e)}


class AutoCorrectRequest(BaseModel):
    html_content: str

@app.post("/api/formatex/auto-correct")
def formatex_auto_correct(req: AutoCorrectRequest):
    """
    Applies the content formatting enhancement pass directly to editor HTML content.
    Returns the corrected/formatted HTML content.
    """
    try:
        from agents.router import _enhance_sections_content
        # Wrap the flat HTML content in a single mock section
        sections = [{"title": "Content", "heading": "Content", "content": req.html_content}]
        enhanced = _enhance_sections_content(sections)
        corrected = enhanced[0]["content"] if enhanced else req.html_content
        return {"success": True, "htmlContent": corrected}
    except Exception as e:
        print(f"Error in /api/formatex/auto-correct: {e}")
        return {"success": False, "error": str(e)}

class GenerateVisualRequest(BaseModel):
    prompt: str
    visual_type: str = "diagram"  # "diagram" | "table" | "formula"
    raw_content: Optional[str] = None
    size: str = "1024*1024"
    user_id: Optional[str] = None
    user_api_keys: Optional[Dict[str, Any]] = None

@app.post("/api/visuals/generate")
def api_generate_visual(req: GenerateVisualRequest):
    """
    Generates an academic visual (diagram, table figure, or formula figure)
    strictly using the user's supplied API keys.
    """
    set_token_context(user_id=req.user_id, operation=f"Visual Generation ({req.visual_type})")
    if not _has_user_ai_key(req.user_api_keys, include_visual_providers=True):
        return {
            "success": False,
            "error": "API_KEY_REQUIRED: Please enter your API keys in Settings to generate AI visuals."
        }
    try:
        from services.visual_generator import generate_visual
        effective_prompt = req.prompt or req.raw_content or "Academic system architecture diagram"
        img_path = generate_visual(
            effective_prompt,
            visual_type=req.visual_type,
            size=req.size,
            user_api_keys=req.user_api_keys,
        )
        if img_path:
            return {"success": True, "image_url": img_path, "visual_type": req.visual_type}
        return {"success": False, "error": "Visual generation could not produce an image. You can upload or replace visuals manually in Writing Workspace."}
    except Exception as e:
        print(f"Error in /api/visuals/generate: {e}")
        return {"success": False, "error": str(e)}


class FormaTexRepairSectionsRequest(BaseModel):
    sections: List[Dict[str, Any]]

class FormaTexRepairPaperRequest(BaseModel):
    paper_id: str
    project_id: str

@app.post("/api/formatex/repair-sections")
def formatex_repair_sections(req: FormaTexRepairSectionsRequest):
    """
    Applies the FormaTeX content enhancement pass to a list of paper sections.
    Returns the enhanced sections. Used by the frontend to re-format existing papers.
    """
    try:
        from agents.router import _enhance_sections_content
        enhanced = _enhance_sections_content(req.sections)
        return {"success": True, "sections": enhanced}
    except Exception as e:
        print(f"Error in /api/formatex/repair-sections: {e}")
        return {"success": False, "error": str(e)}


@app.post("/api/formatex/repair-paper")
def formatex_repair_paper(req: FormaTexRepairPaperRequest):
    """
    Fetches a saved paper from Express/MongoDB by paper_id, runs the FormaTeX
    content enhancement pass, and saves the enhanced sections back. 
    """
    try:
        from agents.router import _enhance_sections_content

        # Fetch the paper from Express
        paper_res = requests.get(
            f"{EXPRESS_API_URL}/api/projects/{req.project_id}/generated-papers",
            timeout=15
        )
        if paper_res.status_code != 200:
            return {"success": False, "error": f"Failed to fetch papers: {paper_res.status_code}"}

        papers = paper_res.json()
        target = next((p for p in papers if str(p.get("_id")) == req.paper_id), None)
        if not target:
            return {"success": False, "error": f"Paper {req.paper_id} not found"}

        sections = target.get("sections", [])
        if not sections:
            return {"success": False, "error": "Paper has no sections to repair"}

        # Run enhancement pass
        enhanced_sections = _enhance_sections_content(sections)

        # Save back to Express
        save_res = requests.put(
            f"{EXPRESS_API_URL}/api/projects/{req.project_id}/generated-papers",
            json={
                "paperId": req.paper_id,
                "sections": enhanced_sections,
                "title": target.get("title"),
                "references": target.get("references", []),
                "outline": target.get("outline", [])
            },
            timeout=30
        )

        if save_res.status_code != 200:
            return {"success": False, "error": f"Failed to save repaired paper: {save_res.status_code}"}

        return {
            "success": True,
            "paperId": req.paper_id,
            "sectionsEnhanced": len(enhanced_sections),
            "message": "Paper content successfully enhanced with FormaTeX."
        }
    except Exception as e:
        print(f"Error in /api/formatex/repair-paper: {e}")
        return {"success": False, "error": str(e)}


class IntegritySectionInput(BaseModel):
    title: str = "Body"
    content: str = ""


class IntegrityLocalSourceInput(BaseModel):
    source_id: Optional[str] = None
    title: str = "Local Source"
    authors: List[str] = []
    year: Optional[int] = None
    doi: Optional[str] = ""
    url: Optional[str] = ""
    content: str = ""
    text: Optional[str] = None


class IntegrityAnalyzeRequest(BaseModel):
    title: str = "Untitled"
    sections: List[IntegritySectionInput] = []
    references: List[str] = []
    full_text: Optional[str] = None
    local_sources: List[IntegrityLocalSourceInput] = []
    enable_external_lookup: bool = True


@app.post("/api/integrity/analyze")
async def analyze_academic_integrity(req: IntegrityAnalyzeRequest):
    if not req.sections and not (req.full_text and req.full_text.strip()):
        raise HTTPException(status_code=400, detail="Either 'sections' or non-empty 'full_text' must be provided.")
    try:
        service = get_integrity_service()
        sections_dict = [{"title": s.title, "content": s.content} for s in req.sections]
        sources_dict = [
            {
                "source_id": s.source_id or s.title,
                "title": s.title,
                "authors": s.authors,
                "year": s.year,
                "doi": s.doi or "",
                "url": s.url or "",
                "text": s.text if s.text is not None else s.content,
            }
            for s in req.local_sources
        ]
        result = await asyncio.to_thread(
            service.analyze_document,
            title=req.title,
            sections=sections_dict,
            references=req.references,
            full_text=req.full_text,
            local_sources=sources_dict,
            enable_external_lookup=req.enable_external_lookup,
        )
        return {"success": True, "report": result}
    except HTTPException:
        raise
    except Exception as exc:
        print(f"Error in /api/integrity/analyze: {exc}")
        raise HTTPException(status_code=500, detail=f"Academic integrity analysis failed: {exc}")


class ProbeQuotasRequest(BaseModel):
    user_api_keys: Optional[Dict[str, Any]] = None


@app.post("/api/user/probe-quotas")
def probe_live_provider_quotas(req: ProbeQuotasRequest):
    """
    Fetches live token rate-limit headers from the user's configured API keys
    (Groq, OpenAI, Anthropic) and reports published free-tier baselines for
    Gemini (250,000 TPM) & Qwen (1,000,000 Free Grant) without reading .env keys.
    """
    from agents.router import _extract_user_key

    keys = req.user_api_keys or {}
    quotas: Dict[str, Any] = {}

    def _safe_int(val):
        try:
            return int(float(val)) if val is not None else None
        except Exception:
            return None

    groq_key = _extract_user_key(keys, "groq", "groqApiKey", "GROQ_API_KEY")
    if groq_key:
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={"model": "llama-3.3-70b-versatile", "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
                timeout=10,
            )
            quotas["groq"] = {
                "ok": r.status_code in (200, 429),
                "limit_tokens": _safe_int(r.headers.get("x-ratelimit-limit-tokens")),
                "remaining_tokens": _safe_int(r.headers.get("x-ratelimit-remaining-tokens")),
                "source": "Live Groq Rate-Limit Header",
            }
        except Exception:
            quotas["groq"] = {"ok": False}

    openai_key = _extract_user_key(keys, "openai", "openaiApiKey", "OPENAI_API_KEY")
    if openai_key:
        try:
            r = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
                timeout=10,
            )
            quotas["openai"] = {
                "ok": r.status_code in (200, 429),
                "limit_tokens": _safe_int(r.headers.get("x-ratelimit-limit-tokens")),
                "remaining_tokens": _safe_int(r.headers.get("x-ratelimit-remaining-tokens")),
                "source": "Live OpenAI Rate-Limit Header",
            }
        except Exception:
            quotas["openai"] = {"ok": False}

    anthropic_key = _extract_user_key(keys, "anthropic", "anthropicApiKey", "ANTHROPIC_API_KEY")
    if anthropic_key:
        try:
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": anthropic_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json={"model": "claude-3-5-haiku-latest", "messages": [{"role": "user", "content": "ok"}], "max_tokens": 1},
                timeout=10,
            )
            quotas["anthropic"] = {
                "ok": r.status_code in (200, 429),
                "limit_tokens": _safe_int(r.headers.get("anthropic-ratelimit-tokens-limit")),
                "remaining_tokens": _safe_int(r.headers.get("anthropic-ratelimit-tokens-remaining")),
                "source": "Live Anthropic Rate-Limit Header",
            }
        except Exception:
            quotas["anthropic"] = {"ok": False}

    gemini_key = _extract_user_key(keys, "gemini", "geminiApiKey", "GEMINI_API_KEY")
    if gemini_key:
        quotas["gemini"] = {
            "ok": True,
            "limit_tokens": 250000,
            "source": "Google AI Studio Free Tier (250,000 TPM rate window)",
        }

    qwen_key = _extract_user_key(keys, "qwen", "qwenApiKey", "dashscope", "dashscopeApiKey", "QWEN_API_KEY", "DASHSCOPE_API_KEY")
    if qwen_key:
        quotas["qwen"] = {
            "ok": True,
            "limit_tokens": 1000000,
            "source": "Alibaba Cloud Model Studio Free Quota (1,000,000 / model)",
        }

    return {"success": True, "quotas": quotas}


@app.api_route("/", methods=["GET", "HEAD"])
def home():
    return {"service": "ResearcherGPT AI Engine", "status": "active"}
