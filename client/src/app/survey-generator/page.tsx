'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { FolderPlus, GitPullRequest, Layers, Loader2, RefreshCw, Sparkles } from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';
import { stripMarkdownItalics } from '../../components/CitationCard';

const API_URL = getApiUrl();

function safeParseJson<T>(raw: string, fallback: T): T {
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export default function SurveyGeneratorPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [survey, setSurvey] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [topicInput, setTopicInput] = useState('');
  const [error, setError] = useState('');

  const loadSurvey = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await axios.get(`${API_URL}/api/projects/${activeProject._id}/generated-papers`);
      const list = Array.isArray(res.data) ? res.data : [];
      const surveys = list.filter(
        (p: any) =>
          String(p.title || '').startsWith('Comprehensive Survey:') ||
          (Array.isArray(p.sections) && p.sections.some((s: any) => s.title === 'Taxonomy Tree'))
      );
      if (surveys.length > 0) {
        const p = surveys[0];
        const taxContent = p.sections?.find((s: any) => s.title === 'Taxonomy Tree')?.content || '{}';
        const themesContent = p.sections?.find((s: any) => s.title === 'Thematic Synthesis')?.content || '[]';
        const taxonomy = safeParseJson<any>(taxContent, { category_name: p.title, subcategories: [] });
        const themes = safeParseJson<any[]>(themesContent, []);
        setSurvey({
          title: p.title,
          taxonomy: taxonomy && typeof taxonomy === 'object' ? taxonomy : { category_name: p.title, subcategories: [] },
          themes: Array.isArray(themes) ? themes : [],
          rawFallback: Array.isArray(themes) && themes.length === 0 ? themesContent : '',
        });
      } else {
        setSurvey(null);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Unable to load generated taxonomy surveys.');
      setSurvey(null);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    loadSurvey();
  }, [loadSurvey]);

  const generateSurvey = async () => {
    if (!activeProject?._id || generating) return;
    setGenerating(true);
    setError('');
    try {
      await axios.post(`${API_URL}/api/agents/run`, {
        projectId: activeProject._id,
        query: topicInput.trim() || `${activeProject.name} — Hierarchical Taxonomy Survey`,
        workflowType: 'survey',
      });
      await new Promise((resolve) => setTimeout(resolve, 3500));
      await loadSurvey();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to run taxonomy survey generator.');
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Taxonomy & Survey Generator"
        subtitle="Hierarchical research taxonomies and cross-cutting thematic literature synthesis"
        icon={<GitPullRequest className="w-5 h-5 text-indigo-400" />}
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select a research project to build hierarchical taxonomies and synthesize literature themes.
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
                placeholder={`Survey domain topic (default: ${activeProject?.name || 'project'})`}
                value={topicInput}
                onChange={(e) => setTopicInput(e.target.value)}
                className="flex-1 h-10 px-3.5 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-100 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
              />
              <button
                type="button"
                onClick={generateSurvey}
                disabled={generating}
                className="px-4 h-10 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center justify-center gap-1.5 shrink-0 transition-colors"
              >
                {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                <span>{generating ? 'Synthesizing...' : survey ? 'Regenerate Survey' : 'Generate Survey'}</span>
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
                <span>Compiling taxonomic tree and thematic clusters...</span>
              </div>
            ) : !survey ? (
              <div className="py-20 px-6 border border-dashed border-zinc-800 rounded-2xl bg-zinc-950/40 text-center space-y-3">
                <Layers className="w-10 h-10 text-zinc-600 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">No Taxonomy Survey Yet</h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto">
                  Click Generate Survey above to cluster uploaded studies into structured subfields and research themes.
                </p>
              </div>
            ) : (
              <div className="p-6 sm:p-8 rounded-2xl border border-zinc-800 bg-zinc-950/85 space-y-6 shadow-xl shadow-black/20">
                <div className="border-b border-zinc-800 pb-4">
                  <span className="px-2.5 py-0.5 rounded-full bg-indigo-500/10 border border-indigo-500/25 text-indigo-300 text-[10px] font-semibold uppercase tracking-wider">
                    Survey Architecture
                  </span>
                  <h2 className="text-lg font-bold text-zinc-100 mt-2">{survey.title}</h2>
                </div>

                {/* Hierarchical Taxonomy */}
                <div className="space-y-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    1. Hierarchical Research Taxonomy
                  </h3>
                  <div className="p-4 rounded-xl border border-indigo-500/25 bg-indigo-500/5 space-y-3">
                    <p className="font-bold text-sm text-indigo-300">
                      {survey.taxonomy?.category_name || 'Domain Taxonomy'}
                    </p>
                    {Array.isArray(survey.taxonomy?.subcategories) && survey.taxonomy.subcategories.length > 0 ? (
                      <div className="pl-4 border-l-2 border-zinc-800 space-y-3.5">
                        {survey.taxonomy.subcategories.map((sub: any, idx: number) => (
                          <div key={idx} className="space-y-1.5">
                            <p className="font-semibold text-xs text-zinc-200">{sub.category_name}</p>
                            {Array.isArray(sub.papers) && sub.papers.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {sub.papers.map((p: string, pidx: number) => (
                                  <span
                                    key={pidx}
                                    className="px-2.5 py-0.5 rounded-md bg-zinc-900 border border-zinc-800 text-[11px] text-zinc-300"
                                  >
                                    {stripMarkdownItalics(p)}
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-xs text-zinc-500">Taxonomy subcategories not populated yet.</p>
                    )}
                  </div>
                </div>

                {/* Thematic Clusters */}
                <div className="space-y-3">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-400">
                    2. Thematic Research Synthesis
                  </h3>
                  {Array.isArray(survey.themes) && survey.themes.length > 0 ? (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 text-xs">
                      {survey.themes.map((t: any, idx: number) => (
                        <div
                          key={idx}
                          className="p-4 rounded-xl border border-zinc-800 bg-zinc-900/50 space-y-1.5"
                        >
                          <p className="font-semibold text-zinc-100 text-sm">{t.theme || `Theme ${idx + 1}`}</p>
                          <p className="text-zinc-400 leading-relaxed">{t.summary || String(t)}</p>
                        </div>
                      ))}
                    </div>
                  ) : survey.rawFallback ? (
                    <div className="p-4 rounded-xl border border-zinc-800 bg-zinc-900/40 text-xs text-zinc-300 leading-relaxed whitespace-pre-wrap">
                      {survey.rawFallback}
                    </div>
                  ) : (
                    <p className="text-xs text-zinc-500">No thematic sections generated.</p>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
