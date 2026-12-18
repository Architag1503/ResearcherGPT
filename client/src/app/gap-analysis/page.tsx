'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  AlertTriangle,
  Check,
  Edit,
  FolderPlus,
  Loader2,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const API_URL = getApiUrl();

interface ResearchGap {
  _id: string;
  title: string;
  description: string;
  category?: string;
  impactScore?: number;
  feasibilityScore?: number;
  evidence?: string[];
}

export default function GapAnalysisPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [gaps, setGaps] = useState<ResearchGap[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Create form state
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState('Methodology');
  const [impactScore, setImpactScore] = useState<number>(8);
  const [feasibilityScore, setFeasibilityScore] = useState<number>(7);
  const [evidence, setEvidence] = useState('');

  // Edit form state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editDescription, setEditDescription] = useState('');
  const [editCategory, setEditCategory] = useState('Methodology');
  const [editImpactScore, setEditImpactScore] = useState<number>(8);
  const [editFeasibilityScore, setEditFeasibilityScore] = useState<number>(7);
  const [editEvidence, setEditEvidence] = useState('');

  // AI generation state
  const [generatingBatch, setGeneratingBatch] = useState(false);
  const [generatingCardId, setGeneratingCardId] = useState<string | null>(null);

  const fetchGaps = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await axios.get(`${API_URL}/api/projects/${activeProject._id}/gaps`);
      setGaps(Array.isArray(res.data) ? res.data : []);
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to fetch research gaps.');
      setGaps([]);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    fetchGaps();
  }, [fetchGaps]);

  const handleCreateGap = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject?._id || !title.trim() || !description.trim()) return;
    setCreating(true);
    setError('');
    try {
      await axios.post(`${API_URL}/api/projects/${activeProject._id}/gaps`, {
        title: title.trim(),
        description: description.trim(),
        category,
        impactScore,
        feasibilityScore,
        evidence: evidence
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setTitle('');
      setDescription('');
      setEvidence('');
      setShowCreateForm(false);
      await fetchGaps();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to create research gap.');
    } finally {
      setCreating(false);
    }
  };

  const handleUpdateGap = async (gapId: string) => {
    try {
      await axios.put(`${API_URL}/api/projects/gaps/${gapId}`, {
        title: editTitle,
        description: editDescription,
        category: editCategory,
        impactScore: editImpactScore,
        feasibilityScore: editFeasibilityScore,
        evidence: editEvidence
          .split('\n')
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setEditingId(null);
      await fetchGaps();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to update research gap.');
    }
  };

  const handleDeleteGap = async (gapId: string) => {
    try {
      await axios.delete(`${API_URL}/api/projects/gaps/${gapId}`);
      await fetchGaps();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to delete research gap.');
    }
  };

  const handleBatchGenerateGaps = async () => {
    if (!activeProject?._id || generatingBatch) return;
    setGeneratingBatch(true);
    setError('');
    try {
      await axios.post(`${API_URL}/api/projects/${activeProject._id}/gaps/generate`);
      await fetchGaps();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to synthesize AI research gaps.');
    } finally {
      setGeneratingBatch(false);
    }
  };

  const handleFillSingleWithAI = async (mode: 'create' | 'edit', targetId = 'create') => {
    if (!activeProject?._id) return;
    setGeneratingCardId(targetId);
    setError('');
    try {
      const res = await axios.post(`${API_URL}/api/projects/${activeProject._id}/gaps/generate-single`);
      const generated = res.data || {};
      if (mode === 'create') {
        setTitle(generated.title || '');
        setDescription(generated.description || '');
        setCategory(generated.category || 'Methodology');
        setImpactScore(generated.impactScore || 8);
        setFeasibilityScore(generated.feasibilityScore || 7);
        setEvidence(Array.isArray(generated.evidence) ? generated.evidence.join('\n') : '');
      } else {
        setEditTitle(generated.title || '');
        setEditDescription(generated.description || '');
        setEditCategory(generated.category || 'Methodology');
        setEditImpactScore(generated.impactScore || 8);
        setEditFeasibilityScore(generated.feasibilityScore || 7);
        setEditEvidence(Array.isArray(generated.evidence) ? generated.evidence.join('\n') : '');
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to draft AI gap details.');
    } finally {
      setGeneratingCardId(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Research Gap Analysis"
        subtitle="Quantified blindspots, methodological flaws, and high-impact novelty opportunities"
        badgeText={`${gaps.length} Gaps`}
        icon={<AlertTriangle className="w-5 h-5 text-amber-400" />}
        actions={
          activeProject && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleBatchGenerateGaps}
                disabled={generatingBatch}
                className="px-3.5 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-indigo-300 text-xs font-semibold flex items-center gap-1.5 transition-colors disabled:opacity-50"
              >
                <Sparkles className={`w-3.5 h-3.5 ${generatingBatch ? 'animate-spin' : ''}`} />
                <span>{generatingBatch ? 'Discovering...' : 'AI Discover Gaps'}</span>
              </button>
              <button
                type="button"
                onClick={() => setShowCreateForm((v) => !v)}
                className="px-3.5 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
              >
                {showCreateForm ? <X className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                <span>{showCreateForm ? 'Close' : 'New Gap'}</span>
              </button>
            </div>
          )
        }
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Create or choose a project on the dashboard to analyze empirical research gaps and feasibility ratings.
            </p>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 px-4 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors"
            >
              Go to Dashboard
            </Link>
          </div>
        ) : (
          <>
            {error && (
              <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/25 text-red-300 text-xs">
                {error}
              </div>
            )}

            {showCreateForm && (
              <form
                onSubmit={handleCreateGap}
                className="p-5 rounded-2xl border border-indigo-500/30 bg-zinc-950/90 space-y-4 shadow-xl shadow-black/30"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 pb-3">
                  <div>
                    <h3 className="text-sm font-semibold text-zinc-100">Document New Research Gap</h3>
                    <p className="text-[11px] text-zinc-500">Define manually or let AI draft a candidate gap from project papers.</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleFillSingleWithAI('create', 'create')}
                    disabled={generatingCardId === 'create'}
                    className="px-3 h-8 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300 text-xs font-semibold flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <Sparkles className={`w-3.5 h-3.5 ${generatingCardId === 'create' ? 'animate-spin' : ''}`} />
                    <span>{generatingCardId === 'create' ? 'Drafting...' : 'Draft with AI'}</span>
                  </button>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="md:col-span-2 space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Gap Title</label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Lack of cross-domain validation for sparse attention graphs"
                      value={title}
                      onChange={(e) => setTitle(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Category</label>
                    <select
                      value={category}
                      onChange={(e) => setCategory(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    >
                      <option value="Methodology">Methodology</option>
                      <option value="Dataset">Dataset</option>
                      <option value="Theory">Theory</option>
                      <option value="Evaluation">Evaluation</option>
                      <option value="Scalability">Scalability</option>
                    </select>
                  </div>
                </div>

                <div className="space-y-1">
                  <label className="text-[10px] text-zinc-400 font-semibold uppercase">Detailed Description</label>
                  <textarea
                    rows={3}
                    required
                    placeholder="Explain what existing literature misses and why solving it matters..."
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    className="w-full p-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                  />
                </div>

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Impact Score (1-10)</label>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={impactScore}
                      onChange={(e) => setImpactScore(Number(e.target.value) || 5)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Feasibility Score (1-10)</label>
                    <input
                      type="number"
                      min={1}
                      max={10}
                      value={feasibilityScore}
                      onChange={(e) => setFeasibilityScore(Number(e.target.value) || 5)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Supporting Evidence (1 per line)</label>
                    <input
                      type="text"
                      placeholder="Citation keys or observation notes"
                      value={evidence}
                      onChange={(e) => setEvidence(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowCreateForm(false)}
                    className="px-3.5 h-8 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={creating}
                    className="px-4 h-8 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center gap-1.5"
                  >
                    {creating && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    <span>Save Gap</span>
                  </button>
                </div>
              </form>
            )}

            {loading ? (
              <div className="py-24 flex flex-col items-center justify-center gap-3 text-zinc-400 text-xs">
                <RefreshCw className="w-6 h-6 animate-spin text-indigo-400" />
                <span>Evaluating project literature gaps...</span>
              </div>
            ) : gaps.length === 0 ? (
              <div className="py-20 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/40 text-center space-y-3">
                <AlertTriangle className="w-9 h-9 text-amber-400/70 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">No Research Gaps Mapped Yet</h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto">
                  Click <span className="text-zinc-300 font-medium">AI Discover Gaps</span> or create a gap card manually to capture open opportunities.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                {gaps.map((g) => (
                  <div
                    key={g._id}
                    className="p-5 rounded-2xl border border-zinc-800 bg-zinc-950/80 hover:border-zinc-700 transition-all space-y-3 flex flex-col justify-between shadow-lg shadow-black/20"
                  >
                    {editingId === g._id ? (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between border-b border-zinc-800 pb-2">
                          <span className="text-xs font-semibold text-indigo-300">Editing Gap</span>
                          <button
                            type="button"
                            onClick={() => handleFillSingleWithAI('edit', g._id)}
                            disabled={generatingCardId === g._id}
                            className="px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300 text-[11px] font-semibold flex items-center gap-1"
                          >
                            <Sparkles className={`w-3 h-3 ${generatingCardId === g._id ? 'animate-spin' : ''}`} />
                            Regenerate AI
                          </button>
                        </div>

                        <input
                          type="text"
                          value={editTitle}
                          onChange={(e) => setEditTitle(e.target.value)}
                          className="w-full h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <textarea
                          rows={3}
                          value={editDescription}
                          onChange={(e) => setEditDescription(e.target.value)}
                          className="w-full p-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <div className="grid grid-cols-3 gap-2">
                          <input
                            type="text"
                            value={editCategory}
                            onChange={(e) => setEditCategory(e.target.value)}
                            className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200"
                          />
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={editImpactScore}
                            onChange={(e) => setEditImpactScore(Number(e.target.value) || 5)}
                            className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200"
                          />
                          <input
                            type="number"
                            min={1}
                            max={10}
                            value={editFeasibilityScore}
                            onChange={(e) => setEditFeasibilityScore(Number(e.target.value) || 5)}
                            className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200"
                          />
                        </div>
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="px-3 py-1 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-zinc-300"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => handleUpdateGap(g._id)}
                            className="px-3 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white flex items-center gap-1"
                          >
                            <Check className="w-3.5 h-3.5" /> Save
                          </button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="space-y-3">
                          <div className="flex items-center justify-between gap-2 border-b border-zinc-800 pb-2.5">
                            <span className="px-2.5 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/25 text-amber-300 text-[10px] font-semibold uppercase tracking-wider">
                              {g.category || 'Research Gap'}
                            </span>
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingId(g._id);
                                  setEditTitle(g.title || '');
                                  setEditDescription(g.description || '');
                                  setEditCategory(g.category || 'Methodology');
                                  setEditImpactScore(g.impactScore || 7);
                                  setEditFeasibilityScore(g.feasibilityScore || 7);
                                  setEditEvidence(Array.isArray(g.evidence) ? g.evidence.join('\n') : '');
                                }}
                                className="p-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-400 hover:text-indigo-300 transition-colors"
                                aria-label="Edit gap"
                              >
                                <Edit className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteGap(g._id)}
                                className="p-1.5 rounded-lg bg-zinc-900 hover:bg-red-950/50 border border-zinc-800 text-zinc-500 hover:text-red-400 transition-colors"
                                aria-label="Delete gap"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>

                          <h3 className="text-sm font-bold text-zinc-100 leading-snug">{g.title}</h3>
                          <p className="text-xs text-zinc-400 leading-relaxed">{g.description}</p>

                          {Array.isArray(g.evidence) && g.evidence.length > 0 && (
                            <div className="p-2.5 rounded-xl bg-zinc-900/60 border border-zinc-800 space-y-1">
                              <span className="block text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                                Supporting Evidence
                              </span>
                              <ul className="list-disc pl-4 text-[11px] text-zinc-400 space-y-0.5">
                                {g.evidence.map((ev, idx) => (
                                  <li key={idx}>{ev}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>

                        <div className="flex items-center justify-between border-t border-zinc-800 pt-3 text-[11px] font-medium">
                          <span className="px-2.5 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-300">
                            Impact: {g.impactScore ?? 7}/10
                          </span>
                          <span className="px-2.5 py-0.5 rounded-md bg-cyan-500/10 border border-cyan-500/20 text-cyan-300">
                            Feasibility: {g.feasibilityScore ?? 7}/10
                          </span>
                        </div>
                      </>
                    )}
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
