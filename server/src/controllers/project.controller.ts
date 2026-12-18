import { Request, Response } from 'express';
import path from 'path';
import fs from 'fs';
import { chromium } from 'playwright-core';
import Project from '../models/Project.js';
import Paper from '../models/Paper.js';
import Gap from '../models/Gap.js';
import FactCheck from '../models/FactCheck.js';
import GeneratedPaper from '../models/GeneratedPaper.js';
import KnowledgeGraph from '../models/Graph.js';
import Citation from '../models/Citation.js';
import AgentRun from '../models/AgentRun.js';
import Note from '../models/Note.js';
import LearningNode from '../models/LearningNode.js';
import PlagiarismReport from '../models/PlagiarismReport.js';
import { Queue } from 'bullmq';
import { bullConfig } from '../config/redis.js';
import axios from 'axios';
import { FormaTeXService } from '../services/formatex.service.js';
import { PaperValidationService } from '../services/paperValidation.service.js';
import { renderIEEEPublicationHTML } from '../utils/ieeeHtmlRenderer.js';
import { getUserApiKeys, isPrimaryOwner, hasAllRequiredUserKeys } from '../utils/userKeys.js';
import { rebuildProjectGraph } from '../utils/graphBuilder.js';

const AI_SERVICE_URL = process.env.AI_SERVICE_URL || 'http://localhost:8000';

let graphQueue: Queue | null = null;
if (process.env.DISABLE_QUEUE !== 'true') {
  try {
    graphQueue = new Queue('knowledge-graph-generation', bullConfig);
    graphQueue.on('error', (err) => {
      console.warn('[project.controller] Queue error:', err.message);
    });
  } catch (err: any) {
    console.warn('[project.controller] BullMQ Queue init failed:', err.message);
  }
}

export const createProject = async (req: Request, res: Response) => {
  try {
    const { name, description } = req.body;
    // In production, req.user will be populated by auth middleware
    const userId = (req as any).user?.id || 'mock_user_id';
    const userKeys = await getUserApiKeys(userId, req);

    // Enforce that ALL users strictly configure their own LLM API keys (never fall back to personal .env keys)
    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'You must configure all 5 LLM API keys (Groq, Google Gemini, OpenAI, Anthropic Claude, and Qwen) before creating a research project.',
      });
    }

    let finalDescription = description;
    if (!finalDescription || !finalDescription.trim()) {
      try {
        const aiRes = await axios.post(`${AI_SERVICE_URL}/api/project/generate-description`, {
          name,
          user_id: userId,
          user_api_keys: userKeys,
        });
        if (aiRes.data && aiRes.data.success) {
          finalDescription = aiRes.data.description;
        }
      } catch (err) {
        console.warn('Failed to automatically generate description via AI:', err);
        finalDescription = `Research workspace focusing on ${name}.`;
      }
    }

    const project = new Project({
      name,
      description: finalDescription,
      userId,
    });

    await project.save();
    return res.status(201).json(project);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getProjects = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || 'mock_user_id';
    const userEmail = ((req as any).user?.email || '').toLowerCase();

    // Check if user is the primary admin / developer or running in local dev mock
    const isOwner =
      userEmail.includes('archit') ||
      userId === '666a7b29d5b51a0211a7c501' ||
      userId === 'mock_user_id';

    // Owner sees their projects + legacy unassigned mock projects
    // New users / friends only see projects they created with their unique Clerk userId
    const query = isOwner
      ? { $or: [{ userId }, { userId: '666a7b29d5b51a0211a7c501' }, { userId: 'mock_user_id' }] }
      : { userId };

    const projects = await Project.find(query).sort({ createdAt: -1 });
    return res.status(200).json(projects);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getProjectById = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }
    return res.status(200).json(project);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const deleteProject = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const userId = (req as any).user?.id;
    const userEmail = ((req as any).user?.email || '').toLowerCase();
    const isOwner =
      userEmail.includes('archit') ||
      userId === '666a7b29d5b51a0211a7c501' ||
      userId === 'mock_user_id';

    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    // Safety check: Prevent users from deleting someone else's project
    if (userId && !isOwner && project.userId && project.userId.toString() !== userId.toString()) {
      return res.status(403).json({ error: 'Unauthorized to delete this project.' });
    }

    await Project.findByIdAndDelete(projectId);
    // Delete all papers, citations, gaps, agent runs, manuscripts, and other entities associated with the project
    await Promise.all([
      Paper.deleteMany({ projectId }),
      Citation.deleteMany({ projectId }),
      Gap.deleteMany({ projectId }),
      AgentRun.deleteMany({ projectId }),
      GeneratedPaper.deleteMany({ projectId }),
      FactCheck.deleteMany({ projectId }),
      KnowledgeGraph.deleteMany({ projectId }),
      Note.deleteMany({ projectId }),
      LearningNode.deleteMany({ projectId }),
      PlagiarismReport.deleteMany({ projectId }),
    ]);
    return res.status(200).json({ message: 'Project deleted successfully' });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const triggerGraphUpdate = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const userId = (req as any).user?.id || '';
    const userKeys = await getUserApiKeys(userId, req);

    // Build synchronously with AI + local fallback so Re-index Graph works reliably even without Redis
    const graphData = await rebuildProjectGraph(projectId, userKeys);

    // Also enqueue background refresh if BullMQ queue is healthy (non-blocking)
    if (graphQueue) {
      Promise.race([
        graphQueue.add('knowledge-graph-generation', { projectId, userApiKeys: userKeys }),
        new Promise((_, reject) => setTimeout(() => reject(new Error('Queue timeout')), 1200)),
      ]).catch(() => {});
    }

    return res.status(200).json({
      success: true,
      message: 'Knowledge graph generated successfully',
      nodes: graphData.nodes,
      links: graphData.links,
    });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const getProjectGaps = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const gaps = await Gap.find({ projectId }).sort({ createdAt: -1 });
    return res.status(200).json(gaps);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const generateAIGaps = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const userId = (req as any).user?.id || 'mock_user_id';
    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    const userKeys = await getUserApiKeys(userId, req);

    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'You must configure all 5 LLM API keys (Groq, Google Gemini, OpenAI, Anthropic Claude, and Qwen) before generating AI gaps.',
      });
    }

    const aiRes = await axios.post(`${AI_SERVICE_URL}/api/project/generate-gaps`, {
      name: project.name,
      description: project.description || '',
      user_id: userId,
      user_api_keys: userKeys,
    });

    let gapsArray = aiRes.data?.gaps;
    if (gapsArray && !Array.isArray(gapsArray)) {
      if (Array.isArray(gapsArray.gaps)) {
        gapsArray = gapsArray.gaps;
      } else if (Array.isArray(gapsArray.research_gaps)) {
        gapsArray = gapsArray.research_gaps;
      }
    }

    if (aiRes.data && aiRes.data.success && Array.isArray(gapsArray)) {
      const savedGaps = [];
      for (const g of gapsArray) {
        const gap = new Gap({
          projectId,
          title: g.title || g.gap_title || 'Mined Gap',
          description: g.description || 'No description provided.',
          evidence: g.evidence || [],
          category: (() => {
            const cat = String(g.category || 'other').toLowerCase().trim();
            if (cat.startsWith('methodolog')) return 'methodological';
            if (cat.startsWith('theor')) return 'theoretical';
            if (cat.startsWith('empiric')) return 'empirical';
            if (cat === 'dataset' || cat === 'data') return 'dataset';
            return 'other';
          })(),
          impactScore: typeof g.impactScore === 'number' ? g.impactScore : 5,
          feasibilityScore: typeof g.feasibilityScore === 'number' ? g.feasibilityScore : 5,
          confidence: typeof g.confidence === 'number' ? g.confidence : 0.8,
        });
        await gap.save();
        savedGaps.push(gap);
      }
      return res.status(201).json(savedGaps);
    } else {
      return res.status(500).json({ error: aiRes.data?.error || 'AI generation failed' });
    }
  } catch (error: any) {
    console.error('[generateAIGaps] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const createProjectGap = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const { title, description, category, impactScore, feasibilityScore, evidence } = req.body;

    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    const gap = new Gap({
      projectId,
      title: title || 'Mined Gap',
      description: description || 'No description provided.',
      category: category || 'other',
      impactScore: typeof impactScore === 'number' ? impactScore : 5,
      feasibilityScore: typeof feasibilityScore === 'number' ? feasibilityScore : 5,
      evidence: evidence || [],
    });

    await gap.save();
    return res.status(201).json(gap);
  } catch (error: any) {
    console.error('[createProjectGap] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const generateSingleAIGap = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    const userId = (req as any).user?.id || '';
    const userKeys = await getUserApiKeys(userId, req);
    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'You must configure all 5 LLM API keys (Groq, Google Gemini, OpenAI, Anthropic Claude, and Qwen) before generating AI gaps.',
      });
    }

    const aiRes = await axios.post(`${AI_SERVICE_URL}/api/project/generate-single-gap`, {
      name: project.name,
      description: project.description || '',
      user_id: userId,
      user_api_keys: userKeys,
    });

    if (aiRes.data && aiRes.data.success && aiRes.data.gap) {
      return res.status(200).json(aiRes.data.gap);
    } else {
      return res.status(500).json({ error: aiRes.data?.error || 'AI generation failed' });
    }
  } catch (error: any) {
    console.error('[generateSingleAIGap] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const getProjectFactChecks = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const checks = await FactCheck.find({ projectId }).sort({ createdAt: -1 });
    return res.status(200).json(checks);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};



export const getProjectGeneratedPapers = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const papers = await GeneratedPaper.find({ projectId }).sort({ createdAt: -1 });
    return res.status(200).json(papers);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const updateProjectGeneratedPaper = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const { paperId, title, sections, references, outline } = req.body;

    let paper;
    if (paperId) {
      paper = await GeneratedPaper.findById(paperId);
    } else {
      paper = await GeneratedPaper.findOne({ projectId }).sort({ createdAt: -1 });
    }

    if (paper) {
      if (title !== undefined) paper.title = title;
      if (sections !== undefined) paper.sections = sections;
      if (references !== undefined) paper.references = references;
      if (outline !== undefined) paper.outline = outline;
      paper.status = 'draft';
      await paper.save();
    } else {
      paper = new GeneratedPaper({
        projectId,
        title: title || 'Untitled Research Manuscript',
        sections: sections || [],
        references: references || [],
        outline: outline || (sections ? sections.map((s: any) => s.title) : []),
        status: 'draft',
      });
      await paper.save();
    }
    return res.status(200).json(paper);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const deleteProjectGeneratedPaper = async (req: Request, res: Response) => {
  try {
    const { paperId } = req.params;
    await GeneratedPaper.findByIdAndDelete(paperId);
    return res.status(200).json({ message: 'Paper deleted successfully' });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};


export const getProjectGraph = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const graph = await KnowledgeGraph.findOne({ projectId });
    if (graph && Array.isArray(graph.nodes) && graph.nodes.length > 0) {
      return res.status(200).json(graph);
    }

    // Auto-build graph if papers, citations, or generated papers already exist for this project
    const [paperCount, citationCount, genPaperCount] = await Promise.all([
      Paper.countDocuments({ projectId }),
      Citation.countDocuments({ projectId }),
      GeneratedPaper.countDocuments({ projectId }),
    ]);

    if (paperCount + citationCount + genPaperCount > 0) {
      const userId = (req as any).user?.id || '';
      const userKeys = await getUserApiKeys(userId, req);
      const rebuilt = await rebuildProjectGraph(projectId, userKeys);
      return res.status(200).json({ projectId, nodes: rebuilt.nodes, links: rebuilt.links });
    }

    return res.status(200).json({ nodes: [], links: [] });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const updateProjectGap = async (req: Request, res: Response) => {
  try {
    const { gapId } = req.params;
    const { title, description, category, impactScore, feasibilityScore, evidence } = req.body;

    const gap = await Gap.findById(gapId);
    if (!gap) {
      return res.status(404).json({ error: 'Gap not found' });
    }

    if (title !== undefined) gap.title = title;
    if (description !== undefined) gap.description = description;
    if (category !== undefined) gap.category = category;
    if (impactScore !== undefined) gap.impactScore = impactScore;
    if (feasibilityScore !== undefined) gap.feasibilityScore = feasibilityScore;
    if (evidence !== undefined) gap.evidence = evidence;

    await gap.save();
    return res.status(200).json(gap);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const deleteProjectGap = async (req: Request, res: Response) => {
  try {
    const { gapId } = req.params;
    const gap = await Gap.findByIdAndDelete(gapId);
    if (!gap) {
      return res.status(404).json({ error: 'Gap not found' });
    }
    return res.status(200).json({ message: 'Gap deleted successfully' });
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const updateProject = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const { name, description } = req.body;
    const userId = (req as any).user?.id;
    const userEmail = ((req as any).user?.email || '').toLowerCase();
    const isOwner =
      userEmail.includes('archit') ||
      userId === '666a7b29d5b51a0211a7c501' ||
      userId === 'mock_user_id';

    const project = await Project.findById(projectId);
    if (!project) {
      return res.status(404).json({ error: 'Project not found' });
    }

    if (userId && !isOwner && project.userId && project.userId.toString() !== userId.toString()) {
      return res.status(403).json({ error: 'Unauthorized to update this project.' });
    }

    if (name !== undefined) project.name = name;
    if (description !== undefined) project.description = description;

    await project.save();
    return res.status(200).json(project);
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

export const generateAIDescription = async (req: Request, res: Response) => {
  try {
    const { name } = req.body;
    const userId = (req as any).user?.id || 'mock_user_id';
    if (!name || !name.trim()) {
      return res.status(400).json({ error: 'Project name is required' });
    }
    const userKeys = await getUserApiKeys(userId, req);

    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'You must configure all 5 LLM API keys (Groq, Google Gemini, OpenAI, Anthropic Claude, and Qwen) before using AI description generation.',
      });
    }

    const aiRes = await axios.post(`${AI_SERVICE_URL}/api/project/generate-description`, {
      name,
      user_id: userId,
      user_api_keys: userKeys,
    });
    if (aiRes.data && aiRes.data.success) {
      return res.status(200).json({ description: aiRes.data.description });
    } else {
      return res.status(500).json({ error: aiRes.data.error || 'AI generation failed' });
    }
  } catch (error: any) {
    return res.status(500).json({ error: error.message });
  }
};

function parseHtmlToManuscript(html: string): {
  title: string;
  abstract: string;
  keywords: string;
  sections: { title: string; content: string }[];
  references: string[];
} {
  let title = "Untitled Manuscript";
  const titleMatch = html.match(/<h1[^>]*class="doc-title"[^>]*>([\s\S]*?)<\/h1>/i) || html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/i);
  if (titleMatch) {
    title = titleMatch[1].replace(/<[^>]*>/g, '').replace(/^(?:Optimizing Research:\s*)+/i, '').trim();
  }

  const rawSections: { title: string; content: string }[] = [];
  const rawReferences: string[] = [];

  const extractRefLines = (secHtml: string) => {
    const liMatches = Array.from(secHtml.matchAll(/<li[^>]*>([\s\S]*?)<\/li>/gi)).map((m) => m[1]);
    const divMatches = Array.from(
      secHtml.matchAll(/<div[^>]*class=["'][^"']*bibliography-entry[^"']*["'][^>]*>([\s\S]*?)<\/div>/gi)
    ).map((m) => m[1]);
    const pMatches = Array.from(secHtml.matchAll(/<p[^>]*>([\s\S]*?)<\/p>/gi)).map((m) => m[1]);
    const picked = liMatches.length ? liMatches : divMatches.length ? divMatches : pMatches;
    if (picked.length > 0) {
      picked.forEach((raw) => {
        const clean = raw.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
        if (clean) rawReferences.push(clean);
      });
    } else {
      secHtml
        .replace(/<[^>]*>/g, '\n')
        .split(/\n+/)
        .map((l) => l.trim())
        .filter(Boolean)
        .forEach((l) => rawReferences.push(l));
    }
  };

  // Abstract and Keywords extraction from standard containers
  const abstractMatch = html.match(/<div[^>]*class="abstract-section"[^>]*>([\s\S]*?)<\/div>/i) ||
                        html.match(/<strong>ABSTRACT<\/strong>([\s\S]*?)(?:<strong>|$)/i) ||
                        html.match(/<em>Abstract<\/em>[—\-]([\s\S]*?)(?:<\/p>|<em>(?:Keywords|Index Terms)|$)/i);
  if (abstractMatch) {
    const absText = abstractMatch[1].replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
    if (absText) {
      rawSections.push({ title: "Abstract", content: absText });
    }
  }

  const keywordsMatch = html.match(/<em>(?:Keywords|Index Terms)<\/em>[—\-]([\s\S]*?)<\/p>/i) ||
                        html.match(/<strong>(?:KEYWORDS|Keywords)<\/strong>[\s\S]*?<br\s*\/?>([\s\S]*?)<\/p>/i);
  if (keywordsMatch) {
    const kwText = keywordsMatch[1].replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
    if (kwText) {
      rawSections.push({ title: "Keywords", content: kwText });
    }
  }

  // Match all <section> wrapper elements if they exist
  const sectionRegex = /<section[^>]*>\s*<h2[^>]*>([\s\S]*?)<\/h2>\s*<div[^>]*>([\s\S]*?)<\/div>\s*<\/section>/gi;
  let match;
  let hasWrappedSections = false;

  while ((match = sectionRegex.exec(html)) !== null) {
    hasWrappedSections = true;
    const secTitle = match[1].replace(/<[^>]*>/g, '').trim();
    const secContent = match[2].trim();
    const low = secTitle.toLowerCase();

    if (low === 'references' || low.includes('bibliography')) {
      extractRefLines(secContent);
    } else if (low === 'title') {
      const cand = secContent.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
      if (cand && title === 'Untitled Manuscript') title = cand;
    } else {
      rawSections.push({ title: secTitle, content: secContent });
    }
  }

  // If no wrapped sections were found, parse flat h2 tags
  if (!hasWrappedSections) {
    const parts = html.split(/<h2[^>]*>([\s\S]*?)<\/h2>/gi);
    for (let i = 1; i < parts.length; i += 2) {
      const secTitle = parts[i].replace(/<[^>]*>/g, '').trim();
      const secContent = (parts[i + 1] || '').trim();
      const low = secTitle.toLowerCase();

      if (low === 'references' || low.includes('bibliography')) {
        extractRefLines(secContent);
      } else if (low === 'title') {
        const cand = secContent.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
        if (cand && title === 'Untitled Manuscript') title = cand;
      } else {
        rawSections.push({ title: secTitle, content: secContent });
      }
    }
  }

  // Normalize, deduplicate paragraphs in-place, and preserve abstract & keywords
  const normalized = PaperValidationService.normalizeManuscript(title, rawSections, rawReferences);
  return {
    title: normalized.title,
    abstract: normalized.abstract,
    keywords: normalized.keywords,
    sections: normalized.sections.map(s => ({ title: s.title, content: s.content })),
    references: normalized.references
  };
}

function resolveIEEEPublicationType(format?: string, publicationType?: string): string | undefined {
  if (publicationType && publicationType.trim()) {
    return publicationType.trim().toLowerCase();
  }
  const f = (format || '').trim().toLowerCase();
  if (f.includes('conference')) return 'ieee_conference';
  if (f.includes('transactions') || f.includes('compsoc')) return 'ieee_transactions';
  if (f.includes('access')) return 'ieee_access';
  if (f.includes('journal')) return 'ieee_journal';
  return undefined;
}

function resolvePdfBufferFromCompileRes(compileRes: { filePath?: string; pdfBase64?: string }): Buffer | null {
  if (compileRes.pdfBase64) {
    try {
      return Buffer.from(compileRes.pdfBase64, 'base64');
    } catch {}
  }
  if (compileRes.filePath) {
    const candidates = [
      compileRes.filePath,
      path.resolve(process.cwd(), compileRes.filePath),
      path.resolve(process.cwd(), '../ai-service', compileRes.filePath),
    ];
    for (const candidate of candidates) {
      if (fs.existsSync(candidate) && fs.statSync(candidate).isFile()) {
        const buf = fs.readFileSync(candidate);
        try { fs.unlinkSync(candidate); } catch {}
        return buf;
      }
    }
  }
  return null;
}

export const validateProjectPaperIEEE = async (req: Request, res: Response) => {
  try {
    const { projectId } = req.params;
    const { htmlContent, structuredManuscript, publicationType, strict, compilePdf } = req.body || {};

    let manuscript = structuredManuscript;
    if (!manuscript && htmlContent) {
      manuscript = parseHtmlToManuscript(htmlContent);
    }
    if (!manuscript && projectId) {
      const latestPaper = await GeneratedPaper.findOne({ projectId }).sort({ updatedAt: -1 });
      if (latestPaper) {
        manuscript = {
          title: latestPaper.title,
          sections: latestPaper.sections,
          references: latestPaper.references,
          authors: (latestPaper as any).authors,
        };
      }
    }
    if (!manuscript) {
      return res.status(400).json({ error: 'Provide structuredManuscript, htmlContent, or generate a paper first.' });
    }

    const resolvedPubType = resolveIEEEPublicationType(req.body?.format, publicationType);
    const buildRes = await FormaTeXService.buildValidatedIEEE(
      manuscript,
      resolvedPubType,
      Boolean(strict),
      compilePdf !== false
    );

    if (buildRes.clarificationRequired) {
      return res.status(400).json(buildRes);
    }
    return res.status(200).json({
      success: buildRes.success,
      profile: buildRes.profile,
      latex: buildRes.latex,
      bibtex: buildRes.bibtex,
      validationReport: buildRes.validationReport,
      error: buildRes.error,
    });
  } catch (error: any) {
    console.error('[validateProjectPaperIEEE] Error:', error.message);
    return res.status(500).json({ error: error.message });
  }
};

export const exportProjectPaperPDF = async (req: Request, res: Response) => {
  let tempFilePath = '';
  try {
    const { htmlContent, format, publicationType, structuredManuscript, strict, allowHtmlFallback } = req.body;
    if (!htmlContent && !structuredManuscript) {
      return res.status(400).json({ error: 'htmlContent or structuredManuscript is required' });
    }

    const styleUpper = (format || 'IEEE').toUpperCase();
    const isIEEE = styleUpper.startsWith('IEEE') || Boolean(publicationType && publicationType.toLowerCase().startsWith('ieee'));
    const resolvedPubType = isIEEE ? resolveIEEEPublicationType(format, publicationType) : undefined;
    const manuscript = structuredManuscript || parseHtmlToManuscript(htmlContent);

    if (isIEEE) {
      try {
        console.log(`[exportProjectPaperPDF] Running validated IEEE publication engine (profile=${resolvedPubType || 'default'})...`);
        const buildRes = await FormaTeXService.buildValidatedIEEE(manuscript, resolvedPubType, Boolean(strict), true);

        if (buildRes.clarificationRequired) {
          return res.status(400).json({
            error: buildRes.error,
            clarificationRequired: true,
            options: buildRes.options,
          });
        }

        const pdfBuffer = resolvePdfBufferFromCompileRes(buildRes);
        const valReport = buildRes.validationReport || {};
        const overallStatus = valReport.overall_status || (buildRes.success ? 'PASS' : 'FAIL');

        const strictMode = Boolean(strict);
        const canDeliverCompiledPdf = Boolean(pdfBuffer && pdfBuffer.length > 0) && (!strictMode || buildRes.success);

        if (canDeliverCompiledPdf && pdfBuffer) {
          res.setHeader('Content-Type', 'application/pdf');
          res.setHeader('Content-Disposition', `attachment; filename=research_paper_${buildRes.profile || 'ieee'}.pdf`);
          res.setHeader('Content-Length', String(pdfBuffer.length));
          res.setHeader('Cache-Control', 'no-store');
          res.setHeader('Access-Control-Expose-Headers', 'X-IEEE-Validation-Status, X-IEEE-Profile, X-IEEE-Compiler');
          res.setHeader('X-IEEE-Validation-Status', String(overallStatus));
          res.setHeader('X-IEEE-Profile', String(buildRes.profile || resolvedPubType || 'ieee_conference'));
          res.setHeader('X-IEEE-Compiler', String(valReport.compiler_engine || 'tectonic'));
          console.log(`[exportProjectPaperPDF] IEEE PDF ready (${overallStatus}, ${pdfBuffer.length} bytes, compiler=${valReport.compiler_engine}).`);
          return res.send(pdfBuffer);
        }

        // Fail with 422 in explicit strict mode or when HTML fallback is explicitly disabled and no valid PDF was produced
        if ((strictMode || allowHtmlFallback === false) && valReport.compiler_engine && valReport.compiler_engine !== 'none') {
          return res.status(422).json({
            error: buildRes.error || 'IEEE validation failed during automated PDF inspection.',
            validationReport: valReport,
            latex: buildRes.latex,
          });
        }
      } catch (ieeeErr: any) {
        console.warn('[exportProjectPaperPDF] IEEE engine unreachable:', ieeeErr.message);
        if (allowHtmlFallback === false) {
          return res.status(502).json({ error: ieeeErr.message });
        }
      }
    } else {
      // Non-IEEE formats: ACM, Springer, Elsevier, Harvard, APA
      try {
        console.log(`[exportProjectPaperPDF] Attempting FormaTeX compilation for format: ${format}`);
        let latex = '';
        switch (styleUpper) {
          case 'SPRINGER':
            latex = (await FormaTeXService.formatSpringer(manuscript)).latex;
            break;
          case 'ACM':
            latex = (await FormaTeXService.formatACM(manuscript)).latex;
            break;
          case 'ELSEVIER':
            latex = (await FormaTeXService.formatElsevier(manuscript)).latex;
            break;
          case 'HARVARD':
            latex = (await FormaTeXService.formatHarvard(manuscript)).latex;
            break;
          case 'APA':
          default:
            latex = (await FormaTeXService.formatAPA(manuscript)).latex;
            break;
        }
        if (latex) {
          const compileRes = await FormaTeXService.compileLatex(latex, 'pdflatex', format);
          const pdfBuffer = resolvePdfBufferFromCompileRes(compileRes);
          if (pdfBuffer) {
            console.log('[exportProjectPaperPDF] Non-IEEE FormaTeX compilation successful!');
            res.setHeader('Content-Type', 'application/pdf');
            res.setHeader('Content-Disposition', 'attachment; filename=research_paper.pdf');
            return res.send(pdfBuffer);
          }
        }
      } catch (err: any) {
        console.warn('[exportProjectPaperPDF] Non-IEEE FormaTeX failed, falling back to Chromium:', err.message);
      }
    }

    if (!htmlContent && !structuredManuscript) {
      return res.status(400).json({ error: 'htmlContent or structuredManuscript is required' });
    }

    // --- FALLBACK: Local Chromium Print-to-PDF (always IEEE US-Letter 2-column styled when isIEEE!) ---
    console.log('[exportProjectPaperPDF] Initiating local Chromium print-to-pdf fallback...');

    // Get the absolute base path for file:// origin in Chromium
    const uploadsPath = path.resolve('uploads');
    const projectRootPath = path.dirname(uploadsPath).replace(/\\/g, '/');
    const fileBaseUrl = `file://${projectRootPath}/`;

    // Inject local KaTeX CSS offline fallback
    let katexStyleBlock = '';
    const candidateKatexPaths = [
      path.resolve(process.cwd(), 'node_modules/katex/dist/katex.min.css'),
      path.resolve(projectRootPath, 'node_modules/katex/dist/katex.min.css'),
      path.resolve(projectRootPath, '../client/node_modules/katex/dist/katex.min.css'),
      path.resolve(process.cwd(), '../client/node_modules/katex/dist/katex.min.css'),
    ];
    for (const kp of candidateKatexPaths) {
      if (fs.existsSync(kp)) {
        const katexDirUrl = `file://${path.dirname(kp).replace(/\\/g, '/')}/`;
        const rawCss = fs.readFileSync(kp, 'utf-8').replace(/url\(fonts\//g, `url("${katexDirUrl}fonts/`);
        katexStyleBlock = `<style data-katex-local="true">${rawCss}</style>`;
        break;
      }
    }

    let processedHtml = '';
    if (isIEEE) {
      processedHtml = renderIEEEPublicationHTML(manuscript, {
        publicationType: resolvedPubType || 'ieee_conference',
        katexStyleBlock,
        baseHref: fileBaseUrl,
      });
    } else {
      processedHtml = String(htmlContent || '')
        .replace(/<link[^>]*katex[^>]*>/gi, '')
        .replace('<head>', `<head>\n<base href="${fileBaseUrl}">\n${katexStyleBlock}`);
    }

    // Convert absolute and relative uploads URL to relative uploads/ paths
    processedHtml = processedHtml
      .replace(/https?:\/\/[^\/]+(:\d+)?\/uploads\//g, 'uploads/')
      .replace(/src=["']\/uploads\//g, 'src="uploads/');

    // Sanitize processedHtml to strip repetitive filler sentences
    processedHtml = processedHtml.replace(
      /(?:<p[^>]*>)?\s*In addition, mathematical modeling of the[\s\S]*?ensuring publication-grade output\.?\s*(?:<\/p>)?/gi,
      ''
    );

    if (!/<head>/i.test(processedHtml)) {
      processedHtml = `<!doctype html><html><head><meta charset="utf-8"><base href="${fileBaseUrl}">${katexStyleBlock}</head><body>${processedHtml}</body></html>`;
    }

    // Write HTML to a temporary file in the project root to bypass Chromium CORS file blocks
    const tempFileName = `temp_export_${Date.now()}_${Math.round(Math.random() * 1e9)}.html`;
    tempFilePath = path.join(projectRootPath, tempFileName);
    fs.writeFileSync(tempFilePath, processedHtml, 'utf-8');

    // Launch Chromium headlessly using the system browser package in Alpine or local Windows Chrome/Edge
    let executablePath = process.env.CHROMIUM_PATH || '/usr/bin/chromium-browser';
    if (process.platform === 'win32') {
      if (fs.existsSync('C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe')) {
        executablePath = 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
      } else if (fs.existsSync('C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe')) {
        executablePath = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
      }
    }

    const browser = await chromium.launch({
      executablePath,
      args: [
        '--headless',
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--disable-dev-shm-usage',
        '--font-render-hinting=none'
      ]
    });

    const context = await browser.newContext({
      viewport: { width: 1200, height: 1600 }
    });
    const page = await context.newPage();

    // Navigate to the file:// URL directly to allow local file references
    const fileUrl = `file://${path.resolve(tempFilePath).replace(/\\/g, '/')}`;
    await page.goto(fileUrl, { waitUntil: 'load', timeout: 15000 }).catch(() => {});

    // Wait deterministically for local fonts and export pipeline completion
    await page.waitForFunction('window.__exportPipelineDone === true', { timeout: 3000 }).catch(() => {});
    await page.evaluate('document.fonts && document.fonts.ready').catch(() => {});

    // Render US Letter for IEEE publications, A4 for non-IEEE formats
    const pdfBuffer = await page.pdf({
      format: isIEEE ? 'Letter' : 'A4',
      printBackground: true,
      preferCSSPageSize: true
    });

    await browser.close();

    // Cleanup temp file
    if (fs.existsSync(tempFilePath)) {
      fs.unlinkSync(tempFilePath);
      tempFilePath = '';
    }

    res.setHeader('Content-Type', 'application/pdf');
    res.setHeader(
      'Content-Disposition',
      `attachment; filename=research_paper_${isIEEE ? resolvedPubType || 'ieee_conference' : 'manuscript'}.pdf`
    );
    if (isIEEE) {
      res.setHeader('Cache-Control', 'no-store');
      res.setHeader('Access-Control-Expose-Headers', 'X-IEEE-Validation-Status, X-IEEE-Profile, X-IEEE-Compiler');
      res.setHeader('X-IEEE-Validation-Status', 'WARNING');
      res.setHeader('X-IEEE-Profile', String(resolvedPubType || 'ieee_conference'));
      res.setHeader('X-IEEE-Compiler', 'chromium-ieee-fallback');
    }
    return res.send(pdfBuffer);
  } catch (error: any) {
    console.error('[exportProjectPaperPDF] Local fallback failed:', error);
    // Ensure cleanup in case of error
    if (tempFilePath && fs.existsSync(tempFilePath)) {
      try {
        fs.unlinkSync(tempFilePath);
      } catch (e) {}
    }
    return res.status(500).json({ error: error.message });
  }
};

/**
 * Generates an academic visual (diagram, table, or formula) using Qwen AI / DashScope
 * POST /api/projects/:projectId/generate-visual
 */
export const generateVisualWithQwen = async (req: Request, res: Response) => {
  try {
    const userId = (req as any).user?.id || '';
    const userKeys = await getUserApiKeys(userId, req);
    if (!hasAllRequiredUserKeys(userKeys)) {
      return res.status(402).json({
        error: 'API_KEY_REQUIRED',
        message: 'You must configure your personal AI API keys in Settings before generating AI visuals.',
      });
    }

    const { prompt, visualType, rawContent } = req.body;
    const aiRes = await axios.post(
      `${AI_SERVICE_URL}/api/visuals/generate`,
      {
        prompt: prompt || 'Academic architecture diagram',
        visual_type: visualType || 'diagram',
        raw_content: rawContent || '',
        user_id: userId,
        user_api_keys: userKeys,
      },
      { timeout: 60000 }
    );

    return res.status(200).json(aiRes.data);
  } catch (error: any) {
    console.error('[generateVisualWithQwen] Error:', error.message);
    return res.status(500).json({ success: false, error: error.message });
  }
};
