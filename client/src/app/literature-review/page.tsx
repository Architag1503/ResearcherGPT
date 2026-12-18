'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import axios from 'axios';
import { BookOpen, FolderPlus } from 'lucide-react';
import { useProjectStore } from '../../store/projectStore';
import { getApiUrl } from '../../utils/apiUrl';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';
import LiteratureMatrixView, { MatrixRow } from '../../components/LiteratureMatrixView';

const API_URL = getApiUrl();

const DEFAULT_COLUMNS = [
  'Title',
  'Authors',
  'Year',
  'Accuracy',
  'Method/Models',
  'Dataset',
  'Strengths',
  'Weaknesses',
];

export default function LiteratureReviewPage() {
  const { activeProject, loading: storeLoading } = useProjectStore();
  const [columns, setColumns] = useState<string[]>(DEFAULT_COLUMNS);
  const [rows, setRows] = useState<MatrixRow[]>([]);
  const [reviews, setReviews] = useState<MatrixRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const fetchLiterature = useCallback(
    async (refresh = false) => {
      if (!activeProject?._id) {
        if (!storeLoading) setLoading(false);
        return;
      }
      if (refresh) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      setError('');
      try {
        const res = await axios.get(
          `${API_URL}/api/comparison/matrix?projectId=${activeProject._id}${refresh ? '&refresh=true' : ''}`
        );
        const data = res.data || {};
        setColumns(
          Array.isArray(data.columns) && data.columns.length > 0 ? data.columns : DEFAULT_COLUMNS
        );
        setRows(Array.isArray(data.rows) ? data.rows : []);
        setReviews(Array.isArray(data.reviews) ? data.reviews : []);
      } catch (err: any) {
        setError(err.response?.data?.message || 'Failed to synthesize literature matrix.');
        setRows([]);
        setReviews([]);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [activeProject?._id, storeLoading]
  );

  useEffect(() => {
    fetchLiterature(false);
  }, [fetchLiterature]);

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Literature & Matrix Synthesis"
        subtitle="AI-compiled systematic review cards and comparative research matrix across project studies"
        badgeText={rows.length > 0 ? `${rows.length} Studies` : undefined}
        icon={<BookOpen className="w-5 h-5 text-indigo-400" />}
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {!activeProject && !storeLoading ? (
          <div className="py-24 px-6 rounded-2xl border border-dashed border-zinc-800 bg-zinc-950/60 text-center space-y-3">
            <FolderPlus className="w-10 h-10 text-zinc-600 mx-auto" />
            <h2 className="text-base font-semibold text-zinc-200">No Research Project Selected</h2>
            <p className="text-xs text-zinc-500 max-w-md mx-auto">
              Select or create a project from the dashboard to view its synthesized literature review and methodology matrix.
            </p>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 px-4 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white transition-colors"
            >
              Go to Dashboard
            </Link>
          </div>
        ) : (
          <LiteratureMatrixView
            columns={columns}
            rows={rows}
            reviews={reviews}
            loading={loading}
            refreshing={refreshing}
            error={error}
            onRefresh={() => fetchLiterature(true)}
            defaultMode="split"
            emptyMessage="No literature synthesis data found yet. Upload research PDFs or execute the Multi-Agent generator inside your project workspace, then click Re-synthesize."
          />
        )}
      </main>
    </div>
  );
}
