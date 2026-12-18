'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import {
  Bookmark,
  Check,
  Copy,
  FolderPlus,
  Loader2,
  Plus,
  Search,
  Sparkles,
  X,
} from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';
import CitationCard, {
  CitationItem,
  CitationStyleKey,
  getFormattedCitationText,
  stripMarkdownItalics,
} from '../../components/CitationCard';

const API_URL = getApiUrl();
const STYLES: CitationStyleKey[] = ['apa', 'ieee', 'mla', 'chicago', 'harvard'];

export default function CitationsPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [citations, setCitations] = useState<CitationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeStyle, setActiveStyle] = useState<CitationStyleKey>('apa');
  const [searchQuery, setSearchQuery] = useState('');
  const [copiedAll, setCopiedAll] = useState(false);

  // Add Citation Form State
  const [showAddForm, setShowAddForm] = useState(false);
  const [adding, setAdding] = useState(false);
  const [formError, setFormError] = useState('');
  const [newDoi, setNewDoi] = useState('');
  const [newTitle, setNewTitle] = useState('');
  const [newAuthors, setNewAuthors] = useState('');
  const [newJournal, setNewJournal] = useState('');
  const [newYear, setNewYear] = useState<number>(new Date().getFullYear());
  const [newPublishDate, setNewPublishDate] = useState('');
  const [newUrl, setNewUrl] = useState('');

  // Edit Citation State
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editAuthors, setEditAuthors] = useState('');
  const [editJournal, setEditJournal] = useState('');
  const [editYear, setEditYear] = useState<number>(2024);
  const [editPublishDate, setEditPublishDate] = useState('');
  const [editUrl, setEditUrl] = useState('');
  const [editDoi, setEditDoi] = useState('');
  const [editVolume, setEditVolume] = useState('');
  const [editIssue, setEditIssue] = useState('');
  const [editPages, setEditPages] = useState('');
  const [editText, setEditText] = useState('');

  // Generate with AI (Academic Search) State
  const [showAiPanel, setShowAiPanel] = useState(false);
  const [aiQuery, setAiQuery] = useState('');
  const [aiLoading, setAiLoading] = useState(false);
  const [aiResults, setAiResults] = useState<any[]>([]);
  const [aiError, setAiError] = useState('');
  const [addingAiIdx, setAddingAiIdx] = useState<number | null>(null);

  const fetchCitations = useCallback(async () => {
    if (!activeProject?._id) {
      if (!storeLoading) setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await axios.get(`${API_URL}/api/citations?projectId=${activeProject._id}`);
      setCitations(Array.isArray(res.data) ? res.data : []);
    } catch (err: any) {
      setError(err.response?.data?.message || 'Unable to load project citations.');
      setCitations([]);
    } finally {
      setLoading(false);
    }
  }, [activeProject?._id, storeLoading]);

  useEffect(() => {
    fetchCitations();
  }, [fetchCitations]);

  const filteredCitations = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return citations;
    return citations.filter((c) =>
      [c.key, c.title, c.journal, c.publisher, c.doi, ...(c.authors || [])]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
        .includes(q)
    );
  }, [citations, searchQuery]);

  const handleCopyAll = async () => {
    const text = filteredCitations
      .map((c) => `[${c.key}] ${stripMarkdownItalics(getFormattedCitationText(c, activeStyle))}`)
      .join('\n\n');
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedAll(true);
      setTimeout(() => setCopiedAll(false), 2000);
    } catch {
      // Ignore clipboard error
    }
  };

  const handleGenerateWithAi = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = (aiQuery || activeProject?.title || '').trim();
    if (!q) {
      setAiError('Enter a research topic or paper title to find real citations.');
      return;
    }
    setAiLoading(true);
    setAiError('');
    setAiResults([]);
    try {
      const res = await axios.get(`${API_URL}/api/citations/search`, {
        params: { q, limit: 6 },
      });
      const items = Array.isArray(res.data) ? res.data : res.data?.papers || [];
      setAiResults(items);
      if (items.length === 0) {
        setAiError('No verified academic papers found for that query. Try broader keywords.');
      }
    } catch (err: any) {
      setAiError(err.response?.data?.message || 'Failed to search verified academic papers.');
    } finally {
      setAiLoading(false);
    }
  };

  const handleAddAiResult = async (paper: any, idx: number) => {
    if (!activeProject?._id) return;
    setAddingAiIdx(idx);
    try {
      await axios.post(`${API_URL}/api/citations`, {
        projectId: activeProject._id,
        title: paper.title,
        authors: Array.isArray(paper.authors)
          ? paper.authors.map((a: any) => (typeof a === 'string' ? a : a.name)).filter(Boolean)
          : undefined,
        journal: paper.venue || paper.journal || undefined,
        year: paper.year || new Date().getFullYear(),
        doi: paper.doi || undefined,
        url: paper.url || undefined,
      });
      setAiResults((prev) => prev.filter((_, i) => i !== idx));
      await fetchCitations();
    } catch (err: any) {
      setAiError(err.response?.data?.message || 'Failed to add citation.');
    } finally {
      setAddingAiIdx(null);
    }
  };

  const handleAddCitation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeProject?._id) return;
    if (!newDoi.trim() && !newTitle.trim()) {
      setFormError('Enter either a DOI or a Paper Title to save a reference.');
      return;
    }
    setAdding(true);
    setFormError('');
    try {
      const authorsArray = newAuthors
        .split(',')
        .map((a) => a.trim())
        .filter(Boolean);
      await axios.post(`${API_URL}/api/citations`, {
        projectId: activeProject._id,
        doi: newDoi.trim() || undefined,
        title: newTitle.trim() || undefined,
        authors: authorsArray.length ? authorsArray : undefined,
        journal: newJournal.trim() || undefined,
        year: newYear || new Date().getFullYear(),
        publishDate: newPublishDate.trim() || undefined,
        url: newUrl.trim() || undefined,
      });
      setNewDoi('');
      setNewTitle('');
      setNewAuthors('');
      setNewJournal('');
      setNewPublishDate('');
      setNewUrl('');
      setShowAddForm(false);
      await fetchCitations();
    } catch (err: any) {
      setFormError(err.response?.data?.message || 'Failed to save citation.');
    } finally {
      setAdding(false);
    }
  };

  const startEdit = (item: CitationItem) => {
    setEditingId(item._id);
    setEditTitle(item.title || '');
    setEditAuthors((item.authors || []).join(', '));
    setEditJournal(item.journal || '');
    setEditYear(item.year || 2024);
    setEditPublishDate(item.publishDate || '');
    setEditUrl(item.url || '');
    setEditDoi(item.doi || '');
    setEditVolume(item.volume || '');
    setEditIssue(item.issue || '');
    setEditPages(item.pages || '');
    setEditText(item.styles?.apa || item.apa || '');
  };

  const handleUpdate = async (citationId: string) => {
    try {
      await axios.put(`${API_URL}/api/citations/${citationId}`, {
        title: editTitle,
        authors: editAuthors
          .split(',')
          .map((a) => a.trim())
          .filter(Boolean),
        journal: editJournal,
        year: editYear,
        publishDate: editPublishDate,
        url: editUrl,
        doi: editDoi,
        volume: editVolume,
        issue: editIssue,
        pages: editPages,
        apa: editText,
      });
      setEditingId(null);
      await fetchCitations();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to update citation.');
    }
  };

  const handleDelete = async (citationId: string) => {
    try {
      await axios.delete(`${API_URL}/api/citations/${citationId}`);
      await fetchCitations();
    } catch (err: any) {
      setError(err.response?.data?.message || 'Failed to delete citation.');
    }
  };

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Citation & Bibliography Studio"
        subtitle="Formatted academic reference cards across APA, IEEE, MLA, Chicago, and Harvard styles"
        badgeText={`${citations.length} Refs`}
        icon={<Bookmark className="w-5 h-5 text-indigo-400" />}
        actions={
          activeProject && (
            <button
              type="button"
              onClick={() => {
                setFormError('');
                setShowAddForm((v) => !v);
              }}
              className="px-3.5 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
            >
              {showAddForm ? <X className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
              <span>{showAddForm ? 'Close Form' : 'Add Citation'}</span>
            </button>
          )
        }
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Create or select a research project on your dashboard to organize verified bibliography cards and export citations.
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
            {/* Style Controls + Search + Copy All Bar */}
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 p-4 rounded-2xl border border-zinc-800 bg-zinc-950/75">
              <div className="flex flex-wrap items-center gap-1.5 bg-zinc-900 border border-zinc-800 p-1 rounded-xl w-fit">
                {STYLES.map((style) => (
                  <button
                    key={style}
                    type="button"
                    onClick={() => setActiveStyle(style)}
                    className={`px-3 h-8 rounded-lg text-xs font-semibold uppercase tracking-wide transition-colors ${
                      activeStyle === style
                        ? 'bg-indigo-600 text-white shadow-sm'
                        : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/70'
                    }`}
                  >
                    {style}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <div className="relative flex-1 sm:flex-initial min-w-[240px]">
                  <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search title, author, journal, DOI..."
                    className="w-full h-9 pl-8 pr-8 rounded-xl bg-zinc-900 border border-zinc-800 text-xs text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-zinc-300"
                      aria-label="Clear search"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {filteredCitations.length > 0 && (
                  <button
                    type="button"
                    onClick={handleCopyAll}
                    className={`px-3.5 h-9 rounded-xl border text-xs font-semibold flex items-center gap-1.5 transition-colors ${
                      copiedAll
                        ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
                        : 'bg-zinc-900 hover:bg-zinc-800 border-zinc-800 text-zinc-200'
                    }`}
                  >
                    {copiedAll ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copiedAll ? 'Copied All' : `Copy All (${filteredCitations.length})`}</span>
                  </button>
                )}

                <button
                  type="button"
                  onClick={() => {
                    setShowAiPanel((v) => !v);
                    if (!aiQuery && activeProject?.title) setAiQuery(activeProject.title);
                  }}
                  className="px-3.5 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors shadow-sm shadow-indigo-500/20"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Generate with AI</span>
                </button>
              </div>
            </div>

            {showAiPanel && (
              <div className="p-4 rounded-2xl border border-indigo-500/30 bg-zinc-950/90 space-y-3 shadow-xl shadow-black/30">
                <div className="flex items-center justify-between border-b border-zinc-800 pb-2.5">
                  <div>
                    <h3 className="text-sm font-semibold text-zinc-100 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                      Generate Verified Citations with AI
                    </h3>
                    <p className="text-[11px] text-zinc-500">
                      Searches real academic databases for original, verified papers (no hallucinated references).
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setShowAiPanel(false)}
                    className="text-zinc-500 hover:text-zinc-300 p-1"
                    aria-label="Close AI panel"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <form onSubmit={handleGenerateWithAi} className="flex gap-2">
                  <input
                    type="text"
                    value={aiQuery}
                    onChange={(e) => setAiQuery(e.target.value)}
                    placeholder="Enter topic, keywords, or paper title..."
                    className="flex-1 h-9 px-3 rounded-xl bg-zinc-900 border border-zinc-800 text-xs text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
                  />
                  <button
                    type="submit"
                    disabled={aiLoading}
                    className="px-4 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
                  >
                    {aiLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                    <span>{aiLoading ? 'Searching...' : 'Find Papers'}</span>
                  </button>
                </form>

                {aiError && (
                  <p className="text-xs text-amber-400">{aiError}</p>
                )}

                {aiResults.length > 0 && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 pt-1">
                    {aiResults.map((paper, idx) => (
                      <div
                        key={paper.paperId || paper.doi || idx}
                        className="p-3 rounded-xl border border-zinc-800 bg-zinc-900/60 flex items-start justify-between gap-3"
                      >
                        <div className="min-w-0 space-y-1">
                          <h4 className="text-xs font-semibold text-zinc-100 line-clamp-2">{paper.title}</h4>
                          <p className="text-[11px] text-zinc-400 truncate">
                            {Array.isArray(paper.authors)
                              ? paper.authors.map((a: any) => (typeof a === 'string' ? a : a.name)).join(', ')
                              : 'Authors not listed'}
                          </p>
                          <p className="text-[10px] text-zinc-500 font-mono">
                            {[paper.venue || paper.journal, paper.year].filter(Boolean).join(' • ')}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleAddAiResult(paper, idx)}
                          disabled={addingAiIdx === idx}
                          className="px-2.5 h-7 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300 text-[11px] font-semibold flex items-center gap-1 shrink-0 transition-colors"
                        >
                          {addingAiIdx === idx ? (
                            <Loader2 className="w-3 h-3 animate-spin" />
                          ) : (
                            <Plus className="w-3 h-3" />
                          )}
                          <span>Add</span>
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {error && (
              <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/25 text-red-300 text-xs">
                {error}
              </div>
            )}

            {/* Add Citation Form */}
            {showAddForm && (
              <form
                onSubmit={handleAddCitation}
                className="p-5 rounded-2xl border border-indigo-500/30 bg-zinc-950/90 space-y-4 shadow-xl shadow-black/30"
              >
                <div className="flex items-center justify-between border-b border-zinc-800 pb-3">
                  <div>
                    <h3 className="text-sm font-semibold text-zinc-100">Add Reference to Bibliography</h3>
                    <p className="text-[11px] text-zinc-500">
                      Supply a DOI for automatic CrossRef metadata lookup or fill in fields manually.
                    </p>
                  </div>
                </div>

                {formError && (
                  <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/25 text-red-400 text-xs">
                    {formError}
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">DOI (Optional)</label>
                    <input
                      type="text"
                      placeholder="e.g. 10.1145/3581641.3584077"
                      value={newDoi}
                      onChange={(e) => setNewDoi(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1 md:col-span-2">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Paper Title</label>
                    <input
                      type="text"
                      placeholder="Full paper title"
                      value={newTitle}
                      onChange={(e) => setNewTitle(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
                  <div className="space-y-1 md:col-span-2">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Authors (comma separated)</label>
                    <input
                      type="text"
                      placeholder="Vaswani A., Shazeer N."
                      value={newAuthors}
                      onChange={(e) => setNewAuthors(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Journal / Conference</label>
                    <input
                      type="text"
                      placeholder="NeurIPS / IEEE"
                      value={newJournal}
                      onChange={(e) => setNewJournal(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Year</label>
                    <input
                      type="number"
                      value={newYear}
                      onChange={(e) => setNewYear(parseInt(e.target.value) || new Date().getFullYear())}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Published Date</label>
                    <input
                      type="text"
                      placeholder="e.g. June 2024"
                      value={newPublishDate}
                      onChange={(e) => setNewPublishDate(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="space-y-1">
                    <label className="text-[10px] text-zinc-400 font-semibold uppercase">Paper URL</label>
                    <input
                      type="url"
                      placeholder="https://arxiv.org/abs/..."
                      value={newUrl}
                      onChange={(e) => setNewUrl(e.target.value)}
                      className="w-full h-9 px-3 bg-zinc-900 border border-zinc-800 rounded-xl text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                </div>

                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowAddForm(false)}
                    className="px-3.5 h-8 rounded-lg bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={adding}
                    className="px-4 h-8 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white flex items-center gap-1.5"
                  >
                    {adding && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    <span>{adding ? 'Saving...' : 'Save Reference'}</span>
                  </button>
                </div>
              </form>
            )}

            {/* Content Area */}
            {loading ? (
              <div className="py-24 flex flex-col items-center justify-center gap-3 text-zinc-400 text-xs">
                <Loader2 className="w-6 h-6 animate-spin text-indigo-400" />
                <span>Compiling citation cards...</span>
              </div>
            ) : filteredCitations.length === 0 ? (
              <div className="py-20 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/40 text-center space-y-2.5">
                <Bookmark className="w-9 h-9 text-zinc-600 mx-auto" />
                <h3 className="text-sm font-semibold text-zinc-200">
                  {searchQuery ? 'No matching citations' : 'No Citations Yet'}
                </h3>
                <p className="text-xs text-zinc-500 max-w-md mx-auto leading-relaxed">
                  {searchQuery
                    ? `No bibliography entries matched "${searchQuery}".`
                    : 'Run the Multi-Agent paper generator in your project workspace or click Add Citation above to build your library.'}
                </p>
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
                {filteredCitations.map((c) =>
                  editingId === c._id ? (
                    <div key={c._id} className="p-5 rounded-2xl border border-indigo-500/40 bg-zinc-950/90 space-y-3">
                      <div className="flex items-center justify-between border-b border-zinc-800 pb-2">
                        <span className="px-2.5 py-0.5 rounded bg-indigo-500/15 text-indigo-300 font-mono text-[11px] font-semibold">
                          Editing [{c.key}]
                        </span>
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="text-zinc-400 hover:text-white"
                        >
                          <X className="w-4 h-4" />
                        </button>
                      </div>

                      <input
                        type="text"
                        placeholder="Title"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        className="w-full h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                      />
                      <input
                        type="text"
                        placeholder="Authors (comma separated)"
                        value={editAuthors}
                        onChange={(e) => setEditAuthors(e.target.value)}
                        className="w-full h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                      />
                      <div className="grid grid-cols-3 gap-2.5">
                        <input
                          type="text"
                          placeholder="Journal"
                          value={editJournal}
                          onChange={(e) => setEditJournal(e.target.value)}
                          className="col-span-2 h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <input
                          type="number"
                          placeholder="Year"
                          value={editYear}
                          onChange={(e) => setEditYear(parseInt(e.target.value) || 2024)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                      </div>
                      <div className="grid grid-cols-4 gap-2">
                        <input
                          type="text"
                          placeholder="Vol"
                          value={editVolume}
                          onChange={(e) => setEditVolume(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <input
                          type="text"
                          placeholder="Issue"
                          value={editIssue}
                          onChange={(e) => setEditIssue(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <input
                          type="text"
                          placeholder="Pages"
                          value={editPages}
                          onChange={(e) => setEditPages(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <input
                          type="text"
                          placeholder="DOI"
                          value={editDoi}
                          onChange={(e) => setEditDoi(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                      </div>
                      <div className="grid grid-cols-2 gap-2.5">
                        <input
                          type="text"
                          placeholder="Publish Date"
                          value={editPublishDate}
                          onChange={(e) => setEditPublishDate(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                        <input
                          type="text"
                          placeholder="Paper URL"
                          value={editUrl}
                          onChange={(e) => setEditUrl(e.target.value)}
                          className="h-8 px-2.5 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 focus:outline-none focus:border-indigo-500"
                        />
                      </div>
                      <textarea
                        rows={2}
                        placeholder="Custom APA override"
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        className="w-full p-2 bg-zinc-900 border border-zinc-800 rounded-lg text-xs text-zinc-200 font-serif focus:outline-none focus:border-indigo-500"
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setEditingId(null)}
                          className="px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-semibold text-zinc-300"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => handleUpdate(c._id)}
                          className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
                        >
                          Save
                        </button>
                      </div>
                    </div>
                  ) : (
                    <CitationCard
                      key={c._id}
                      citation={c}
                      activeStyle={activeStyle}
                      onEdit={startEdit}
                      onDelete={handleDelete}
                    />
                  )
                )}
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}
