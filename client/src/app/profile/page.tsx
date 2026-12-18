'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { UserProfile, useUser } from '@clerk/nextjs';
import { Award, Check, Key, Mail, User } from 'lucide-react';
import WorkspaceSubHeader from '../../components/WorkspaceSubHeader';

const ROLES = ['student', 'researcher', 'professor', 'admin'] as const;
type AcademicRole = (typeof ROLES)[number];

export default function ProfilePage() {
  const { user, isLoaded } = useUser();
  const [role, setRole] = useState<AcademicRole>('researcher');
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const stored = localStorage.getItem('researchergpt_role') as AcademicRole | null;
      if (stored && ROLES.includes(stored)) {
        setRole(stored);
      }
    }
  }, []);

  const handleRoleChange = (selectedRole: AcademicRole) => {
    setRole(selectedRole);
    if (typeof window !== 'undefined') {
      localStorage.setItem('researchergpt_role', selectedRole);
    }
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  const displayName = !isLoaded
    ? 'Loading profile...'
    : user?.fullName || user?.username || 'Researcher Account';
  const displayEmail = !isLoaded
    ? 'Checking account...'
    : user?.primaryEmailAddress?.emailAddress || 'Local Workspace Session';

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col">
      <WorkspaceSubHeader
        title="Academic Profile & Account"
        subtitle="Manage your academic persona, credentials, and authentication settings"
        badgeText={role}
        icon={<User className="w-5 h-5 text-indigo-400" />}
        actions={
          <Link
            href="/settings"
            className="px-3.5 h-9 rounded-xl bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-xs font-semibold text-zinc-200 flex items-center gap-1.5 transition-colors"
          >
            <Key className="w-3.5 h-3.5 text-indigo-400" />
            <span>API Keys</span>
          </Link>
        }
      />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-4 space-y-5">
          {/* Identity Summary Card */}
          <div className="p-6 rounded-2xl border border-zinc-800 bg-zinc-950/85 space-y-5 shadow-xl shadow-black/20">
            <div className="flex items-center gap-4 border-b border-zinc-800 pb-4">
              {user?.imageUrl ? (
                <img
                  src={user.imageUrl}
                  alt={displayName}
                  className="w-12 h-12 rounded-2xl border border-zinc-700 object-cover"
                />
              ) : (
                <div className="w-12 h-12 rounded-2xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 flex items-center justify-center font-bold text-lg">
                  {displayName.charAt(0).toUpperCase()}
                </div>
              )}
              <div className="min-w-0">
                <h2 className="font-bold text-base text-zinc-100 truncate">{displayName}</h2>
                <p className="text-xs text-zinc-400 flex items-center gap-1.5 truncate mt-0.5">
                  <Mail className="w-3.5 h-3.5 text-zinc-500 shrink-0" />
                  <span className="truncate">{displayEmail}</span>
                </p>
              </div>
            </div>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-zinc-400 uppercase tracking-wider flex items-center gap-1.5">
                  <Award className="w-3.5 h-3.5 text-cyan-400" />
                  Academic Role
                </span>
                {saved && (
                  <span className="text-[11px] text-emerald-400 font-medium">Saved</span>
                )}
              </div>
              <div className="grid grid-cols-1 gap-2">
                {ROLES.map((r) => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => handleRoleChange(r)}
                    className={`h-10 px-3.5 rounded-xl text-xs font-semibold flex items-center justify-between border capitalize transition-all ${
                      role === r
                        ? 'bg-indigo-500/15 border-indigo-500/40 text-indigo-300'
                        : 'bg-zinc-900/50 border-zinc-800 text-zinc-400 hover:text-zinc-200 hover:border-zinc-700'
                    }`}
                  >
                    <span>{r}</span>
                    {role === r && <Check className="w-3.5 h-3.5" />}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Clerk User Profile Card */}
        <div className="lg:col-span-8 flex justify-center lg:justify-start">
          <UserProfile
            routing="hash"
            appearance={{
              variables: {
                colorBackground: '#09090b',
                colorPrimary: '#6366f1',
                borderRadius: '0.85rem',
              },
              elements: {
                rootBox: 'w-full',
                cardBox: 'w-full border border-zinc-800 bg-zinc-950 shadow-2xl text-zinc-100',
                navbar: 'border-r border-zinc-800 bg-zinc-950 text-zinc-300',
                pageScrollBox: 'bg-zinc-950 text-zinc-100',
                profileSectionTitleText: 'text-zinc-100',
                profileSectionSubtitleText: 'text-zinc-400',
              },
            }}
          />
        </div>
      </main>
    </div>
  );
}
