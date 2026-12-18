import { Request, Response } from 'express';
import axios from 'axios';
import mongoose from 'mongoose';
import AgentRun from '../models/AgentRun.js';
import Gap from '../models/Gap.js';
import FactCheck from '../models/FactCheck.js';
import GeneratedPaper from '../models/GeneratedPaper.js';
import Paper from '../models/Paper.js';
import Citation from '../models/Citation.js';
import Project from '../models/Project.js';
import UserApiKey from '../models/UserApiKey.js';
import { getUserApiKeys, isPrimaryOwner, hasAllRequiredUserKeys, ExtractedUserKeys } from '../utils/userKeys.js';
import { rebuildProjectGraph } from '../utils/graphBuilder.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

export const triggerAgentRun = async (req: Request, res: Response) => {
  try {
    const { projectId, query, workflowType = 'paper', format = 'IEEE', ieeeProfile, pages = 5 } = req.body;
    const resolvedProfile =
      ieeeProfile || (String(format).toUpperCase().startsWith('IEEE') ? 'ieee_conference' : undefined);
    const userId = (req as any).user?.id || 'mock_user_id';

    if (!projectId || !query) {
      return res.status(400).json({ error: 'projectId and query are required' });
    }

    const userKeys = await getUserApiKeys(userId, req);

    // Strictly enforce that every user provides all 5 personal LLM API keys (never use personal .env keys)
    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        provider: !userKeys.groq ? 'groq' : !userKeys.gemini ? 'gemini' : !userKeys.openai ? 'openai' : !userKeys.anthropic ? 'anthropic' : 'qwen',
        message: 'All 5 personal LLM API keys (Groq, Google Gemini, OpenAI, Anthropic Claude, and Qwen) are required to run autonomous agents. Please configure your keys before proceeding.',
      });
    }

    // Determine steps based on workflowType
    let steps: any[] = [];
    if (workflowType === 'proposal') {
      steps = [{ name: 'Proposal Generation', status: 'pending' }];
    } else if (workflowType === 'survey') {
      steps = [{ name: 'Survey Generation', status: 'pending' }];
    } else if (workflowType === 'review') {
      steps = [{ name: 'Reviewer Agent', status: 'pending' }];
    } else {
      steps = [
        { name: 'Research Agent', status: 'pending' },
        { name: 'Literature Agent', status: 'pending' },
        { name: 'Gap Agent', status: 'pending' },
        { name: 'Citation Agent', status: 'pending' },
        { name: 'Fact Checker Agent', status: 'pending' },
        { name: 'Writing Agent', status: 'pending' },
      ];
    }

    // 1. Create a record in MongoDB to track run steps
    const run = new AgentRun({
      projectId,
      query,
      format,
      ieeeProfile: resolvedProfile,
      status: 'running',
      steps,
    });
    await run.save();

    // 2. Trigger AI Service async in background, sending our MongoDB runId and user API keys for callbacks
    axios.post(`${AI_SERVICE_URL}/api/agent/run`, {
      run_id: run._id.toString(),
      project_id: projectId,
      query,
      workflow_type: workflowType,
      format,
      ieee_profile: resolvedProfile || 'ieee_conference',
      pages,
      user_id: userId,
      user_api_keys: userKeys,
    }).catch(err => {
      console.error('[triggerAgentRun] AI Service trigger failed asynchronously:', err.message);
      AgentRun.findByIdAndUpdate(run._id, {
        status: 'failed',
        result: { error: err.message },
      }).exec();
    });

    return res.status(202).json({
      message: 'Agent run execution started successfully',
      runId: run._id,
      status: run.status,
    });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getAgentRuns = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.query;
    if (!projectId) {
      return res.status(400).json({ error: 'projectId is required' });
    }
    const runs = await AgentRun.find({ projectId }).sort({ createdAt: -1 });
    return res.status(200).json(runs);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getAgentRunStatus = async (req: Request, res: Response) => {
  try {
    const { runId } = req.params;
    const run = await AgentRun.findById(runId);
    if (!run) {
      return res.status(404).json({ error: 'Agent run not found' });
    }
    return res.status(200).json(run);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const updateAgentRunStep = async (req: Request, res: Response) => {
  // Callback endpoint for FastAPI to report step progression & logs
  try {
    const { runId } = req.params;
    const { stepName, status, logs, output, overallStatus, result } = req.body;

    const run = await AgentRun.findById(runId);
    if (!run) {
      return res.status(404).json({ error: 'Agent run not found' });
    }

    if (overallStatus) {
      run.status = overallStatus;
    }
    if (result) {
      run.result = result;
    }

    // If workflow finishes successfully, parse result and persist output details to collections
    if (overallStatus === 'completed' && result) {
      const projectId = run.projectId;

      // 1. Map results to sections based on workflow structure
      let sections = result.sections || [];
      let outline = result.outline || [];

      if (!sections.length) {
        if (result.problem_statement) {
          // Proposal mapping
          sections = [
            { title: 'Problem Statement', heading: '1. Problem Statement', content: result.problem_statement },
            { title: 'Objectives', heading: '2. Research Objectives', content: result.objectives?.join('\n') || '' },
            { title: 'Research Questions', heading: '3. Research Questions', content: result.research_questions?.join('\n') || '' },
            { title: 'Methodology', heading: '4. Research Methodology', content: result.methodology || '' },
            { title: 'Expected Outcomes', heading: '5. Expected Outcomes', content: result.expected_outcomes?.join('\n') || '' },
            { title: 'Timeline', heading: '6. Project Timeline', content: result.timeline?.join('\n') || '' }
          ];
          outline = ['Problem Statement', 'Objectives', 'Research Questions', 'Methodology', 'Expected Outcomes', 'Timeline'];
        } else if (result.taxonomy) {
          // Survey mapping
          sections = [
            { title: 'Taxonomy Map', heading: 'Taxonomy Map', content: JSON.stringify(result.taxonomy, null, 2) },
            { title: 'Emerging Themes', heading: 'Emerging Themes', content: JSON.stringify(result.themes, null, 2) },
            { title: 'Survey Draft', heading: 'Survey Draft', content: result.content || '' }
          ];
          outline = ['Taxonomy Map', 'Emerging Themes', 'Survey Draft'];
        } else if (result.review) {
          // Review mapping (either nested or direct)
          const rObj = result.review || result;
          sections = [
            { title: 'Review Decision', heading: 'Acceptance Decision', content: rObj.decision || 'No Decision' },
            { title: 'Strengths', heading: 'Strengths', content: rObj.strengths?.join('\n') || '' },
            { title: 'Weaknesses', heading: 'Weaknesses', content: rObj.weaknesses?.join('\n') || '' },
            { title: 'Suggestions', heading: 'Suggestions', content: rObj.suggestions?.join('\n') || '' }
          ];
          outline = ['Review Decision', 'Strengths', 'Weaknesses', 'Suggestions'];
        }
      }

      let extractedPaperTitle = String(result.title || '').trim();
      const sanitizedSections = (sections || [])
        .filter((s: any) => {
          const cleanT = String(s.title || s.heading || '').replace(/^#+\s*/, '').trim().toLowerCase();
          if (cleanT === 'title') {
            const cand = String(s.content || '').replace(/<[^>]+>/g, ' ').trim();
            if (cand && (!extractedPaperTitle || /^optimizing research:/i.test(extractedPaperTitle))) {
              extractedPaperTitle = cand;
            }
            return false;
          }
          return true;
        })
        .map((s: any) => ({
          title: s.title || 'Section',
          heading: s.heading || '## Section',
          content: s.content || 'Content detail under revision.'
        }));

      const resolvedFormat = String(result.format || run.format || 'IEEE');
      const isIEEEPaper = resolvedFormat.toUpperCase().startsWith('IEEE');
      const resolvedIeeeProfile =
        result.ieee_profile || run.ieeeProfile || (isIEEEPaper ? 'ieee_conference' : undefined);

      const paper = new GeneratedPaper({
        projectId,
        title: (extractedPaperTitle || run.query || 'Untitled Research Manuscript').replace(/^(?:Optimizing Research:\s*)+/i, '').trim(),
        outline: outline.length ? outline : sanitizedSections.map((s: any) => s.title),
        sections: sanitizedSections,
        references:
          result.citations?.map((c: any) => (isIEEEPaper ? (c.ieee || c.apa) : (c.apa || c.ieee))).filter(Boolean) || [],
        ieeeProfile: resolvedIeeeProfile,
        validationReport: result.validation_report,
        status: 'completed',
      });
      await paper.save();

      // 2. Save Gaps
      const validCategories = ['methodological', 'empirical', 'theoretical', 'dataset', 'other'] as const;
      const clampScore = (val: any, min: number, max: number, fallback: number): number => {
        const num = Number(val);
        if (!Number.isFinite(num)) return fallback;
        return Math.min(max, Math.max(min, num));
      };
      const normalizeCategory = (raw: any) => {
        const c = String(raw || 'other').toLowerCase().trim();
        if (validCategories.includes(c as any)) return c;
        if (c.startsWith('methodolog')) return 'methodological';
        if (c.startsWith('empiric')) return 'empirical';
        if (c.startsWith('theor')) return 'theoretical';
        if (c === 'dataset' || c === 'data') return 'dataset';
        return 'other';
      };

      if (result.research_gaps && Array.isArray(result.research_gaps)) {
        let actualGaps: any[] = [];
        for (const item of result.research_gaps) {
          if (item && Array.isArray(item.researchGaps)) {
            actualGaps.push(...item.researchGaps);
          } else if (item && Array.isArray(item.gaps)) {
            actualGaps.push(...item.gaps);
          } else if (item) {
            actualGaps.push(item);
          }
        }

        for (const g of actualGaps) {
          const evidenceArr = Array.isArray(g.evidence)
            ? g.evidence.map((e: any) => String(e))
            : g.evidence
              ? [String(g.evidence)]
              : [];
          const gap = new Gap({
            projectId,
            title: g.title || g.gap_title || 'Mined Gap',
            description: g.description || 'No description provided.',
            evidence: evidenceArr,
            category: normalizeCategory(g.category),
            impactScore: Math.round(clampScore(g.impactScore, 1, 10, 5)),
            feasibilityScore: Math.round(clampScore(g.feasibilityScore, 1, 10, 5)),
          });
          await gap.save();
        }
      }

      // 3. Save FactChecks
      const normalizeFactStatus = (raw: any): 'verified' | 'refuted' | 'unverified' => {
        const s = String(raw || 'unverified').toLowerCase().trim();
        if (s === 'verified' || s === 'supported') return 'verified';
        if (s === 'refuted' || s === 'contradicted' || s === 'false') return 'refuted';
        return 'unverified';
      };

      if (result.fact_checks && Array.isArray(result.fact_checks)) {
        for (const fc of result.fact_checks) {
          const sanitizedSources = (Array.isArray(fc.sources) ? fc.sources : []).map((s: any) => {
            const parsedPage = Number(s?.pageNumber ?? s?.page);
            return {
              paperId: s?.paperId && mongoose.Types.ObjectId.isValid(String(s.paperId)) ? String(s.paperId) : undefined,
              paperTitle: s?.paperTitle || s?.paper || 'Reference Source',
              pageNumber: Number.isFinite(parsedPage) ? Math.max(1, Math.round(parsedPage)) : undefined,
              snippet: s?.snippet || s?.text || 'Claim verification source details.',
              confidenceScore: clampScore(s?.confidenceScore, 0, 1, 0.8),
            };
          });

          const check = new FactCheck({
            projectId,
            claim: fc.claim || 'Scholarly claim',
            status: normalizeFactStatus(fc.status),
            confidenceScore: clampScore(fc.confidenceScore, 0, 1, 0),
            analysis: fc.analysis || '',
            sources: sanitizedSources,
          });
          await check.save();
        }
      }

      // 4. Save Literature Reviews to Paper collection (populates 3D graph and litreview matrix)
      const currentYear = new Date().getFullYear();
      const parseSafeYear = (raw: any): number => {
        const y = parseInt(String(raw ?? ''), 10);
        return Number.isFinite(y) && y >= 1900 && y <= currentYear + 5 ? y : currentYear;
      };

      if (result.literature_reviews && Array.isArray(result.literature_reviews)) {
        for (const lr of result.literature_reviews) {
          const methodName = String(lr.method || 'Comparative Method').trim();
          const authorName = String(lr.author || 'Unknown Author').trim();
          const cleanTitle = String(lr.title || lr.paper || (methodName.length > 80 ? `${methodName.slice(0, 77)}...` : methodName)).trim();
          const fullTitle = cleanTitle.toLowerCase().includes(authorName.toLowerCase())
            ? cleanTitle
            : `${cleanTitle} (${authorName})`;
          const exists = await Paper.findOne({ projectId, title: fullTitle });
          if (!exists) {
            const parsedPaper = new Paper({
              projectId,
              title: fullTitle,
              authors: authorName ? [authorName] : ['Unknown Author'],
              year: parseSafeYear(lr.year),
              abstract: `Method: ${methodName}. Dataset: ${lr.dataset || 'N/A'}. Results: ${lr.results || 'N/A'}. Limitation: ${lr.limitation || 'N/A'}.`,
              metadata: {
                source: 'agent_literature_review',
                method: methodName,
                dataset: lr.dataset || 'N/A',
                results: lr.results || 'N/A',
                limitation: lr.limitation || 'N/A',
                accuracy: lr.accuracy || '',
              },
              status: 'processed'
            });
            await parsedPaper.save();
          }
        }
      }

      // 5. Save Citations to Citation collection (populates Citations tab)
      if (result.citations && Array.isArray(result.citations)) {
        for (const c of result.citations) {
          const citTitle = String(c.title || 'Untitled Reference').trim();
          const citDoi = String(c.doi || '').trim();
          const dupQuery = citDoi
            ? { projectId, $or: [{ doi: citDoi }, { title: citTitle }] }
            : { projectId, title: citTitle };
          const exists = await Citation.findOne(dupQuery);
          if (!exists) {
            // Ensure unique citation key within the project
            let baseKey = String(c.key || `Ref${Math.floor(Math.random() * 1000)}`).trim();
            let uniqueKey = baseKey;
            let suffixIdx = 0;
            while (await Citation.findOne({ projectId, key: uniqueKey })) {
              uniqueKey = `${baseKey}${String.fromCharCode(97 + (suffixIdx % 26))}`;
              suffixIdx++;
            }

            const authorsArr = Array.isArray(c.authors)
              ? c.authors.filter(Boolean)
              : (c.author ? [String(c.author)] : []);
            const authorLabel = authorsArr.length > 0 ? authorsArr.join(', ') : 'Unknown Author';
            const yearVal = parseSafeYear(c.year);

            const styles = c.styles || {
              apa: c.apa || `${authorLabel} (${yearVal}). ${citTitle}.`,
              mla: c.mla || `${authorLabel}. "${citTitle}." ${yearVal}.`,
              ieee: c.ieee || `[1] ${authorLabel}, "${citTitle}," ${yearVal}.`,
              chicago: c.chicago || `${authorLabel}. ${yearVal}. "${citTitle}."`,
              harvard: c.harvard || `${authorLabel} ${yearVal}, '${citTitle}'.`
            };
            const citation = new Citation({
              projectId,
              key: uniqueKey,
              doi: citDoi,
              url: c.url || (citDoi ? (citDoi.startsWith('http') ? citDoi : `https://doi.org/${citDoi}`) : ''),
              title: citTitle,
              authors: authorsArr,
              journal: c.journal || '',
              year: yearVal,
              publishDate: c.publish_date || c.publishDate || (c.year ? String(c.year) : ''),
              volume: c.volume || '',
              issue: c.issue || '',
              pages: c.pages || '',
              publisher: c.publisher || '',
              styles
            });
            await citation.save();
          }
        }
      }

      // 6. Automatically rebuild the 3D Knowledge Graph from new papers, citations, and gaps
      try {
        let ownerKeys: ExtractedUserKeys | null = null;
        const proj = await Project.findById(projectId);
        if (proj?.userId) {
          const dbKeys = await UserApiKey.findOne({ userId: proj.userId });
          if (dbKeys) {
            ownerKeys = {
              groq: dbKeys.groqApiKey?.trim(),
              gemini: dbKeys.geminiApiKey?.trim(),
              openai: dbKeys.openaiApiKey?.trim(),
              anthropic: dbKeys.anthropicApiKey?.trim(),
              qwen: dbKeys.qwenApiKey?.trim(),
            };
          }
        }
        await rebuildProjectGraph(String(projectId), ownerKeys);
      } catch (graphErr: any) {
        console.warn('[updateAgentRunStep] Post-run graph rebuild warning:', graphErr?.message || graphErr);
      }
    }

    if (stepName) {
      const stepIndex = run.steps.findIndex(s => s.name === stepName);
      if (stepIndex !== -1) {
        if (status) run.steps[stepIndex].status = status;
        if (logs) run.steps[stepIndex].logs = (run.steps[stepIndex].logs || '') + '\n' + logs;
        if (output) run.steps[stepIndex].output = output;

        if (status === 'running' && !run.steps[stepIndex].startedAt) {
          run.steps[stepIndex].startedAt = new Date();
        } else if ((status === 'completed' || status === 'failed') && !run.steps[stepIndex].completedAt) {
          run.steps[stepIndex].completedAt = new Date();
        }
      }
    }

    await run.save();
    return res.status(200).json({ success: true });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const deleteAgentRun = async (req: Request, res: Response) => {
  try {
    const { runId } = req.params;
    const run = await AgentRun.findByIdAndDelete(runId);
    if (!run) {
      return res.status(404).json({ error: 'Agent run not found' });
    }
    return res.status(200).json({ success: true, message: 'Agent run deleted successfully' });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

