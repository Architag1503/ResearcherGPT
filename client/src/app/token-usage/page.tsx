'use client';

import React, { useState, useEffect, useCallback } from 'react';
import Link from 'next/link';
import { motion } from 'framer-motion';
import {
  Gauge,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Zap,
  Cpu,
  Key,
  Sparkles,
  RotateCcw,
  Pencil,
  Check,
  X,
  Activity,
  ShieldCheck,
  Clock,
} from 'lucide-react';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';
import {
  ApiProviderKey,
  ProviderTokenStats,
  TokenUsageResponse,
  fetchTokenUsage,
  updateInitialTokens,
  resetTokenUsage,
  syncLiveQuotas,
} from '../../utils/apiKeys';

const PROVIDER_THEME: Record<
  ApiProviderKey,
  { border: string; iconBg: string; iconText: string; bar: string; icon: React.ReactNode }
> = {
  groq: {
    border: 'hover:border-amber-500/40 border-zinc-800',
    iconBg: 'bg-amber-500/10 border-amber-500/20',
    iconText: 'text-amber-400',
    bar: 'bg-amber-500',
    icon: <Zap className="w-5 h-5" />,
  },
  gemini: {
    border: 'hover:border-cyan-500/40 border-zinc-800',
    iconBg: 'bg-cyan-500/10 border-cyan-500/20',
    iconText: 'text-cyan-400',
    bar: 'bg-cyan-500',
    icon: <Cpu className="w-5 h-5" />,
  },
  openai: {
    border: 'hover:border-indigo-500/40 border-zinc-800',
    iconBg: 'bg-indigo-500/10 border-indigo-500/20',
    iconText: 'text-indigo-400',
    bar: 'bg-indigo-500',
    icon: <Key className="w-5 h-5" />,
  },
  anthropic: {
    border: 'hover:border-orange-500/40 border-zinc-800',
    iconBg: 'bg-orange-500/10 border-orange-500/20',
    iconText: 'text-orange-400',
    bar: 'bg-orange-500',
    icon: <ShieldCheck className="w-5 h-5" />,
  },
  qwen: {
    border: 'hover:border-purple-500/40 border-zinc-800',
    iconBg: 'bg-purple-500/10 border-purple-500/20',
    iconText: 'text-purple-400',
    bar: 'bg-purple-500',
    icon: <Sparkles className="w-5 h-5" />,
  },
};

const fmtNum = (val: number) => Number(val || 0).toLocaleString('en-US');

export default function TokenUsagePage() {
  const [data, setData] = useState<TokenUsageResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [editingProvider, setEditingProvider] = useState<ApiProviderKey | null>(null);
  const [draftInitial, setDraftInitial] = useState<string>('');
  const [savingEdit, setSavingEdit] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const loadUsage = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setRefreshing(true);
    try {
      const res = await fetchTokenUsage();
      if (res?.success) {
        setData(res);
        setErrorMsg('');
      }
    } catch (err: any) {
      setErrorMsg(err.response?.data?.error || 'Failed to load API token usage telemetry.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadUsage(false);

    const handleRefreshEvent = () => {
      loadUsage(true);
    };
    window.addEventListener('token-usage-updated', handleRefreshEvent);
    const interval = setInterval(() => loadUsage(true), 3000);

    return () => {
      window.removeEventListener('token-usage-updated', handleRefreshEvent);
      clearInterval(interval);
    };
  }, [loadUsage]);

  const startEditingInitial = (p: ProviderTokenStats) => {
    setEditingProvider(p.provider);
    setDraftInitial(String(p.initialTokens));
  };

  const handleSaveInitial = async (provider: ApiProviderKey) => {
    const parsed = parseInt(draftInitial.replace(/,/g, '').trim(), 10);
    if (Number.isNaN(parsed) || parsed < 0) return;
    setSavingEdit(true);
    try {
      const updated = await updateInitialTokens(provider, parsed, false);
      setData(updated);
      setEditingProvider(null);
    } catch (err: any) {
      setErrorMsg(err.response?.data?.error || 'Failed to update initial tokens.');
    } finally {
      setSavingEdit(false);
    }
  };

  const handleResetUsed = async (provider?: ApiProviderKey) => {
    setRefreshing(true);
    try {
      const updated = await resetTokenUsage(provider);
      setData(updated);
    } catch (err: any) {
      setErrorMsg(err.response?.data?.error || 'Failed to reset used token counter.');
    } finally {
      setRefreshing(false);
    }
  };

  const handleSyncLive = async () => {
    setRefreshing(true);
    try {
      const updated = await syncLiveQuotas();
      if (updated?.success) {
        setData(updated);
        setErrorMsg('');
      }
    } catch (err: any) {
      setErrorMsg(err.response?.data?.error || 'Failed to sync live quota headers from provider APIs.');
    } finally {
      setRefreshing(false);
    }
  };

  const summary = data?.summary;
  const providers = data?.providers || [];
  const history = data?.history || [];

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="API Token Quotas & Consumption"
        subtitle="Real-time initial allowance, tokens used per operation, and remaining balance across all 5 compulsory APIs"
        badgeText="Live Token Metering"
        icon={<Gauge className="w-5 h-5 text-emerald-400" />}
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleSyncLive}
              disabled={refreshing}
              className="px-3.5 h-9 rounded-xl bg-emerald-600/20 hover:bg-emerald-600/30 border border-emerald-500/35 text-xs font-semibold text-emerald-300 flex items-center gap-1.5 transition-colors"
              title="Query live provider rate-limit headers from your entered keys"
            >
              <Activity className={`w-3.5 h-3.5 ${refreshing ? 'animate-pulse' : ''}`} />
              <span>Sync Live Quotas</span>
            </button>
            <button
              type="button"
              onClick={() => handleResetUsed()}
              disabled={refreshing}
              className="px-3 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-medium text-zinc-300 flex items-center gap-1.5 transition-colors"
              title="Reset all used token counters (e.g. after rotating API keys)"
            >
              <RotateCcw className="w-3.5 h-3.5 text-zinc-400" />
              <span className="hidden sm:inline">Reset Counters</span>
            </button>
            <button
              type="button"
              onClick={() => loadUsage(true)}
              disabled={refreshing}
              className="px-3.5 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-200 flex items-center gap-1.5 transition-colors"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-emerald-400 ${refreshing ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
            <Link
              href="/settings"
              className="px-3.5 h-9 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold flex items-center gap-1.5 transition-colors"
            >
              <Key className="w-3.5 h-3.5" />
              <span>Configure Keys</span>
            </Link>
          </div>
        }
      />

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-8">
        {errorMsg && (
          <div className="p-4 rounded-xl border border-rose-500/30 bg-rose-950/20 text-rose-300 text-xs flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* Operational Readiness Decision Banner */}
        {summary && (
          <div
            className={`p-5 rounded-2xl border flex flex-col md:flex-row md:items-center justify-between gap-4 ${
              summary.overallStatus === 'blocked'
                ? 'border-rose-500/40 bg-rose-950/20'
                : summary.overallStatus === 'warning'
                ? 'border-amber-500/40 bg-amber-950/20'
                : 'border-emerald-500/30 bg-emerald-950/15'
            }`}
          >
            <div className="flex items-start gap-3.5">
              <div
                className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border ${
                  summary.overallStatus === 'blocked'
                    ? 'bg-rose-500/15 border-rose-500/30 text-rose-400'
                    : summary.overallStatus === 'warning'
                    ? 'bg-amber-500/15 border-amber-500/30 text-amber-400'
                    : 'bg-emerald-500/15 border-emerald-500/30 text-emerald-400'
                }`}
              >
                {summary.overallStatus === 'blocked' ? (
                  <XCircle className="w-5 h-5" />
                ) : summary.overallStatus === 'warning' ? (
                  <AlertTriangle className="w-5 h-5" />
                ) : (
                  <CheckCircle2 className="w-5 h-5" />
                )}
              </div>
              <div>
                <h2 className="text-sm font-bold text-white flex items-center gap-2">
                  <span>
                    {summary.overallStatus === 'blocked'
                      ? 'Action Required: Configure Missing Compulsory API Keys'
                      : summary.overallStatus === 'warning'
                      ? 'Caution Before Next Heavy Operation'
                      : 'Safe to Proceed with Further AI Operations'}
                  </span>
                </h2>
                <p className="text-xs text-zinc-300 mt-1">{summary.recommendation}</p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-4 sm:gap-6 shrink-0 bg-zinc-950/70 px-4 py-3 rounded-xl border border-zinc-800/80">
              <div>
                <div className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Total Initial</div>
                <div className="text-base font-bold text-zinc-100 font-mono">{fmtNum(summary.totalInitial)}</div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Total Used</div>
                <div className="text-base font-bold text-amber-400 font-mono">{fmtNum(summary.totalUsed)}</div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wider text-zinc-500 font-semibold">Total Left</div>
                <div className="text-base font-bold text-emerald-400 font-mono">{fmtNum(summary.totalRemaining)}</div>
              </div>
            </div>
          </div>
        )}

        {/* Per-API Quota Cards */}
        {loading && !data ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {[1, 2, 3, 4, 5].map((n) => (
              <div key={n} className="h-60 rounded-2xl border border-zinc-800 bg-zinc-950/60 animate-pulse" />
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
            {providers.map((p) => {
              const theme = PROVIDER_THEME[p.provider];
              const isEditing = editingProvider === p.provider;
              const statusBadge =
                p.healthStatus === 'unconfigured'
                  ? { label: 'Key Missing (Compulsory)', cls: 'bg-rose-500/10 text-rose-400 border-rose-500/30' }
                  : p.healthStatus === 'exhausted'
                  ? { label: 'Exhausted / 0 Left', cls: 'bg-rose-500/15 text-rose-300 border-rose-500/35' }
                  : p.healthStatus === 'low'
                  ? { label: 'Low Balance', cls: 'bg-amber-500/15 text-amber-300 border-amber-500/35' }
                  : { label: 'Proceed Safe', cls: 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30' };

              return (
                <motion.div
                  key={p.provider}
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  className={`p-5 rounded-2xl border bg-zinc-950/80 backdrop-blur-sm space-y-4 transition-all ${theme.border}`}
                >
                  {/* Card Top */}
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-3 min-w-0">
                      <div className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${theme.iconBg} ${theme.iconText}`}>
                        {theme.icon}
                      </div>
                      <div className="min-w-0">
                        <h3 className="text-sm font-bold text-white truncate">{p.label}</h3>
                        <p className="text-[11px] text-zinc-500 font-mono truncate">{p.lastModel || p.defaultModel}</p>
                      </div>
                    </div>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0 ${statusBadge.cls}`}>
                      {statusBadge.label}
                    </span>
                  </div>

                  {/* Initial / Used / Left Numbers */}
                  <div className="grid grid-cols-3 gap-2 p-3 rounded-xl bg-zinc-900/70 border border-zinc-800/80">
                    <div>
                      <div className="text-[10px] text-zinc-500 font-medium flex items-center gap-1">
                        <span>Initial</span>
                        {!isEditing && (
                          <button
                            type="button"
                            onClick={() => startEditingInitial(p)}
                            className="text-zinc-500 hover:text-zinc-200 transition-colors"
                            title="Edit initial token allowance"
                          >
                            <Pencil className="w-2.5 h-2.5" />
                          </button>
                        )}
                      </div>
                      {isEditing ? (
                        <div className="flex items-center gap-1 mt-1">
                          <input
                            type="number"
                            min={0}
                            value={draftInitial}
                            onChange={(e) => setDraftInitial(e.target.value)}
                            className="w-20 bg-zinc-950 border border-indigo-500 rounded px-1.5 py-0.5 text-xs font-mono text-white focus:outline-none"
                          />
                          <button
                            type="button"
                            disabled={savingEdit}
                            onClick={() => handleSaveInitial(p.provider)}
                            className="p-0.5 text-emerald-400 hover:text-emerald-300"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingProvider(null)}
                            className="p-0.5 text-zinc-500 hover:text-zinc-300"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <div className="text-sm font-bold text-zinc-200 font-mono mt-0.5">
                          {p.initialTokens > 0 ? fmtNum(p.initialTokens) : 'Prepaid / Sync'}
                        </div>
                      )}
                    </div>

                    <div>
                      <div className="text-[10px] text-zinc-500 font-medium">Used</div>
                      <div className="text-sm font-bold text-amber-400 font-mono mt-0.5">{fmtNum(p.usedTokens)}</div>
                    </div>

                    <div>
                      <div className="text-[10px] text-zinc-500 font-medium">Tokens Left</div>
                      <div
                        className={`text-sm font-bold font-mono mt-0.5 ${
                          p.healthStatus === 'exhausted'
                            ? 'text-rose-400'
                            : p.healthStatus === 'low'
                            ? 'text-amber-300'
                            : 'text-emerald-400'
                        }`}
                      >
                        {p.initialTokens > 0 || (p.liveRemainingTokens !== null && p.liveRemainingTokens !== undefined)
                          ? fmtNum(p.remainingTokens)
                          : 'Set / Sync'}
                      </div>
                    </div>
                  </div>

                  {/* Live Provider Quota Metadata */}
                  {(p.quotaSource || p.liveLimitTokens) && (
                    <div className="text-[10px] text-zinc-400 bg-zinc-900/40 px-2.5 py-1.5 rounded-lg border border-zinc-800/60 flex flex-wrap items-center justify-between gap-1">
                      <span className="truncate" title={p.quotaSource}>{p.quotaSource}</span>
                      {p.liveRemainingTokens !== null && p.liveRemainingTokens !== undefined && (
                        <span className="font-mono text-emerald-300 shrink-0">
                          Header rem: {fmtNum(p.liveRemainingTokens)}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Progress Bar */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-zinc-400">
                        Prompt: <span className="text-zinc-300 font-mono">{fmtNum(p.promptTokens)}</span> · Completion:{' '}
                        <span className="text-zinc-300 font-mono">{fmtNum(p.completionTokens)}</span>
                      </span>
                      <span className="font-mono font-semibold text-zinc-300">{p.remainingPercent}% left</span>
                    </div>
                    <div className="w-full h-2 rounded-full bg-zinc-900 overflow-hidden border border-zinc-800/80">
                      <div
                        className={`h-full transition-all duration-500 ${
                          p.healthStatus === 'exhausted'
                            ? 'bg-rose-500'
                            : p.healthStatus === 'low'
                            ? 'bg-amber-500'
                            : theme.bar
                        }`}
                        style={{ width: `${p.remainingPercent}%` }}
                      />
                    </div>
                  </div>

                  {/* Card Footer */}
                  <div className="pt-2 border-t border-zinc-800/70 flex items-center justify-between gap-2 text-[11px]">
                    <span className="text-zinc-500 truncate" title={p.lastOperation}>
                      Last: <span className="text-zinc-300">{p.lastOperation}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => handleResetUsed(p.provider)}
                      className="text-zinc-400 hover:text-zinc-100 flex items-center gap-1 px-2 py-1 rounded-lg hover:bg-zinc-900 transition-colors shrink-0"
                    >
                      <RotateCcw className="w-3 h-3" />
                      <span>Reset Used</span>
                    </button>
                  </div>
                </motion.div>
              );
            })}
          </div>
        )}

        {/* Executed Operations Ledger */}
        <section className="rounded-2xl border border-zinc-800 bg-zinc-950/75 overflow-hidden">
          <div className="px-6 py-4 border-b border-zinc-800/80 flex items-center justify-between gap-4">
            <div className="flex items-center gap-2.5">
              <Activity className="w-4 h-4 text-indigo-400" />
              <div>
                <h2 className="text-sm font-bold text-white">Executed Operation Token Log</h2>
                <p className="text-[11px] text-zinc-500">
                  Automatically updated as each AI generation, chat, OCR, gap analysis, graph, or visual operation finishes
                </p>
              </div>
            </div>
            <span className="text-[11px] text-zinc-500 font-mono">{history.length} recent events</span>
          </div>

          {history.length === 0 ? (
            <div className="p-10 text-center text-xs text-zinc-500">
              No AI operations recorded yet. Run Paper Generation, AI Chat, PDF Processing, Knowledge Graph, or Qwen Visual synthesis to see live token deductions here.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-zinc-800/80 bg-zinc-900/50 text-zinc-400 text-[11px] uppercase tracking-wider">
                    <th className="py-3 px-4 font-semibold">Operation</th>
                    <th className="py-3 px-4 font-semibold">API Provider</th>
                    <th className="py-3 px-4 font-semibold">Model</th>
                    <th className="py-3 px-4 font-semibold text-right">Prompt</th>
                    <th className="py-3 px-4 font-semibold text-right">Completion</th>
                    <th className="py-3 px-4 font-semibold text-right">Total Used</th>
                    <th className="py-3 px-4 font-semibold">Status</th>
                    <th className="py-3 px-4 font-semibold text-right">Executed At</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-800/60">
                  {history.map((item, idx) => (
                    <tr key={`${item.timestamp}-${idx}`} className="hover:bg-zinc-900/40 transition-colors">
                      <td className="py-3 px-4 font-medium text-zinc-200">{item.operation}</td>
                      <td className="py-3 px-4 capitalize text-zinc-300 font-medium">{item.provider}</td>
                      <td className="py-3 px-4 font-mono text-[11px] text-zinc-400">{item.model || 'default'}</td>
                      <td className="py-3 px-4 text-right font-mono text-zinc-400">{fmtNum(item.promptTokens)}</td>
                      <td className="py-3 px-4 text-right font-mono text-zinc-400">{fmtNum(item.completionTokens)}</td>
                      <td className="py-3 px-4 text-right font-mono font-semibold text-amber-300">{fmtNum(item.totalTokens)}</td>
                      <td className="py-3 px-4">
                        <span
                          className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                            item.status === 'exhausted'
                              ? 'bg-rose-500/15 text-rose-300 border-rose-500/30'
                              : item.status === 'error'
                              ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                              : 'bg-emerald-500/10 text-emerald-300 border-emerald-500/25'
                          }`}
                        >
                          {item.status}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right text-[11px] text-zinc-500 font-mono whitespace-nowrap">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {new Date(item.timestamp).toLocaleString()}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
