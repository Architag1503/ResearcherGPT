'use client';

import { SignIn } from '@clerk/nextjs';
import Link from 'next/link';
import { motion } from 'framer-motion';

export default function SignInPage() {
  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col items-center justify-center p-6 relative overflow-hidden">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-indigo-900/20 via-[#09090b] to-[#09090b] pointer-events-none" />

      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        className="w-full max-w-md z-10 flex flex-col items-center space-y-6"
      >
        <div className="text-center space-y-1">
          <Link href="/" className="inline-flex items-center gap-2.5 group">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-indigo-500 to-cyan-500 flex items-center justify-center font-bold text-white shadow-lg shadow-indigo-500/20">
              R
            </div>
            <span className="font-bold text-xl tracking-tight text-white">ResearcherGPT</span>
          </Link>
          <h2 className="text-xl font-bold mt-4 text-zinc-100">Welcome back</h2>
          <p className="text-xs text-zinc-400">Sign in to your academic research workspace.</p>
        </div>

        <div className="w-full flex justify-center">
          <SignIn
            routing="hash"
            signUpUrl="/auth/signup"
            forceRedirectUrl="/dashboard"
            appearance={{
              variables: {
                colorBackground: '#09090b',
                colorPrimary: '#6366f1',
                borderRadius: '0.85rem',
              },
              elements: {
                card: 'bg-zinc-950 border border-zinc-800 shadow-2xl',
                headerTitle: 'text-zinc-100',
                headerSubtitle: 'text-zinc-400',
                socialButtonsBlockButton: 'bg-zinc-900 border-zinc-800 text-zinc-200 hover:bg-zinc-800',
                formFieldLabel: 'text-zinc-300',
                formFieldInput: 'bg-zinc-900 border-zinc-800 text-zinc-100',
                dividerLine: 'bg-zinc-800',
                dividerText: 'text-zinc-500',
                formButtonPrimary: 'bg-indigo-600 hover:bg-indigo-500 text-white',
                footerActionText: 'text-zinc-400',
                footerActionLink: 'text-indigo-400 hover:text-indigo-300',
              },
            }}
          />
        </div>

        <div className="w-full max-w-[360px] pt-2 border-t border-zinc-800 space-y-2">
          <p className="text-[10px] text-center text-zinc-500 font-semibold tracking-wider uppercase">
            Developer Environment
          </p>
          <Link
            href="/dashboard"
            className="w-full h-10 rounded-xl border border-zinc-800 hover:border-zinc-700 bg-zinc-950 hover:bg-zinc-900 text-xs font-semibold flex items-center justify-center text-indigo-400 hover:text-indigo-300 transition-colors"
          >
            Enter Workspace Directly
          </Link>
        </div>
      </motion.div>
    </div>
  );
}
