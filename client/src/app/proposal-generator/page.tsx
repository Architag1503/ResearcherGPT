'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { FileSymlink, FolderPlus, Layers, Loader2, RefreshCw, Sparkles } from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const API_URL = getApiUrl();

export default function ProposalGeneratorPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [proposal, setProposal] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [topicInput, setTopicInput] = useState('');
  const [error, setError] = useState('');

  const loadProposal = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await axios.get(`${API_URL}/api/projects/${activeProject._id}/generated-papers`);
      const list = Array.isArray(res.data) ? res.data : [];
      const proposals = list.filter((p: any) =>
        String(p.title || '').startsWith('Research Proposal:')
      );
      if (proposals.length > 0) {
        const p = proposals[0];
        const sections = Array.isArray(p.sections) ? p.sections : [];
        const prob = sections.find((s: any) => s.title === 'Problem Statement')?.content || '';
        const objsRaw = sections.find((s: any) => s.title === 'Objectives')?.content || '';
        const tlRaw = sections.find((s: any) => s.title === 'Timeline')?.content || '';
        setProposal({
          title: p.title,
          problem_statement: prob,
          objectives: objsRaw.split('\n').filter(Boolean),
          timeline: tlRaw.split('\n').filter(Boolean),
        });
      } else {
        setProposal(null);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Unable to load project proposals.');
      setProposal(null);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    loadProposal();
  }, [loadProposal]);

  const generateProposal = async () => {
    if (!activeProject?._id || generating) return;
    setGenerating(true);
    setError('');
    try {
      await axios.post(`${API_URL}/api/agents/run`, {
        projectId: activeProject._id,
        query: topicInput.trim() || `${activeProject.name} — Multi-Agent Research Proposal`,
        workflowType: 'proposal',
      });
      await new Promise((resolve) => setTimeout(resolve, 3500));
      await loadProposal();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to trigger proposal generation.');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Research Proposal Generator"
        subtitle="Structured grant & thesis proposal drafting with problem statements, objectives, and milestone schedules"
        icon={<FileSymlink className="w-5 h-5 text-indigo-400" />}
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select a research project to synthesize grant proposals, objectives, and research roadmaps.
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
            {/* Topic Input & Action Bar */}
            <div className="p-4 rounded-2xl border border-zinc-800 bg-zinc-950/80 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
              <input
                type="text"
                placeholder={`Proposal topic focus (default: ${activeProject?.name || 'current project'})`}
                value={topicInput}
                onChange={(e) => setTopicInput(e.target.value)}
                className="flex-1 h-10 px-3.5 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
              />
              <button
                type="button"
                onClick={generateProposal}
                disabled={generating}
                className="px-4 h-10 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center justify-center gap-1.5 shrink-0 transition-colors"
              >
                {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                <span>{generating ? 'Synthesizing...' : proposal ? 'Regenerate Proposal' : 'Generate Proposal'}</span>
              </button>
            </div>

            {error && (
              <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/25 text-red-300 text-xs">
                {error}
              </div>
            )}

            {loading ? (
              <div className="py-24 flex flex-col items-center justify-center gap-3 text-zinc-400 text-xs">
                <RefreshCw className="w-6 h-6 animate-spin text-indigo-400" />
                <span>Loading project proposal...</span>
              </div>
            ) : !proposal ? (
              <div className="py-20 px-6 border border-dashed border-zinc-800 rounded-2xl bg-zinc-950/40 text-center space-y-3">
                <Layers className="w-10 h-10 text-zinc-600 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">No Research Proposal Yet</h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto">
                  Enter an optional topic focus above and click Generate Proposal to draft an executive problem statement, core objectives, and delivery timeline.
                </p>
              </div>
            ) : (
              <div className="p-6 sm:p-8 rounded-2xl border border-zinc-800 bg-zinc-950/85 space-y-6 shadow-xl shadow-black/20">
                <div className="border-b border-zinc-800 pb-4">
                  <span className="px-2.5 py-0.5 rounded-full bg-indigo-500/10 border border-indigo-500/25 text-indigo-300 text-[10px] font-semibold uppercase tracking-wider">
                    Structured Proposal
                  </span>
                  <h2 className="text-lg font-bold text-zinc-100 mt-2">{proposal.title}</h2>
                </div>

                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    1. Problem Statement & Motivation
                  </h3>
                  <p className="text-sm text-zinc-300 leading-relaxed bg-zinc-900/50 border border-zinc-800 p-4 rounded-xl">
                    {proposal.problem_statement || 'No problem statement recorded.'}
                  </p>
                </div>

                <div className="space-y-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    2. Key Research Objectives
                  </h3>
                  <ul className="space-y-2">
                    {proposal.objectives.map((o: string, idx: number) => (
                      <li
                        key={idx}
                        className="p-3 rounded-xl bg-zinc-900/40 border border-zinc-800 text-xs text-zinc-200 flex items-start gap-2.5"
                      >
                        <span className="w-5 h-5 rounded-full bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 text-[10px] font-bold flex items-center justify-center shrink-0">
                          {idx + 1}
                        </span>
                        <span className="leading-relaxed">{o}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="space-y-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    3. Execution Roadmap & Timeline
                  </h3>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {proposal.timeline.map((t: string, idx: number) => (
                      <div
                        key={idx}
                        className="p-3.5 rounded-xl border border-zinc-800 bg-zinc-900/50 text-xs text-zinc-300 leading-relaxed"
                      >
                        {t}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
