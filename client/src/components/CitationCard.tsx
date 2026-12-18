'use client';

import React, { useState } from 'react';
import { BookOpen, Calendar, Check, Copy, Edit, ExternalLink, FileText, Trash2 } from 'lucide-react';

export type CitationStyleKey = 'apa' | 'ieee' | 'mla' | 'chicago' | 'harvard';

export interface CitationItem {
  _id: string;
  key: string;
  title: string;
  authors?: string[];
  journal?: string;
  year?: number;
  publishDate?: string;
  volume?: string;
  issue?: string;
  pages?: string;
  publisher?: string;
  doi?: string;
  url?: string;
  apa?: string;
  styles?: Partial<Record<CitationStyleKey, string>>;
}

interface CitationCardProps {
  citation: CitationItem;
  activeStyle: CitationStyleKey;
  onEdit?: (citation: CitationItem) => void;
  onDelete?: (citationId: string) => void;
  showMetadataGrid?: boolean;
}

export function stripMarkdownItalics(text: string): string {
  return (text || '').replace(/\*([^*]+)\*/g, '$1').trim();
}

export function renderCitationWithItalics(text: string): React.ReactNode {
  if (!text) return null;
  const parts = text.split(/(\*[^*]+\*)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return (
        <em key={idx} className="italic text-zinc-100">
          {part.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function getFormattedCitationText(
  citation: CitationItem,
  activeStyle: CitationStyleKey
): string {
  const fromStyles = citation.styles?.[activeStyle];
  if (fromStyles && fromStyles.trim()) return fromStyles;
  if (citation.styles?.apa && citation.styles.apa.trim() && activeStyle === 'apa') {
    return citation.styles.apa;
  }
  if (citation.apa && citation.apa.trim() && activeStyle === 'apa') {
    return citation.apa;
  }

  const authors = citation.authors?.filter(Boolean) || [];
  const authorText = authors.length > 0 ? authors.join(', ') : 'Unknown Author';
  const yearText = citation.year ? String(citation.year) : 'n.d.';
  const titleText = citation.title?.trim() || 'Untitled Reference';
  const venueText = citation.journal?.trim() || citation.publisher?.trim() || '';
  const volIssue = [
    citation.volume ? `${citation.volume}` : '',
    citation.issue ? `(${citation.issue})` : '',
  ]
    .filter(Boolean)
    .join('');
  const pagesText = citation.pages ? `, ${citation.pages}` : '';
  const doiText = citation.doi ? ` https://doi.org/${citation.doi.replace(/^https?:\/\/(dx\.)?doi\.org\//i, '')}` : '';

  switch (activeStyle) {
    case 'ieee': {
      const venuePart = venueText ? `, *${venueText}*` : '';
      const volPart = citation.volume ? `, vol. ${citation.volume}` : '';
      const issuePart = citation.issue ? `, no. ${citation.issue}` : '';
      const pagePart = citation.pages ? `, pp. ${citation.pages}` : '';
      return `${authorText}, "${titleText}"${venuePart}${volPart}${issuePart}${pagePart}, ${yearText}.${doiText}`;
    }
    case 'mla': {
      const venuePart = venueText ? ` *${venueText}*,` : '';
      const volPart = citation.volume ? ` vol. ${citation.volume},` : '';
      const issuePart = citation.issue ? ` no. ${citation.issue},` : '';
      const pagePart = citation.pages ? ` pp. ${citation.pages},` : '';
      return `${authorText}. "${titleText}."${venuePart}${volPart}${issuePart}${pagePart} ${yearText}.${doiText}`;
    }
    case 'chicago': {
      const venuePart = venueText ? ` *${venueText}*` : '';
      const volPart = volIssue ? ` ${volIssue}` : '';
      const pagePart = citation.pages ? `: ${citation.pages}` : '';
      return `${authorText}. ${yearText}. "${titleText}."${venuePart}${volPart}${pagePart}.${doiText}`;
    }
    case 'harvard': {
      const venuePart = venueText ? `, *${venueText}*` : '';
      const volPart = volIssue ? `, ${volIssue}` : '';
      const pagePart = citation.pages ? `, pp. ${citation.pages}` : '';
      return `${authorText} (${yearText}) '${titleText}'${venuePart}${volPart}${pagePart}.${doiText}`;
    }
    case 'apa':
    default: {
      const venuePart = venueText ? ` *${venueText}*` : '';
      const volPart = volIssue ? `, ${volIssue}` : '';
      return `${authorText} (${yearText}). ${titleText}.${venuePart}${volPart}${pagesText}.${doiText}`;
    }
  }
}

export function resolvePaperUrl(citation: CitationItem): string | null {
  if (citation.url && /^https?:\/\//i.test(citation.url.trim())) {
    return citation.url.trim();
  }
  if (citation.doi && citation.doi.trim()) {
    const cleanDoi = citation.doi.trim().replace(/^https?:\/\/(dx\.)?doi\.org\//i, '');
    return `https://doi.org/${cleanDoi}`;
  }
  return null;
}

export default function CitationCard({
  citation,
  activeStyle,
  onEdit,
  onDelete,
  showMetadataGrid = true,
}: CitationCardProps) {
  const [copied, setCopied] = useState(false);

  const formattedRaw = getFormattedCitationText(citation, activeStyle);
  const paperUrl = resolvePaperUrl(citation);
  const venue = citation.journal || citation.publisher || 'Academic Source';
  const dateDisplay = citation.publishDate || (citation.year ? String(citation.year) : 'n.d.');

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(stripMarkdownItalics(formattedRaw));
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Ignore clipboard failure in restricted contexts
    }
  };

  return (
    <article className="group p-4 rounded-xl border border-zinc-800/90 bg-zinc-950/90 hover:border-indigo-500/40 hover:bg-zinc-900/60 transition-all shadow-md shadow-black/20 flex flex-col justify-between gap-3">
      <div className="space-y-2.5">
        {/* Compact Card Header: Key + Year + Actions */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="px-2 py-0.5 rounded-md bg-indigo-500/15 border border-indigo-500/30 text-indigo-300 font-mono text-[10px] font-semibold shrink-0">
              [{citation.key || 'Ref'}]
            </span>
            <span className="px-2 py-0.5 rounded-md bg-zinc-900 border border-zinc-800 text-zinc-400 text-[10px] font-mono flex items-center gap-1 shrink-0">
              <Calendar className="w-2.5 h-2.5 text-zinc-500" />
              {dateDisplay}
            </span>
            <span className="px-2 py-0.5 rounded-md bg-zinc-900 border border-zinc-800 text-zinc-300 text-[10px] font-medium flex items-center gap-1 min-w-0 truncate">
              <BookOpen className="w-2.5 h-2.5 text-cyan-400 shrink-0" />
              <span className="truncate">{venue}</span>
            </span>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            {paperUrl && (
              <a
                href={paperUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="p-1.5 h-6 w-6 rounded-md bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/25 text-cyan-300 flex items-center justify-center transition-colors"
                title="Open paper link / DOI"
                aria-label="Open paper link"
              >
                <ExternalLink className="w-3 h-3" />
              </a>
            )}

            <button
              type="button"
              onClick={handleCopy}
              className={`px-2 h-6 rounded-md border text-[10px] font-semibold flex items-center gap-1 transition-colors ${
                copied
                  ? 'bg-emerald-500/15 border-emerald-500/35 text-emerald-300'
                  : 'bg-zinc-900 hover:bg-zinc-800 border-zinc-800 text-zinc-300 hover:text-white'
              }`}
              title={`Copy ${activeStyle.toUpperCase()} citation`}
            >
              {copied ? <Check className="w-2.5 h-2.5" /> : <Copy className="w-2.5 h-2.5" />}
              <span>{copied ? 'Copied' : activeStyle.toUpperCase()}</span>
            </button>

            {onEdit && (
              <button
                type="button"
                onClick={() => onEdit(citation)}
                className="p-1.5 h-6 w-6 rounded-md bg-zinc-900 hover:bg-zinc-800 border border-zinc-800 text-zinc-400 hover:text-indigo-300 flex items-center justify-center transition-colors"
                title="Edit citation"
                aria-label="Edit citation"
              >
                <Edit className="w-3 h-3" />
              </button>
            )}

            {onDelete && (
              <button
                type="button"
                onClick={() => onDelete(citation._id)}
                className="p-1.5 h-6 w-6 rounded-md bg-zinc-900 hover:bg-red-950/50 border border-zinc-800 hover:border-red-500/30 text-zinc-500 hover:text-red-400 flex items-center justify-center transition-colors"
                title="Delete citation"
                aria-label="Delete citation"
              >
                <Trash2 className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>

        {/* Compact Title & Authors */}
        {showMetadataGrid && (
          <div className="space-y-1 px-0.5">
            <h4 className="text-xs font-semibold text-zinc-100 leading-snug line-clamp-2">
              {citation.title || 'Untitled Reference'}
            </h4>
            <p className="text-[11px] text-zinc-400 truncate">
              {citation.authors && citation.authors.length > 0
                ? citation.authors.join(', ')
                : 'Authors not listed'}
            </p>
          </div>
        )}

        {/* Formatted Bibliography Output */}
        <div className="p-2.5 rounded-lg bg-[#09090d] border border-zinc-800/80 flex items-start gap-2">
          <FileText className="w-3.5 h-3.5 text-indigo-400/80 shrink-0 mt-0.5" />
          <p className="text-xs text-zinc-200 leading-relaxed font-serif select-all">
            {renderCitationWithItalics(formattedRaw)}
          </p>
        </div>
      </div>
    </article>
  );
}
