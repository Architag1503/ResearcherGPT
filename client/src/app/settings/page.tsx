'use client';

import Link from 'next/link';
import { Gauge, Key, Layers, ShieldCheck } from 'lucide-react';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';
import ApiKeySettingsPanel from '../../components/ApiKeySettingsPanel';

export default function SettingsPage() {
  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Workspace & AI Provider Settings"
        subtitle="Manage encrypted user-owned API keys for paper synthesis, peer review, and 3D graph indexing"
        badgeText="AES-256 Protected"
        icon={<Key className="w-5 h-5 text-indigo-400" />}
        actions={
          <div className="flex items-center gap-2">
            <Link
              href="/token-usage"
              className="px-3.5 h-9 rounded-xl bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/30 text-xs font-semibold text-emerald-300 flex items-center gap-1.5 transition-colors"
            >
              <Gauge className="w-3.5 h-3.5 text-emerald-400" />
              <span>Token Quotas</span>
            </Link>
            <Link
              href="/onboarding/api-keys"
              className="px-3.5 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-200 flex items-center gap-1.5 transition-colors"
            >
              <Layers className="w-3.5 h-3.5 text-cyan-400" />
              <span>Guided Setup</span>
            </Link>
          </div>
        }
      />

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        <div className="p-4 rounded-2xl border border-indigo-500/20 bg-indigo-500/5 flex items-start gap-3 text-xs text-zinc-300">
          <ShieldCheck className="w-4 h-4 text-indigo-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-zinc-100">Bring-Your-Own-Key Architecture</p>
            <p className="text-zinc-400 leading-relaxed">
              Your LLM keys are encrypted on the server using AES-256 and used directly when running multi-agent paper generation, literature extraction, and 3D knowledge graph indexing.
            </p>
          </div>
        </div>

        <div className="rounded-2xl border border-zinc-800 bg-zinc-950/85 p-5 sm:p-6 shadow-xl shadow-black/20">
          <ApiKeySettingsPanel />
        </div>
      </main>
    </div>
  );
}
