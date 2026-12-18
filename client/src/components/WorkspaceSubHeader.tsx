'use client';

import React, { useEffect } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { ArrowLeft, ExternalLink, FolderKanban, Sparkles } from 'lucide-react';
import { useProjectStore } from '../store/projectStore';

interface WorkspaceSubHeaderProps {
  title: string;
  subtitle?: string;
  icon?: React.ReactNode;
  badgeText?: string;
  actions?: React.ReactNode;
}

const TOOL_LINKS = [
  { href: '/citations', label: 'Citations' },
  { href: '/literature-review', label: 'Literature' },
  { href: '/comparison', label: 'Matrix' },
  { href: '/gap-analysis', label: 'Gap Analysis' },
  { href: '/paper-generator', label: 'Paper Studio' },
  { href: '/review-agent', label: 'Peer Review' },
  { href: '/survey-generator', label: 'Survey' },
  { href: '/proposal-generator', label: 'Proposal' },
  { href: '/plagiarism', label: 'Plagiarism' },
  { href: '/settings', label: 'API Keys' },
  { href: '/token-usage', label: 'Token Quotas' },
];

export default function WorkspaceSubHeader({
  title,
  subtitle,
  icon,
  badgeText,
  actions,
}: WorkspaceSubHeaderProps) {
  const pathname = usePathname();
  const { projects, activeProject, setActiveProject, fetchProjects, loading } = useProjectStore();

  useEffect(() => {
    if (projects.length === 0) {
      fetchProjects();
    }
  }, [projects.length, fetchProjects]);

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800/80 bg-[#09090b]/90 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        {/* Top Row: Back + Title + Project Switcher + Custom Actions */}
        <div className="min-h-[68px] py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5 min-w-0">
            <Link
              href="/dashboard"
              className="p-2 rounded-xl bg-zinc-900/90 hover:bg-zinc-800 border border-zinc-800 text-zinc-400 hover:text-zinc-100 transition-colors shrink-0"
              title="Back to Dashboard"
            >
              <ArrowLeft className="w-4 h-4" />
            </Link>

            {icon && (
              <div className="w-10 h-10 rounded-xl bg-indigo-500/10 border border-indigo-500/25 flex items-center justify-center shrink-0">
                {icon}
              </div>
            )}

            <div className="min-w-0">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h1 className="text-lg sm:text-xl font-bold tracking-tight text-zinc-100 truncate">
                  {title}
                </h1>
                {badgeText && (
                  <span className="px-2 py-0.5 rounded-full bg-indigo-500/10 border border-indigo-500/25 text-indigo-300 text-[10px] font-semibold uppercase tracking-wider">
                    {badgeText}
                  </span>
                )}
              </div>
              {subtitle && (
                <p className="text-xs text-zinc-400 truncate mt-0.5">{subtitle}</p>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {/* Project Switcher */}
            <div className="flex items-center gap-2 bg-zinc-900/90 border border-zinc-800 rounded-xl px-3 h-9">
              <FolderKanban className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
              <select
                value={activeProject?._id || ''}
                onChange={(e) => {
                  const chosen = projects.find((p) => p._id === e.target.value);
                  if (chosen) setActiveProject(chosen);
                }}
                disabled={loading && projects.length === 0}
                aria-label="Select research project"
                className="bg-transparent text-xs font-medium text-zinc-200 focus:outline-none max-w-[180px] sm:max-w-[220px] truncate cursor-pointer"
              >
                {projects.length === 0 ? (
                  <option value="" className="bg-zinc-900 text-zinc-400">
                    {loading ? 'Loading projects...' : 'No projects yet'}
                  </option>
                ) : (
                  projects.map((proj) => (
                    <option key={proj._id} value={proj._id} className="bg-zinc-950 text-zinc-100">
                      {proj.name}
                    </option>
                  ))
                )}
              </select>
            </div>

            {activeProject && (
              <Link
                href={`/projects/${activeProject._id}`}
                className="px-3 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-300 hover:text-white flex items-center gap-1.5 transition-colors"
                title="Open full project workspace"
              >
                <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
                <span className="hidden sm:inline">Workspace</span>
                <ExternalLink className="w-3 h-3 text-zinc-500" />
              </Link>
            )}

            {actions}
          </div>
        </div>

        {/* Bottom Nav Strip */}
        <nav
          aria-label="Research tools navigation"
          className="flex items-center gap-1.5 pb-2.5 overflow-x-auto no-scrollbar"
        >
          {TOOL_LINKS.map((item) => {
            const isActive = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`px-3 py-1 rounded-lg text-[11px] font-medium whitespace-nowrap transition-colors border ${
                  isActive
                    ? 'bg-indigo-500/15 text-indigo-300 border-indigo-500/35'
                    : 'bg-transparent text-zinc-400 border-transparent hover:text-zinc-200 hover:bg-zinc-900/70'
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </div>
    </header>
  );
}
