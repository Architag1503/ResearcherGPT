import { Request, Response } from 'express';
import axios from 'axios';
import Paper from '../models/Paper.js';
import AgentRun from '../models/AgentRun.js';
import { getUserApiKeys, hasAllRequiredUserKeys, hasAnyUserKey } from '../utils/userKeys.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

const MATRIX_COLUMNS = [
  'Title',
  'Authors',
  'Year',
  'Accuracy',
  'Method/Models',
  'Dataset',
  'Strengths',
  'Weaknesses',
];

const toSafeString = (val: any, fallback = 'N/A'): string => {
  if (val === null || val === undefined) return fallback;
  if (Array.isArray(val)) {
    const joined = val.map((v) => String(v || '').trim()).filter(Boolean).join(', ');
    return joined || fallback;
  }
  if (typeof val === 'object') {
    const joined = Object.entries(val)
      .filter(([, v]) => v !== null && v !== undefined)
      .map(([k, v]) => `${k}: ${v}`)
      .join(', ');
    return joined || fallback;
  }
  const str = String(val).trim();
  return str || fallback;
};

const extractStructuredRowFromPaper = (p: any) => {
  const abstract = String(p.abstract || '');
  const meta = p.metadata && typeof p.metadata === 'object' ? p.metadata : {};

  const method =
    toSafeString(meta.method, '') ||
    abstract.match(/Method:\s*([^.]+)/i)?.[1]?.trim() ||
    p.title;
  const dataset =
    toSafeString(meta.dataset, '') ||
    abstract.match(/Dataset:\s*([^.]+)/i)?.[1]?.trim() ||
    'Domain Corpus';
  const results =
    toSafeString(meta.results, '') ||
    abstract.match(/Results:\s*([^.]+)/i)?.[1]?.trim() ||
    (abstract ? `${abstract.slice(0, 140)}${abstract.length > 140 ? '...' : ''}` : 'Evaluated in workspace literature');
  const limitation =
    toSafeString(meta.limitation, '') ||
    abstract.match(/Limitation:\s*([^.]+)/i)?.[1]?.trim() ||
    'Requires broader cross-domain evaluation';

  let accuracy = toSafeString(meta.accuracy, '');
  if (!accuracy) {
    const accMatch = `${results} ${abstract}`.match(/(\d{1,3}(?:\.\d+)?%|\b0?\.\d+\s*(?:F1|BLEU|ROUGE|Recall|AUC)\b)/i);
    accuracy = accMatch ? accMatch[1] : results !== 'Evaluated in workspace literature' ? 'Reported' : 'N/A';
  }

  return {
    Title: toSafeString(p.title, 'Untitled Study'),
    Authors: toSafeString(p.authors, 'Unknown Author'),
    Year: p.year || 'N/A',
    Accuracy: accuracy,
    'Method/Models': method,
    Dataset: dataset,
    Strengths: results,
    Weaknesses: limitation,
    Results: results,
    Limitation: limitation,
  };
};

const buildFromAgentRun = (runResult: any) => {
  if (!runResult || typeof runResult !== 'object') return { rows: [], reviews: [] };

  const litReviews = Array.isArray(runResult.literature_reviews) ? runResult.literature_reviews : [];
  const compMatrix = Array.isArray(runResult.comparison_matrix) ? runResult.comparison_matrix : [];
  const methodologies = Array.isArray(runResult.methodologies) ? runResult.methodologies : [];

  const rows: any[] = [];
  const reviews: any[] = [];

  if (litReviews.length > 0) {
    litReviews.forEach((lr: any, idx: number) => {
      const comp = compMatrix[idx] || compMatrix.find((c: any) =>
        String(c.paper || '').toLowerCase().includes(String(lr.method || '').toLowerCase()) ||
        String(c.paper || '').toLowerCase().includes(String(lr.author || '').toLowerCase())
      ) || {};
      const meth = methodologies[idx] || {};

      const title = toSafeString(lr.title || lr.paper || meth.paper || lr.method, `Study ${idx + 1}`);
      const author = toSafeString(lr.author || lr.authors, 'Unknown Author');
      const year = lr.year || 'N/A';
      const method = toSafeString(meth.architecture || lr.method || meth.algorithm, title);
      const dataset = toSafeString(lr.dataset || meth.dataset, 'Benchmark Corpus');
      const results = toSafeString(lr.results || comp.strengths, 'Empirical validation reported');
      const limitation = toSafeString(lr.limitation || comp.weaknesses, 'Domain adaptation constraints');
      let accuracy = toSafeString(comp.accuracy || lr.accuracy, '');
      if (!accuracy) {
        const m = results.match(/(\d{1,3}(?:\.\d+)?%|\b0?\.\d+\s*(?:F1|BLEU|ROUGE|Recall|AUC)\b)/i);
        accuracy = m ? m[1] : 'Reported';
      }

      rows.push({
        Title: title,
        Authors: author,
        Year: year,
        Accuracy: accuracy,
        'Method/Models': method,
        Dataset: dataset,
        Strengths: toSafeString(comp.strengths, results),
        Weaknesses: toSafeString(comp.weaknesses, limitation),
        Results: results,
        Limitation: limitation,
      });

      reviews.push({
        Title: title,
        Authors: author,
        Year: year,
        Accuracy: accuracy,
        'Method/Models': method,
        Dataset: dataset,
        Strengths: toSafeString(comp.strengths, results),
        Weaknesses: toSafeString(comp.weaknesses, limitation),
        Results: results,
        Limitation: limitation,
      });
    });
  } else if (compMatrix.length > 0) {
    compMatrix.forEach((c: any, idx: number) => {
      const row = {
        Title: toSafeString(c.Title || c.paper, `Study ${idx + 1}`),
        Authors: toSafeString(c.Authors || c.author, 'Research Team'),
        Year: c.Year || c.year || new Date().getFullYear(),
        Accuracy: toSafeString(c.Accuracy || c.accuracy, 'Reported'),
        'Method/Models': toSafeString(c['Method/Models'] || c.method || c.parameters, 'Proposed Architecture'),
        Dataset: toSafeString(c.Dataset || c.dataset, 'Benchmark Suite'),
        Strengths: toSafeString(c.Strengths || c.strengths, 'Strong empirical gain'),
        Weaknesses: toSafeString(c.Weaknesses || c.weaknesses, 'Computational trade-offs'),
      };
      rows.push(row);
      reviews.push(row);
    });
  }

  return { rows, reviews };
};

export const getComparisonMatrix = async (req: Request, res: Response) => {
  try {
    const { projectId, refresh } = req.query;
    const userId = (req as any).user?.id || '';
    const userKeys = await getUserApiKeys(userId, req);

    if (!projectId) {
      return res.status(400).json({ error: 'projectId is required' });
    }

    const forceRefresh = refresh === 'true' || refresh === '1';

    if (forceRefresh && !hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'Please configure your personal AI API keys in Settings to re-synthesize the literature matrix.',
      });
    }

    // 1. Fetch processed papers & latest completed AgentRun for the project
    const [papers, latestRuns] = await Promise.all([
      Paper.find({ projectId, status: 'processed' }).sort({ createdAt: -1 }),
      AgentRun.find({ projectId, status: 'completed' }).sort({ createdAt: -1 }).limit(3),
    ]);

    const latestRunWithLit = latestRuns.find(
      (r: any) =>
        (Array.isArray(r?.result?.literature_reviews) && r.result.literature_reviews.length > 0) ||
        (Array.isArray(r?.result?.comparison_matrix) && r.result.comparison_matrix.length > 0)
    );

    const agentExtracted = latestRunWithLit ? buildFromAgentRun(latestRunWithLit.result) : { rows: [], reviews: [] };

    // If no papers AND no agent literature results exist, return clean empty payload
    if (papers.length === 0 && agentExtracted.rows.length === 0) {
      return res.status(200).json({
        columns: MATRIX_COLUMNS,
        rows: [],
        reviews: [],
      });
    }

    // 2. Check if uploaded PDFs (non-synthetic) require AI matrix extraction or user forced refresh
    const uploadedPapers = papers.filter((p: any) => p?.metadata?.source !== 'agent_literature_review');
    const structuredFromPapers = papers.map(extractStructuredRowFromPaper);

    let aiRows: any[] = [];
    if (papers.length > 0 && hasAnyUserKey(userKeys) && forceRefresh) {
      try {
        const response = await axios.post(
          `${AI_SERVICE_URL}/api/comparison/matrix`,
          {
            project_id: projectId,
            paper_ids: papers.map((p) => p._id.toString()),
            user_id: userId,
            user_api_keys: userKeys,
          },
          { timeout: 30000 }
        );
        if (response.data && Array.isArray(response.data.rows)) {
          aiRows = response.data.rows.map((r: any, i: number) => ({
            Title: toSafeString(r.Title || r.title || r.paper, papers[i]?.title || 'Untitled Study'),
            Authors: toSafeString(r.Authors || r.authors || r.author, toSafeString(papers[i]?.authors, 'Unknown Author')),
            Year: r.Year || r.year || papers[i]?.year || 'N/A',
            Accuracy: toSafeString(r.Accuracy || r.accuracy, 'N/A'),
            'Method/Models': toSafeString(r['Method/Models'] || r.method || r.models, papers[i]?.title || 'N/A'),
            Dataset: toSafeString(r.Dataset || r.dataset, 'Domain Corpus'),
            Strengths: toSafeString(r.Strengths || r.strengths, 'Evaluated in study'),
            Weaknesses: toSafeString(r.Weaknesses || r.weaknesses, 'Further validation needed'),
          }));
        }
      } catch (aiErr: any) {
        console.warn('[getComparisonMatrix] AI matrix fallback to structured DB records:', aiErr?.message || aiErr);
      }
    }

    // Prefer fresh AI rows (when non-generic), then rich AgentRun data, then structured Paper fields
    const isGenericRow = (r: any) =>
      r['Method/Models'] === 'Heuristic Extraction' || r.Weaknesses === 'Requires deeper PDF content parsing';

    const usableAiRows = aiRows.filter((r) => !isGenericRow(r));
    const finalRows =
      usableAiRows.length > 0
        ? usableAiRows
        : agentExtracted.rows.length > 0 && (uploadedPapers.length === 0 || !forceRefresh)
          ? agentExtracted.rows
          : structuredFromPapers.length > 0
            ? structuredFromPapers
            : agentExtracted.rows;

    const finalReviews =
      agentExtracted.reviews.length > 0
        ? agentExtracted.reviews
        : finalRows;

    return res.status(200).json({
      columns: MATRIX_COLUMNS,
      rows: finalRows,
      reviews: finalReviews,
    });
  } catch (error: any) {
    console.error('[getComparisonMatrix] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};
