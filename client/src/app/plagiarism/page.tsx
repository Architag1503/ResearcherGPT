'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  AlertTriangle,
  CheckCircle,
  ExternalLink,
  FolderPlus,
  Loader2,
  Play,
  RefreshCw,
  Shield,
  ShieldAlert,
} from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const API_URL = getApiUrl();

export default function PlagiarismPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [reports, setReports] = useState<any[]>([]);
  const [selectedReport, setSelectedReport] = useState<any>(null);
  const [papers, setPapers] = useState<any[]>([]);
  const [selectedPaperId, setSelectedPaperId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState('');

  const loadData = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const [repRes, paperRes] = await Promise.all([
        axios.get(`${API_URL}/api/projects/${activeProject._id}/plagiarism-reports`),
        axios.get(`${API_URL}/api/projects/${activeProject._id}/generated-papers`),
      ]);
      const repList = Array.isArray(repRes.data) ? repRes.data : [];
      const paperList = Array.isArray(paperRes.data) ? paperRes.data : [];
      setReports(repList);
      setSelectedReport(repList[0] || null);
      setPapers(paperList);
      if (paperList.length > 0) {
        setSelectedPaperId((prev) => prev || paperList[0]._id);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Unable to load plagiarism audit reports.');
      setReports([]);
      setSelectedReport(null);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRunAudit = async () => {
    if (!activeProject?._id || !selectedPaperId || running) return;
    setRunning(true);
    setError('');
    try {
      const res = await axios.post(
        `${API_URL}/api/projects/${activeProject._id}/plagiarism-reports/${selectedPaperId}/run`
      );
      await loadData();
      if (res.data?._id) {
        setSelectedReport(res.data);
      }
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to execute originality & plagiarism scan.');
    } finally {
      setRunning(false);
    }
  };

  const overall = selectedReport ? selectedReport.overallScore ?? selectedReport.similarityPercentage ?? 0 : 0;
  const risk = selectedReport ? selectedReport.overallScore ?? selectedReport.riskScore ?? 0 : 0;
  const matchesList = selectedReport
    ? selectedReport.matches ?? [
        ...(selectedReport.exactMatches || []).map((m: any) => ({
          sentence: m.text || m.sentence,
          source: m.source || m.matchedPaperTitle || 'Corpus Match',
          similarity: m.similarity ?? 100,
        })),
        ...(selectedReport.semanticMatches || []).map((m: any) => ({
          sentence: m.text || m.sentence,
          source: m.matchedPaperTitle || m.source || 'Semantic Match',
          similarity: m.similarity ?? Math.round((m.score || 0) * 100),
        })),
      ]
    : [];

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Originality & Plagiarism Audit"
        subtitle="Exact N-gram & semantic embedding check across your manuscript and ingested corpus"
        badgeText={reports.length > 0 ? `${reports.length} Audits` : undefined}
        icon={<Shield className="w-5 h-5 text-emerald-400" />}
        actions={
          activeProject && papers.length > 0 && (
            <div className="flex items-center gap-2">
              <select
                value={selectedPaperId}
                onChange={(e) => setSelectedPaperId(e.target.value)}
                className="h-9 px-3 rounded-xl bg-zinc-900 border border-zinc-800 text-xs text-zinc-200 max-w-[200px] truncate focus:outline-none focus:border-indigo-500"
              >
                {papers.map((p) => (
                  <option key={p._id} value={p._id} className="bg-zinc-950">
                    {p.title || 'Untitled Draft'}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleRunAudit}
                disabled={running || !selectedPaperId}
                className="px-3.5 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
              >
                {running ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                <span>{running ? 'Scanning...' : 'Run Check'}</span>
              </button>
            </div>
          )
        }
      />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select a research project to inspect similarity scores and run semantic plagiarism scans on generated drafts.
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

            {loading ? (
              <div className="py-24 flex flex-col items-center justify-center gap-3 text-zinc-400 text-xs">
                <RefreshCw className="w-6 h-6 animate-spin text-indigo-400" />
                <span>Evaluating originality metrics...</span>
              </div>
            ) : !selectedReport ? (
              <div className="py-20 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/40 text-center space-y-3">
                <Shield className="w-10 h-10 text-zinc-600 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">No Plagiarism Reports Generated Yet</h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto">
                  {papers.length > 0
                    ? 'Select a saved draft in the header above and click Run Check to analyze sentence originality.'
                    : 'Generate a manuscript in Paper Studio or your Project Workspace first, then run an originality check.'}
                </p>
                {activeProject && (
                  <Link
                    href={`/projects/${activeProject._id}?tab=plagiarism`}
                    className="inline-flex items-center gap-1.5 px-4 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-200 transition-colors"
                  >
                    <span>Open Plagiarism Tab in Workspace</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </Link>
                )}
              </div>
            ) : (
              <div className="space-y-6">
                {reports.length > 1 && (
                  <div className="flex flex-wrap items-center gap-2">
                    {reports.map((rep, idx) => (
                      <button
                        key={rep._id || idx}
                        type="button"
                        onClick={() => setSelectedReport(rep)}
                        className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-colors ${
                          selectedReport?._id === rep._id
                            ? 'bg-indigo-500/15 border-indigo-500/35 text-indigo-300'
                            : 'bg-zinc-950 border-zinc-800 text-zinc-400 hover:text-zinc-200'
                        }`}
                      >
                        Audit #{reports.length - idx} · {Math.round(rep.overallScore ?? rep.similarityPercentage ?? 0)}%
                      </button>
                    ))}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                  <div className="p-6 rounded-2xl border border-zinc-800 bg-zinc-950/80 space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold text-zinc-400">
                      <span>Unattributed Plagiarism (Engine B)</span>
                      <CheckCircle className="w-4 h-4 text-emerald-400" />
                    </div>
                    <p
                      className={`text-4xl font-bold ${
                        overall < 15 ? 'text-emerald-400' : overall < 35 ? 'text-amber-400' : 'text-red-400'
                      }`}
                    >
                      {selectedReport.plagiarismAnalysis?.unattributed_plagiarism_pct ?? overall}%
                    </p>
                    <div className="w-full h-2 rounded-full bg-zinc-900 overflow-hidden">
                      <div
                        className={`h-full rounded-full ${
                          overall < 15 ? 'bg-emerald-500' : overall < 35 ? 'bg-amber-500' : 'bg-red-500'
                        }`}
                        style={{ width: `${Math.min(100, Math.max(4, overall))}%` }}
                      />
                    </div>
                    <p className="text-[11px] text-zinc-500">
                      Exact: {selectedReport.plagiarismAnalysis?.exact_match_pct ?? selectedReport.exactMatchScore ?? 0}% · Paraphrase: {selectedReport.plagiarismAnalysis?.paraphrase_match_pct ?? selectedReport.semanticScore ?? 0}% · Quoted excl.: {selectedReport.plagiarismAnalysis?.properly_quoted_pct ?? 0}%
                    </p>
                  </div>

                  <div className="p-6 rounded-2xl border border-cyan-500/20 bg-zinc-950/80 space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold text-zinc-400">
                      <span>AI Writing Indicator (Engine A)</span>
                      <ShieldAlert className="w-4 h-4 text-cyan-400" />
                    </div>
                    {selectedReport.aiAnalysis?.abstained ? (
                      <>
                        <p className="text-xl font-bold text-amber-300 tracking-tight">Abstained</p>
                        <p className="text-[11px] text-zinc-400 leading-relaxed">
                          {selectedReport.aiAnalysis.abstention_reason}
                        </p>
                      </>
                    ) : (
                      <>
                        <p className="text-4xl font-bold text-cyan-400">
                          {selectedReport.aiAnalysis?.ai_text_coverage_pct ?? selectedReport.aiDetection?.aiProbability ?? 0}%
                        </p>
                        <p className="text-[11px] text-zinc-400">
                          {selectedReport.aiAnalysis?.classification || `Probabilistic AI coverage (${selectedReport.aiDetection?.confidence || 'Medium'})`}
                        </p>
                      </>
                    )}
                  </div>

                  <div className="p-6 rounded-2xl border border-zinc-800 bg-zinc-950/80 space-y-3">
                    <div className="flex items-center justify-between text-xs font-semibold text-zinc-400">
                      <span>Risk & Technical Scope</span>
                      <AlertTriangle className="w-4 h-4 text-amber-400" />
                    </div>
                    <p className="text-2xl font-bold text-zinc-100 tracking-tight">
                      {selectedReport.severityLevel
                        ? String(selectedReport.severityLevel).replace(/_/g, ' ').toUpperCase()
                        : `${risk}%`}
                    </p>
                    <p className="text-xs text-zinc-400">
                      Originality Rating: <span className="text-emerald-300 font-semibold">{Math.max(0, 100 - overall)}%</span> · Sentences: {selectedReport.technicalSummary?.sentences_analyzed ?? selectedReport.totalSentencesAnalyzed ?? matchesList.length}
                    </p>
                  </div>
                </div>

                <div className="p-6 rounded-2xl border border-zinc-800 bg-zinc-950/80 space-y-4">
                  <div className="flex items-center justify-between border-b border-zinc-800 pb-3">
                    <h3 className="text-sm font-semibold text-zinc-100">Matched Text & Source Attributions</h3>
                    <span className="text-[11px] text-zinc-500">{matchesList.length} segments</span>
                  </div>

                  {matchesList.length === 0 ? (
                    <div className="py-10 text-center text-xs text-emerald-400 bg-emerald-950/10 border border-emerald-900/30 rounded-xl">
                      No exact or high-similarity corpus overlaps were flagged in this manuscript.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {matchesList.map((m: any, idx: number) => (
                        <div
                          key={idx}
                          className="p-4 rounded-xl border border-zinc-800 bg-zinc-900/50 space-y-2 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2 border-b border-zinc-800 pb-2">
                            <span className="text-zinc-300 font-semibold truncate">{m.source || 'Indexed Paper'}</span>
                            <span className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/25 text-amber-300 text-[10px] font-semibold shrink-0">
                              {m.similarity}% match
                            </span>
                          </div>
                          <p className="text-zinc-400 italic leading-relaxed">
                            "{m.sentence}"
                          </p>
                        </div>
                      ))}
                    </div>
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
