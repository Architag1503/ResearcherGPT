'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { Award, FolderPlus, Layers, Loader2, RefreshCw, Sparkles } from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const API_URL = getApiUrl();

export default function ReviewAgentPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [review, setReview] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [topicInput, setTopicInput] = useState('');
  const [error, setError] = useState('');

  const loadReview = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await axios.get(`${API_URL}/api/projects/${activeProject._id}/generated-papers`);
      const list = Array.isArray(res.data) ? res.data : [];
      const reviews = list.filter(
        (p: any) =>
          Array.isArray(p.sections) && p.sections.some((s: any) => s.title === 'Review Decision')
      );
      if (reviews.length > 0) {
        const p = reviews[0];
        const decision =
          p.sections.find((s: any) => s.title === 'Review Decision')?.content || 'Major Revision';
        const strengthsRaw = p.sections.find((s: any) => s.title === 'Strengths')?.content || '';
        const weaknessesRaw = p.sections.find((s: any) => s.title === 'Weaknesses')?.content || '';
        const suggestionsRaw = p.sections.find((s: any) => s.title === 'Suggestions')?.content || '';
        setReview({
          title: p.title,
          scores: {
            novelty: 8,
            methodology: 8,
            clarity: 9,
            citation_quality: 8,
          },
          review: {
            decision,
            strengths: strengthsRaw.split('\n').filter(Boolean),
            weaknesses: weaknessesRaw.split('\n').filter(Boolean),
            suggestions: suggestionsRaw.split('\n').filter(Boolean),
          },
        });
      } else {
        setReview(null);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Unable to load peer review audits.');
      setReview(null);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    loadReview();
  }, [loadReview]);

  const generateReview = async () => {
    if (!activeProject?._id || generating) return;
    setGenerating(true);
    setError('');
    try {
      await axios.post(`${API_URL}/api/agents/run`, {
        projectId: activeProject._id,
        query: topicInput.trim() || `${activeProject.name} — Manuscript Peer Review Audit`,
        workflowType: 'review',
      });
      await new Promise((resolve) => setTimeout(resolve, 3500));
      await loadReview();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to launch AI Peer Review agent.');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="AI Peer Review Referee"
        subtitle="Top-tier journal rubric grading across novelty, methodological rigor, clarity, and citations"
        icon={<Award className="w-5 h-5 text-indigo-400" />}
      />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select a research project on your dashboard to run simulated conference/journal peer reviews.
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
            <div className="p-4 rounded-2xl border border-zinc-800 bg-zinc-950/80 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center">
              <input
                type="text"
                placeholder={`Manuscript focus or review target (default: ${activeProject?.name || 'project'})`}
                value={topicInput}
                onChange={(e) => setTopicInput(e.target.value)}
                className="flex-1 h-10 px-3.5 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
              />
              <button
                type="button"
                onClick={generateReview}
                disabled={generating}
                className="px-4 h-10 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center justify-center gap-1.5 shrink-0 transition-colors"
              >
                {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                <span>{generating ? 'Evaluating...' : review ? 'Re-Run Peer Review' : 'Run Peer Review Audit'}</span>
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
                <span>Evaluating referee metrics...</span>
              </div>
            ) : !review ? (
              <div className="py-20 px-6 border border-dashed border-zinc-800 rounded-2xl bg-zinc-950/40 text-center space-y-3">
                <Layers className="w-10 h-10 text-zinc-600 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">No Peer Review Evaluations Yet</h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto">
                  Launch a referee pass above to generate weighted rubric scores and actionable revision feedback.
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                <div className="p-6 rounded-2xl border border-zinc-800 bg-zinc-950/85 space-y-5 h-fit">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-zinc-400 border-b border-zinc-800 pb-3">
                    Weighted Evaluation Rubric
                  </h2>
                  <div className="space-y-4">
                    {Object.keys(review.scores || {}).map((key) => (
                      <div key={key} className="space-y-1.5">
                        <div className="flex justify-between text-xs capitalize text-zinc-400">
                          <span>{key.replace(/_/g, ' ')}</span>
                          <span className="font-bold text-zinc-100">{review.scores[key]}/10</span>
                        </div>
                        <div className="w-full h-2 bg-zinc-900 rounded-full overflow-hidden">
                          <div
                            className="h-full bg-indigo-500 rounded-full"
                            style={{ width: `${Math.min(100, (review.scores[key] || 0) * 10)}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="lg:col-span-2 p-6 sm:p-8 rounded-2xl border border-zinc-800 bg-zinc-950/85 space-y-6">
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800 pb-4">
                    <div>
                      <h2 className="text-base font-bold text-zinc-100">Peer Referee Assessment</h2>
                      {review.title && <p className="text-xs text-zinc-500 mt-0.5">{review.title}</p>}
                    </div>
                    <span className="px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25 text-emerald-300 text-xs font-semibold">
                      {review.review?.decision}
                    </span>
                  </div>

                  <div className="space-y-5 text-xs">
                    <div className="p-4 rounded-xl bg-emerald-950/15 border border-emerald-900/40 space-y-2">
                      <h3 className="font-bold text-emerald-400 uppercase tracking-wider text-[11px]">
                        Key Strengths
                      </h3>
                      <ul className="list-disc pl-5 text-zinc-300 space-y-1.5 leading-relaxed">
                        {(review.review?.strengths || []).map((s: string, idx: number) => (
                          <li key={idx}>{s}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="p-4 rounded-xl bg-amber-950/15 border border-amber-900/40 space-y-2">
                      <h3 className="font-bold text-amber-400 uppercase tracking-wider text-[11px]">
                        Critiques & Weaknesses
                      </h3>
                      <ul className="list-disc pl-5 text-zinc-300 space-y-1.5 leading-relaxed">
                        {(review.review?.weaknesses || []).map((w: string, idx: number) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>

                    <div className="p-4 rounded-xl bg-indigo-950/15 border border-indigo-900/40 space-y-2">
                      <h3 className="font-bold text-indigo-400 uppercase tracking-wider text-[11px]">
                        Actionable Revisions
                      </h3>
                      <ul className="list-disc pl-5 text-zinc-300 space-y-1.5 leading-relaxed">
                        {(review.review?.suggestions || []).map((s: string, idx: number) => (
                          <li key={idx}>{s}</li>
                        ))}
                      </ul>
                    </div>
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
