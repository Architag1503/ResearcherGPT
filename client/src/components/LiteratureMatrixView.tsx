'use client';

import React, { useMemo, useState } from 'react';
import {
  BookOpen,
  Download,
  FileSpreadsheet,
  LayoutGrid,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Table as TableIcon,
  X,
} from 'lucide-react';

export interface MatrixRow {
  Title?: string;
  title?: string;
  Authors?: string | string[];
  authors?: string | string[];
  Year?: string | number;
  year?: string | number;
  Accuracy?: string;
  accuracy?: string;
  'Method/Models'?: string;
  'method/models'?: string;
  method?: string;
  models?: string;
  Dataset?: string;
  dataset?: string;
  Strengths?: string;
  strengths?: string;
  Weaknesses?: string;
  weaknesses?: string;
  Results?: string;
  results?: string;
  Limitation?: string;
  limitation?: string;
  Abstract?: string;
  abstract?: string;
  [key: string]: unknown;
}

interface LiteratureMatrixViewProps {
  columns: string[];
  rows: MatrixRow[];
  reviews?: MatrixRow[];
  loading?: boolean;
  refreshing?: boolean;
  error?: string;
  onRefresh?: () => void;
  defaultMode?: 'split' | 'matrix' | 'cards';
  emptyMessage?: string;
}

function normalizeText(value: unknown, fallback = 'N/A'): string {
  if (value === null || value === undefined) return fallback;
  if (Array.isArray(value)) {
    const joined = value.map((v) => String(v || '').trim()).filter(Boolean).join(', ');
    return joined || fallback;
  }
  const str = String(value).trim();
  return str || fallback;
}

function getRowField(row: MatrixRow, key: string): string {
  const k = key.toLowerCase();
  if (k === 'title') return normalizeText(row.Title ?? row.title, 'Untitled Paper');
  if (k === 'authors') return normalizeText(row.Authors ?? row.authors, 'Researcher Consortium');
  if (k === 'year') return normalizeText(row.Year ?? row.year, 'N/A');
  if (k === 'accuracy' || k === 'results') {
    return normalizeText(row.Accuracy ?? row.accuracy ?? row.Results ?? row.results, 'Reported in study');
  }
  if (k.includes('method') || k.includes('model')) {
    return normalizeText(row['Method/Models'] ?? row['method/models'] ?? row.method ?? row.models, 'Analytical methodology');
  }
  if (k === 'dataset') return normalizeText(row.Dataset ?? row.dataset, 'Evaluation corpus');
  if (k === 'strengths') return normalizeText(row.Strengths ?? row.strengths, 'Structured empirical design');
  if (k.includes('weakness') || k.includes('limitation')) {
    return normalizeText(row.Weaknesses ?? row.weaknesses ?? row.Limitation ?? row.limitation, 'Scope constrained to evaluated cohort');
  }
  return normalizeText(row[key] ?? row[k], 'N/A');
}

function exportCsv(columns: string[], rows: MatrixRow[], filename = 'literature-matrix.csv') {
  const escapeCsv = (val: string) => `"${val.replace(/"/g, '""')}"`;
  const header = columns.map(escapeCsv).join(',');
  const lines = rows.map((row) =>
    columns.map((col) => escapeCsv(getRowField(row, col))).join(',')
  );
  const blob = new Blob([[header, ...lines].join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function LiteratureMatrixView({
  columns,
  rows,
  reviews,
  loading = false,
  refreshing = false,
  error = '',
  onRefresh,
  defaultMode = 'split',
  emptyMessage = 'No literature review or comparison matrix data yet. Upload papers or run the Multi-Agent generator to synthesize structured rows.',
}: LiteratureMatrixViewProps) {
  const [viewMode, setViewMode] = useState<'split' | 'matrix' | 'cards'>(defaultMode);
  const [searchQuery, setSearchQuery] = useState('');

  const safeColumns = useMemo(
    () =>
      Array.isArray(columns) && columns.length > 0
        ? columns
        : ['Title', 'Authors', 'Year', 'Accuracy', 'Method/Models', 'Dataset', 'Strengths', 'Weaknesses'],
    [columns]
  );

  const safeRows = useMemo(() => (Array.isArray(rows) ? rows : []), [rows]);
  const safeReviews = useMemo(
    () => (Array.isArray(reviews) && reviews.length > 0 ? reviews : safeRows),
    [reviews, safeRows]
  );

  const filterList = (items: MatrixRow[]) => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return items;
    return items.filter((row) =>
      [
        getRowField(row, 'Title'),
        getRowField(row, 'Authors'),
        getRowField(row, 'Method/Models'),
        getRowField(row, 'Dataset'),
        getRowField(row, 'Accuracy'),
        getRowField(row, 'Strengths'),
        getRowField(row, 'Weaknesses'),
      ]
        .join(' ')
        .toLowerCase()
        .includes(q)
    );
  };

  const filteredRows = useMemo(() => filterList(safeRows), [safeRows, searchQuery]);
  const filteredReviews = useMemo(() => filterList(safeReviews), [safeReviews, searchQuery]);

  const uniqueDatasets = useMemo(() => {
    const s = new Set<string>();
    safeRows.forEach((r) => {
      const ds = getRowField(r, 'Dataset');
      if (ds && ds !== 'N/A' && ds !== 'Evaluation corpus') s.add(ds);
    });
    return s.size;
  }, [safeRows]);

  const uniqueMethods = useMemo(() => {
    const s = new Set<string>();
    safeRows.forEach((r) => {
      const m = getRowField(r, 'Method/Models');
      if (m && m !== 'N/A' && m !== 'Analytical methodology') s.add(m);
    });
    return s.size;
  }, [safeRows]);

  return (
    <div className="space-y-6">
      {/* Toolbar: Metrics + View Switcher + Search + Refresh + CSV Export */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 p-4 rounded-2xl border border-zinc-800 bg-zinc-950/70">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="px-3 py-1.5 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center gap-2">
            <BookOpen className="w-3.5 h-3.5 text-indigo-400" />
            <span className="text-xs font-semibold text-zinc-200">{safeRows.length}</span>
            <span className="text-[11px] text-zinc-500">Studies</span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center gap-2">
            <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
            <span className="text-xs font-semibold text-zinc-200">{uniqueMethods}</span>
            <span className="text-[11px] text-zinc-500">Methods</span>
          </div>
          <div className="px-3 py-1.5 rounded-xl bg-zinc-900 border border-zinc-800 flex items-center gap-2">
            <FileSpreadsheet className="w-3.5 h-3.5 text-emerald-400" />
            <span className="text-xs font-semibold text-zinc-200">{uniqueDatasets}</span>
            <span className="text-[11px] text-zinc-500">Datasets</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Search Input */}
          <div className="relative flex-1 sm:flex-initial min-w-[210px]">
            <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search title, model, dataset..."
              className="w-full h-9 pl-8 pr-7 rounded-xl bg-zinc-900 border border-zinc-800 text-xs text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-indigo-500"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-500 hover:text-zinc-300"
                aria-label="Clear search"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>

          {/* View Mode Segmented Control */}
          <div className="flex items-center bg-zinc-900 border border-zinc-800 p-0.5 rounded-xl">
            <button
              type="button"
              onClick={() => setViewMode('split')}
              className={`px-2.5 h-8 rounded-lg text-[11px] font-semibold flex items-center gap-1 transition-colors ${
                viewMode === 'split' ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <Sparkles className="w-3 h-3" /> Combined
            </button>
            <button
              type="button"
              onClick={() => setViewMode('matrix')}
              className={`px-2.5 h-8 rounded-lg text-[11px] font-semibold flex items-center gap-1 transition-colors ${
                viewMode === 'matrix' ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <TableIcon className="w-3 h-3" /> Matrix
            </button>
            <button
              type="button"
              onClick={() => setViewMode('cards')}
              className={`px-2.5 h-8 rounded-lg text-[11px] font-semibold flex items-center gap-1 transition-colors ${
                viewMode === 'cards' ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              <LayoutGrid className="w-3 h-3" /> Cards
            </button>
          </div>

          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing || loading}
              className="px-3 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-200 flex items-center gap-1.5 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin text-indigo-400' : ''}`} />
              <span>{refreshing ? 'Synthesizing...' : 'Re-synthesize'}</span>
            </button>
          )}

          {filteredRows.length > 0 && (
            <button
              type="button"
              onClick={() => exportCsv(safeColumns, filteredRows)}
              className="px-3 h-9 rounded-xl bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/25 text-emerald-300 text-xs font-semibold flex items-center gap-1.5 transition-colors"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Export CSV</span>
            </button>
          )}
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-500/10 border border-red-500/25 text-red-300 text-xs">
          {error}
        </div>
      )}

      {loading ? (
        <div className="py-20 rounded-2xl border border-zinc-800 bg-zinc-950/60 flex flex-col items-center justify-center gap-3 text-zinc-400 text-xs">
          <Loader2 className="w-6 h-6 animate-spin text-indigo-400" />
          <span>Loading literature matrix and synthesis cards...</span>
        </div>
      ) : filteredRows.length === 0 && filteredReviews.length === 0 ? (
        <div className="py-20 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/40 text-center space-y-2.5">
          <TableIcon className="w-9 h-9 text-zinc-600 mx-auto" />
          <h4 className="text-sm font-semibold text-zinc-200">
            {searchQuery ? 'No matching literature records' : 'No Literature Data Yet'}
          </h4>
          <p className="text-xs text-zinc-500 max-w-lg mx-auto leading-relaxed">
            {searchQuery
              ? `No studies matched "${searchQuery}". Try clearing your filter.`
              : emptyMessage}
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Quick Executive Summary Strip */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 rounded-xl border border-zinc-800/80 bg-zinc-950/80">
              <p className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Studies</p>
              <p className="text-lg font-bold text-zinc-100 mt-0.5">{filteredRows.length}</p>
            </div>
            <div className="p-3 rounded-xl border border-zinc-800/80 bg-zinc-950/80">
              <p className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Methods</p>
              <p className="text-lg font-bold text-indigo-300 mt-0.5">
                {new Set(filteredRows.map((r) => getRowField(r, 'Method/Models')).filter((v) => v !== 'N/A')).size}
              </p>
            </div>
            <div className="p-3 rounded-xl border border-zinc-800/80 bg-zinc-950/80">
              <p className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Datasets</p>
              <p className="text-lg font-bold text-cyan-300 mt-0.5">
                {new Set(filteredRows.map((r) => getRowField(r, 'Dataset')).filter((v) => v !== 'N/A')).size}
              </p>
            </div>
            <div className="p-3 rounded-xl border border-zinc-800/80 bg-zinc-950/80">
              <p className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">View Mode</p>
              <p className="text-sm font-semibold text-emerald-300 mt-1 capitalize">{viewMode}</p>
            </div>
          </div>
          {/* Matrix Table Section */}
          {(viewMode === 'split' || viewMode === 'matrix') && (
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-zinc-200 flex items-center gap-2">
                  <TableIcon className="w-4 h-4 text-indigo-400" />
                  Comparative Literature Matrix
                </h4>
                <span className="text-[11px] text-zinc-500">
                  Showing {filteredRows.length} {filteredRows.length === 1 ? 'study' : 'studies'}
                </span>
              </div>

              <div className="border border-zinc-800 rounded-2xl bg-zinc-950 overflow-hidden shadow-xl shadow-black/20">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs border-collapse min-w-[920px]">
                    <thead>
                      <tr className="bg-zinc-900/90 border-b border-zinc-800 text-zinc-400">
                        {safeColumns.map((col, idx) => (
                          <th key={idx} className="px-4 py-3.5 font-semibold whitespace-nowrap">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-800/80">
                      {filteredRows.map((row, rIdx) => (
                        <tr
                          key={rIdx}
                          className="hover:bg-zinc-900/50 transition-colors align-top text-zinc-300"
                        >
                          {safeColumns.map((col, cIdx) => {
                            const val = getRowField(row, col);
                            const colLower = col.toLowerCase();

                            if (colLower === 'title') {
                              return (
                                <td key={cIdx} className="px-4 py-3.5 font-semibold text-zinc-100 min-w-[210px] max-w-[260px]">
                                  {val}
                                </td>
                              );
                            }
                            if (colLower === 'accuracy' || colLower === 'results') {
                              return (
                                <td key={cIdx} className="px-4 py-3.5">
                                  <span className="inline-flex px-2.5 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 font-medium text-[11px]">
                                    {val}
                                  </span>
                                </td>
                              );
                            }
                            if (colLower.includes('method') || colLower.includes('model')) {
                              return (
                                <td key={cIdx} className="px-4 py-3.5">
                                  <span className="inline-flex px-2.5 py-0.5 rounded-md bg-indigo-500/10 border border-indigo-500/20 text-indigo-300 font-medium text-[11px]">
                                    {val}
                                  </span>
                                </td>
                              );
                            }
                            if (colLower === 'dataset') {
                              return (
                                <td key={cIdx} className="px-4 py-3.5 font-medium text-cyan-300">
                                  {val}
                                </td>
                              );
                            }
                            if (colLower === 'year') {
                              return (
                                <td key={cIdx} className="px-4 py-3.5 font-mono text-zinc-400 whitespace-nowrap">
                                  {val}
                                </td>
                              );
                            }
                            return (
                              <td key={cIdx} className="px-4 py-3.5 text-zinc-400 min-w-[150px] max-w-[240px] leading-relaxed">
                                {val}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          )}

          {/* Synthesis Cards Section */}
          {(viewMode === 'split' || viewMode === 'cards') && (
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h4 className="text-sm font-semibold text-zinc-200 flex items-center gap-2">
                  <LayoutGrid className="w-4 h-4 text-cyan-400" />
                  Structured Literature Breakdown Cards
                </h4>
                <span className="text-[11px] text-zinc-500">
                  {filteredReviews.length} annotated entries
                </span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                {filteredReviews.map((item, idx) => {
                  const title = getRowField(item, 'Title');
                  const authors = getRowField(item, 'Authors');
                  const year = getRowField(item, 'Year');
                  const accuracy = getRowField(item, 'Accuracy');
                  const method = getRowField(item, 'Method/Models');
                  const dataset = getRowField(item, 'Dataset');
                  const strengths = getRowField(item, 'Strengths');
                  const weaknesses = getRowField(item, 'Weaknesses');

                  return (
                    <article
                      key={idx}
                      className="p-5 rounded-2xl border border-zinc-800 bg-zinc-950/80 hover:border-zinc-700 transition-all flex flex-col justify-between gap-4 shadow-lg shadow-black/20"
                    >
                      <div className="space-y-3">
                        <div className="flex items-start justify-between gap-3 border-b border-zinc-800 pb-3">
                          <div className="space-y-1 min-w-0">
                            <h5 className="font-bold text-sm text-zinc-100 leading-snug">{title}</h5>
                            <p className="text-xs text-zinc-400">
                              {authors} {year !== 'N/A' ? `· ${year}` : ''}
                            </p>
                          </div>
                          <span className="px-2.5 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-[11px] font-semibold shrink-0">
                            {accuracy}
                          </span>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                          <div className="p-2.5 rounded-xl bg-zinc-900/60 border border-zinc-800/80">
                            <span className="block text-[10px] uppercase tracking-wider text-zinc-500 font-semibold mb-0.5">
                              Method & Models
                            </span>
                            <span className="text-xs font-medium text-indigo-300">{method}</span>
                          </div>
                          <div className="p-2.5 rounded-xl bg-zinc-900/60 border border-zinc-800/80">
                            <span className="block text-[10px] uppercase tracking-wider text-zinc-500 font-semibold mb-0.5">
                              Dataset / Corpus
                            </span>
                            <span className="text-xs font-medium text-cyan-300">{dataset}</span>
                          </div>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs leading-relaxed">
                          <div className="p-3 rounded-xl bg-emerald-950/15 border border-emerald-900/40">
                            <span className="block text-[10px] uppercase tracking-wider font-semibold text-emerald-400 mb-1">
                              Key Strengths
                            </span>
                            <p className="text-zinc-300">{strengths}</p>
                          </div>
                          <div className="p-3 rounded-xl bg-amber-950/15 border border-amber-900/40">
                            <span className="block text-[10px] uppercase tracking-wider font-semibold text-amber-400 mb-1">
                              Limitations
                            </span>
                            <p className="text-zinc-300">{weaknesses}</p>
                          </div>
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
