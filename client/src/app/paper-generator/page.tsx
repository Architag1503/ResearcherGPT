'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  CheckCircle,
  ExternalLink,
  FileText,
  FolderPlus,
  Loader2,
  Play,
  Sparkles,
} from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const API_URL = getApiUrl();

export default function PaperGeneratorPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [topic, setTopic] = useState('');
  const [format, setFormat] = useState('IEEE');
  const [ieeeProfile, setIeeeProfile] = useState<'ieee_conference' | 'ieee_journal' | 'ieee_transactions' | 'ieee_access'>('ieee_conference');
  const [pages, setPages] = useState<number>(6);
  const [running, setRunning] = useState(false);
  const [success, setSuccess] = useState('');
  const [error, setError] = useState('');
  const [drafts, setDrafts] = useState<any[]>([]);
  const [loadingDrafts, setLoadingDrafts] = useState(true);

  const loadDrafts = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoadingDrafts(false);
      return;
    }
    setLoadingDrafts(true);
    try {
      const res = await axios.get(`${API_URL}/api/projects/${activeProject._id}/generated-papers`);
      setDrafts(Array.isArray(res.data) ? res.data : []);
    } catch {
      setDrafts([]);
    } finally {
      setLoadingDrafts(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    loadDrafts();
  }, [loadDrafts]);

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject?._id || !topic.trim() || running) return;
    setRunning(true);
    setSuccess('');
    setError('');
    try {
      await axios.post(`${API_URL}/api/agents/run`, {
        projectId: activeProject._id,
        query: topic.trim(),
        format,
        ieeeProfile: format === 'IEEE' ? ieeeProfile : undefined,
        pages,
      });
      setSuccess(
        `Multi-agent pipeline started in ${format} format (${pages} target pages). Inspect live progress inside your project workspace.`
      );
      setTopic('');
      setTimeout(() => loadDrafts(), 2500);
    } catch (err: any) {
      setError(
        err.response?.data?.message ||
          'Failed to trigger multi-agent paper generation. Verify your project API keys in Settings.'
      );
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Automated Research Paper Studio"
        subtitle="Orchestrate retrieval, literature matrix extraction, citation verification, and LaTeX manuscript drafting"
        badgeText={`${drafts.length} Drafts`}
        icon={<FileText className="w-5 h-5 text-indigo-400" />}
      />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select a research project to configure target conference templates and launch automated manuscript synthesis.
            </p>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 px-4 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors"
            >
              Go to Dashboard
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
            {/* Generation Parameters Form */}
            <form
              onSubmit={handleGenerate}
              className="lg:col-span-3 p-6 rounded-2xl border border-zinc-800 bg-zinc-950/80 space-y-5 shadow-xl shadow-black/20 h-fit"
            >
              <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
                <Sparkles className="w-4 h-4 text-indigo-400" />
                <h2 className="text-sm font-semibold text-zinc-100">Configure Manuscript Run</h2>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-zinc-300">Research Topic or Thesis Statement</label>
                <textarea
                  rows={4}
                  required
                  placeholder="e.g. Evaluating Sparse Cross-Encoder Re-Ranking Pipelines for Low-Latency Scientific RAG"
                  value={topic}
                  onChange={(e) => setTopic(e.target.value)}
                  className="w-full p-3.5 bg-zinc-900 border border-zinc-800 rounded-xl text-sm text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-zinc-300">Publication Template</label>
                  <select
                    value={format}
                    onChange={(e) => setFormat(e.target.value)}
                    className="w-full h-10 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs font-medium text-zinc-200 focus:outline-none focus:border-indigo-500"
                  >
                    <option value="IEEE">IEEE Two-Column</option>
                    <option value="ACM">ACM Proceedings</option>
                    <option value="Springer">Springer LNCS</option>
                    <option value="APA">APA 7th Edition</option>
                  </select>
                </div>

                {format === 'IEEE' && (
                  <div className="space-y-1.5">
                    <label className="text-xs font-semibold text-zinc-300">IEEE Publication Profile</label>
                    <select
                      value={ieeeProfile}
                      onChange={(e) => setIeeeProfile(e.target.value as any)}
                      className="w-full h-10 px-3 bg-zinc-900 border border-indigo-500/40 rounded-xl text-xs font-medium text-indigo-200 focus:outline-none focus:border-indigo-500"
                    >
                      <option value="ieee_conference">IEEE Conference</option>
                      <option value="ieee_journal">IEEE Journal</option>
                      <option value="ieee_transactions">IEEE Transactions</option>
                      <option value="ieee_access">IEEE Access</option>
                    </select>
                  </div>
                )}

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-zinc-300">Target Page Length</label>
                  <select
                    value={pages}
                    onChange={(e) => setPages(Number(e.target.value) || 6)}
                    className="w-full h-10 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs font-medium text-zinc-200 focus:outline-none focus:border-indigo-500"
                  >
                    <option value={4}>4 Pages (Short Paper)</option>
                    <option value={6}>6 Pages (Conference Standard)</option>
                    <option value={8}>8 Pages (Extended Conference)</option>
                    <option value={12}>12 Pages (Journal / Survey)</option>
                  </select>
                </div>
              </div>

              {error && (
                <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/25 text-red-300 text-xs">
                  {error}
                </div>
              )}

              {success && (
                <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-emerald-300 text-xs flex flex-wrap items-center justify-between gap-2">
                  <span className="flex items-center gap-2">
                    <CheckCircle className="w-4 h-4 shrink-0" />
                    {success}
                  </span>
                  {activeProject && (
                    <Link
                      href={`/projects/${activeProject._id}?tab=agents`}
                      className="text-emerald-200 underline font-semibold"
                    >
                      Watch Progress →
                    </Link>
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={running || !topic.trim()}
                className="w-full h-11 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-semibold flex items-center justify-center gap-2 transition-colors shadow-lg shadow-indigo-600/20"
              >
                {running ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                <span>{running ? 'Launching Agents...' : 'Generate Complete Research Paper'}</span>
              </button>
            </form>

            {/* Saved Drafts List */}
            <section className="lg:col-span-2 p-6 rounded-2xl border border-zinc-800 bg-zinc-950/80 space-y-4">
              <div className="flex items-center justify-between border-b border-zinc-800 pb-3">
                <h3 className="text-sm font-semibold text-zinc-100">Generated Manuscripts</h3>
                <span className="text-[11px] text-zinc-500 font-mono">{drafts.length} saved</span>
              </div>

              {loadingDrafts ? (
                <div className="py-12 flex flex-col items-center justify-center gap-2 text-zinc-500 text-xs">
                  <Loader2 className="w-5 h-5 animate-spin text-indigo-400" />
                  <span>Loading drafts...</span>
                </div>
              ) : drafts.length === 0 ? (
                <div className="py-12 text-center text-xs text-zinc-500 border border-dashed border-zinc-800 rounded-xl p-4">
                  No drafts saved yet for this project. Launch your first paper run on the left.
                </div>
              ) : (
                <div className="space-y-3 max-h-[460px] overflow-y-auto pr-1">
                  {drafts.map((draft, idx) => (
                    <div
                      key={draft._id || idx}
                      className="p-3.5 rounded-xl border border-zinc-800 bg-zinc-900/40 hover:border-zinc-700 transition-colors space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="text-xs font-semibold text-zinc-100 line-clamp-2 leading-snug">
                          {draft.title || 'Untitled Manuscript'}
                        </h4>
                        <span className="px-2 py-0.5 rounded bg-indigo-500/15 border border-indigo-500/25 text-indigo-300 text-[10px] font-semibold shrink-0">
                          {draft.ieeeProfile ? `IEEE · ${String(draft.ieeeProfile).replace('ieee_', '')}` : (draft.format || 'IEEE')}
                        </span>
                      </div>
                      <div className="flex items-center justify-between text-[11px] text-zinc-500">
                        <span>{Array.isArray(draft.sections) ? `${draft.sections.length} sections` : 'Manuscript'}</span>
                        {activeProject && draft._id && (
                          <Link
                            href={`/projects/${activeProject._id}?tab=editor&paperId=${draft._id}`}
                            className="text-indigo-400 hover:text-indigo-300 font-semibold flex items-center gap-1"
                          >
                            <span>Open Editor</span>
                            <ExternalLink className="w-3 h-3" />
                          </Link>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
