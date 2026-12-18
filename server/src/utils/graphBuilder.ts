import axios from 'axios';
import KnowledgeGraph, { IGraphNode, IGraphLink } from '../models/Graph.js';
import Paper from '../models/Paper.js';
import Citation from '../models/Citation.js';
import Gap from '../models/Gap.js';
import GeneratedPaper from '../models/GeneratedPaper.js';
import { ExtractedUserKeys } from './userKeys.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

const ENTITY_TYPE_STYLE: Record<string, { color: string; val: number }> = {
  paper: { color: '#6366f1', val: 4 },
  author: { color: '#10b981', val: 2.5 },
  method: { color: '#f59e0b', val: 3 },
  dataset: { color: '#ec4899', val: 2.5 },
  concept: { color: '#06b6d4', val: 2 },
  technology: { color: '#8b5cf6', val: 2.5 },
  metric: { color: '#14b8a6', val: 2 },
  result: { color: '#22c55e', val: 2 },
  institution: { color: '#3b82f6', val: 2.5 },
  keyword: { color: '#06b6d4', val: 2 },
};

const VALID_TYPES = new Set(Object.keys(ENTITY_TYPE_STYLE));

const slugify = (prefix: string, label: string): string => {
  const cleaned = label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return `${prefix}_${(cleaned || 'entity').slice(0, 60)}`;
};

const normalizeNode = (n: any): IGraphNode => {
  const rawType = String(n?.type || 'concept').toLowerCase().trim();
  const type = (VALID_TYPES.has(rawType) ? rawType : 'concept') as IGraphNode['type'];
  const style = ENTITY_TYPE_STYLE[type] || ENTITY_TYPE_STYLE.concept;
  return {
    id: String(n?.id || slugify(type, String(n?.label || 'node'))),
    label: String(n?.label || n?.id || 'Entity').slice(0, 120),
    type,
    val: typeof n?.val === 'number' && Number.isFinite(n.val) ? n.val : style.val,
    color: n?.color || style.color,
  };
};

/**
 * Deterministic Node-side fallback graph builder from persisted MongoDB documents
 * (Papers, Citations, Gaps, GeneratedPapers). Ensures a rich, connected graph
 * even when the Python AI service is offline or rate-limited.
 */
async function buildLocalGraphFromDB(projectId: string): Promise<{ nodes: IGraphNode[]; links: IGraphLink[] }> {
  const [papers, citations, gaps, generatedPapers] = await Promise.all([
    Paper.find({ projectId }).sort({ createdAt: -1 }).limit(25),
    Citation.find({ projectId }).sort({ createdAt: -1 }).limit(20),
    Gap.find({ projectId }).sort({ createdAt: -1 }).limit(10),
    GeneratedPaper.find({ projectId }).sort({ createdAt: -1 }).limit(5),
  ]);

  const nodeMap = new Map<string, IGraphNode>();
  const canonMap = new Map<string, string>();
  const linkSet = new Set<string>();
  const links: IGraphLink[] = [];

  const ensureNode = (rawId: string, label: string, rawType: IGraphNode['type'], customVal?: number): string => {
    const cleanLabel = String(label || rawId).trim().slice(0, 120);
    const key = `${rawType}::${cleanLabel.toLowerCase()}`;
    const existing = canonMap.get(key);
    if (existing) return existing;
    const style = ENTITY_TYPE_STYLE[rawType] || ENTITY_TYPE_STYLE.concept;
    const id = nodeMap.has(rawId) ? slugify(rawType, cleanLabel) : rawId;
    nodeMap.set(id, {
      id,
      label: cleanLabel,
      type: rawType,
      val: customVal ?? style.val,
      color: style.color,
    });
    canonMap.set(key, id);
    return id;
  };

  const addLink = (source: string, target: string, label: string) => {
    if (!source || !target || source === target) return;
    const key = source < target ? `${source}|${target}|${label}` : `${target}|${source}|${label}`;
    if (linkSet.has(key)) return;
    linkSet.add(key);
    links.push({ source, target, label });
  };

  // 1. Add uploaded & synthesized literature papers
  for (const p of papers) {
    const pId = ensureNode(`paper_${p._id.toString()}`, p.title || 'Untitled Paper', 'paper', 4);
    const authors = Array.isArray(p.authors) ? p.authors : [];
    for (const author of authors.slice(0, 3)) {
      if (!author || /unknown/i.test(author)) continue;
      const aId = ensureNode(slugify('author', author), author, 'author', 2.4);
      addLink(pId, aId, 'authored_by');
    }

    const meta = (p.metadata && typeof p.metadata === 'object' ? p.metadata : {}) as Record<string, any>;
    const abstract = String(p.abstract || '');
    const methodText = meta.method || abstract.match(/Method:\s*([^.]+)/i)?.[1] || '';
    const datasetText = meta.dataset || abstract.match(/Dataset:\s*([^.]+)/i)?.[1] || '';

    if (methodText) {
      for (const m of String(methodText).split(/[,;]/).slice(0, 2)) {
        const clean = m.trim();
        if (clean.length > 2 && !/^n\/?a$/i.test(clean)) {
          const mId = ensureNode(slugify('method', clean), clean, 'method', 3);
          addLink(pId, mId, 'implements');
        }
      }
    }

    if (datasetText) {
      for (const d of String(datasetText).split(/[,;]/).slice(0, 2)) {
        const clean = d.trim();
        if (clean.length > 1 && !/^n\/?a$/i.test(clean)) {
          const dId = ensureNode(slugify('dataset', clean), clean, 'dataset', 2.5);
          addLink(pId, dId, 'evaluates_on');
        }
      }
    }
  }

  // 2. Include verified citations not already added as papers
  for (const c of citations.slice(0, 12)) {
    const cTitle = String(c.title || '').trim();
    if (!cTitle) continue;
    const pId = ensureNode(`paper_cit_${c._id.toString()}`, cTitle, 'paper', 3.6);
    for (const author of (c.authors || []).slice(0, 2)) {
      if (!author || /unknown/i.test(author)) continue;
      const aId = ensureNode(slugify('author', author), author, 'author', 2.2);
      addLink(pId, aId, 'authored_by');
    }
    if (c.journal) {
      const jId = ensureNode(slugify('institution', c.journal), c.journal, 'institution', 2.2);
      addLink(pId, jId, 'published_in');
    }
  }

  // 3. Connect primary generated manuscripts to research gaps & central concepts
  const rootPaperIds = Array.from(nodeMap.values())
    .filter((n) => n.type === 'paper')
    .map((n) => n.id);

  for (const gp of generatedPapers.slice(0, 2)) {
    const gpId = ensureNode(`paper_gen_${gp._id.toString()}`, gp.title || 'Synthesized Manuscript', 'paper', 4.5);
    for (const targetPaperId of rootPaperIds.slice(0, 6)) {
      addLink(gpId, targetPaperId, 'synthesizes');
    }
  }

  for (const g of gaps.slice(0, 5)) {
    const conceptId = ensureNode(slugify('concept', g.title || g.category || 'Research Gap'), g.title || 'Research Gap', 'concept', 2.4);
    for (const targetPaperId of rootPaperIds.slice(0, 3)) {
      addLink(targetPaperId, conceptId, 'identifies_gap');
    }
  }

  // Scale val by connection count
  const degreeMap = new Map<string, number>();
  for (const l of links) {
    degreeMap.set(l.source, (degreeMap.get(l.source) || 0) + 1);
    degreeMap.set(l.target, (degreeMap.get(l.target) || 0) + 1);
  }
  const nodes = Array.from(nodeMap.values()).map((n) => {
    const base = ENTITY_TYPE_STYLE[n.type]?.val || 2;
    const deg = degreeMap.get(n.id) || 0;
    return { ...n, val: Number(Math.min(5.5, base + deg * 0.2).toFixed(2)) };
  });

  return { nodes, links };
}

/**
 * Rebuilds and persists the project's KnowledgeGraph in MongoDB.
 * Attempts FastAPI AI graph generation first, then enriches/falls back locally from DB docs.
 */
export async function rebuildProjectGraph(
  projectId: string,
  userApiKeys?: ExtractedUserKeys | null
): Promise<{ nodes: IGraphNode[]; links: IGraphLink[] }> {
  let nodes: IGraphNode[] = [];
  let links: IGraphLink[] = [];

  try {
    const aiRes = await axios.post(
      `${AI_SERVICE_URL}/api/graph/generate`,
      {
        project_id: projectId,
        user_api_keys: userApiKeys || null,
      },
      { timeout: 25000 }
    );
    if (aiRes.data?.success && Array.isArray(aiRes.data.nodes) && aiRes.data.nodes.length > 0) {
      nodes = aiRes.data.nodes.map(normalizeNode);
      const validIds = new Set(nodes.map((n) => n.id));
      links = (Array.isArray(aiRes.data.links) ? aiRes.data.links : [])
        .filter((l: any) => l?.source && l?.target && validIds.has(String(l.source)) && validIds.has(String(l.target)))
        .map((l: any) => ({
          source: String(l.source),
          target: String(l.target),
          label: String(l.label || 'relates_to'),
        }));
    }
  } catch (err: any) {
    console.warn(`[graphBuilder] AI graph generation fallback for ${projectId}:`, err?.message || err);
  }

  // Fallback or supplement if AI graph returned sparse/empty
  if (nodes.length === 0) {
    const localGraph = await buildLocalGraphFromDB(projectId);
    nodes = localGraph.nodes;
    links = localGraph.links;
  }

  if (nodes.length > 0) {
    await KnowledgeGraph.findOneAndUpdate(
      { projectId },
      { nodes, links },
      { upsert: true, new: true }
    );
  }

  return { nodes, links };
}
