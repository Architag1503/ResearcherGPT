import katex from 'katex';
import { PaperValidationService } from '../services/paperValidation.service.js';

export interface IEEEAuthorInput {
  name: string;
  affiliation?: string;
  department?: string;
  city_country?: string;
  email?: string;
  membership?: string;
}

export interface IEEERenderInput {
  title: string;
  abstract?: string;
  keywords?: string;
  sections?: Array<{ title?: string; heading?: string; content?: string }>;
  references?: Array<string | { ieee?: string; apa?: string; title?: string }>;
  authors?: IEEEAuthorInput[];
}

function escapeHtml(raw: string): string {
  return String(raw || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function normalizeLatexEquation(inner: string, eqNum: number): string {
  const clean = String(inner || '')
    .replace(/<\/?(?:p|div|span|br)[^>]*>/gi, ' ')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/\\tag\{[^}]*\}/g, '')
    .replace(/\s+/g, ' ')
    .trim();

  let rendered = '';
  try {
    rendered = katex.renderToString(clean, {
      displayMode: true,
      throwOnError: false,
      output: 'html',
    });
  } catch {
    rendered = `<code>${escapeHtml(clean)}</code>`;
  }
  return (
    `<div class="ieee-equation-row">` +
    `<div class="ieee-equation-math">${rendered}</div>` +
    `<span class="ieee-equation-num">(${eqNum})</span>` +
    `</div>`
  );
}

function renderInlineLatex(rawMath: string): string {
  const clean = String(rawMath || '')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .trim();
  try {
    return katex.renderToString(clean, {
      displayMode: false,
      throwOnError: false,
      output: 'html',
    });
  } catch {
    return `<code>${escapeHtml(clean)}</code>`;
  }
}

function renderMarkdownTableToIEEEHtml(
  lines: string[],
  captionText: string,
  tableNumRoman: string
): string {
  const splitRow = (line: string) =>
    line
      .trim()
      .replace(/^\|/, '')
      .replace(/\|$/, '')
      .split('|')
      .map((c) => c.trim());

  const headers = splitRow(lines[0] || '');
  if (!headers.length) return lines.join('\n');

  const bodyRows: string[][] = [];
  for (let i = 1; i < lines.length; i++) {
    const cells = splitRow(lines[i]);
    if (cells.length > 0 && cells.every((c) => /^:?-{2,}:?$/.test(c.replace(/\s+/g, '')))) {
      continue;
    }
    if (cells.length > 0) bodyRows.push(cells);
  }

  const colCount = Math.max(headers.length, 1);
  const maxRowChars = Math.max(
    ...[headers, ...bodyRows].map((r) => r.reduce((acc, c) => acc + c.length, 0)),
    0
  );
  const isWide = colCount >= 5 || maxRowChars > 92;
  const cleanTitle = PaperValidationService.stripCaptionPrefix(captionText || 'EXPERIMENTAL COMPARISON', 'table');

  const formatCell = (cell: string) =>
    cell
      .replace(/\*\*\*([^*]+)\*\*\*/g, '<strong><em>$1</em></strong>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/(?<!\*)\*([^*]+)\*(?!\*)/g, '<em>$1</em>');

  const headHtml = `<thead><tr>${headers.map((h) => `<th>${formatCell(h)}</th>`).join('')}</tr></thead>`;
  const rowsHtml = bodyRows
    .map((r) => {
      const padded = r.slice(0, colCount);
      while (padded.length < colCount) padded.push('');
      return `<tr>${padded.map((c) => `<td>${formatCell(c)}</td>`).join('')}</tr>`;
    })
    .join('');

  return (
    `<div class="ieee-table-container" data-span-mode="${isWide ? 'wide' : 'column'}">` +
    `<div class="table-caption"><span class="table-num">TABLE ${tableNumRoman}</span><span class="table-title">${escapeHtml(cleanTitle)}</span></div>` +
    `<table class="ieee-booktabs" data-span-mode="${isWide ? 'wide' : 'column'}">${headHtml}<tbody>${rowsHtml}</tbody></table>` +
    `</div>`
  );
}

function renderMarkdownOrHtmlSectionBody(
  rawContent: string,
  sectionTitle: string,
  counters: { fig: number; table: number; eq: number },
  isFirstIntroParagraph: { used: boolean }
): string {
  if (!rawContent || !rawContent.trim()) return '';
  let text = String(rawContent).replace(/\r\n/g, '\n').replace(/\t+/g, ' ');

  const tokens: string[] = [];
  const hold = (html: string) => {
    const key = `@@IEEE_TOK_${tokens.length}@@`;
    tokens.push(html);
    return `\n\n${key}\n\n`;
  };
  const holdInline = (html: string) => {
    const key = `@@IEEE_INL_${tokens.length}@@`;
    tokens.push(html);
    return key;
  };

  // Preserve pre-existing <figure>, .ieee-table-container, <table>, <pre> blocks in place
  text = text.replace(/<figure[^>]*>[\s\S]*?<\/figure>/gi, (m) => {
    let figHtml = m;
    if (!/<figcaption/i.test(figHtml)) {
      const fnum = counters.fig++;
      figHtml = figHtml.replace(
        /<\/figure>/i,
        `<figcaption class="figure-caption"><strong>Fig. ${fnum}.</strong> System workflow and architectural overview.</figcaption></figure>`
      );
    } else {
      figHtml = figHtml.replace(
        /<figcaption[^>]*>([\s\S]*?)<\/figcaption>/gi,
        (_fm, capInner) => {
          const clean = PaperValidationService.stripCaptionPrefix(capInner, 'figure');
          return `<figcaption class="figure-caption"><strong>Fig. ${counters.fig++}.</strong> ${clean}.</figcaption>`;
        }
      );
    }
    return hold(figHtml);
  });

  text = text.replace(
    /<div[^>]*class=["'][^"']*ieee-table-container[^"']*["'][^>]*>[\s\S]*?<\/table>\s*<\/div>/gi,
    (m) => hold(m)
  );
  text = text.replace(/<table[^>]*>[\s\S]*?<\/table>/gi, (m) => {
    const colMatches = (m.match(/<tr[^>]*>([\s\S]*?)<\/tr>/i)?.[1] || '').match(/<t[dh]\b/gi) || [];
    const isWide = colMatches.length >= 5;
    const roman = PaperValidationService.toRoman(counters.table++);
    return hold(
      `<div class="ieee-table-container" data-span-mode="${isWide ? 'wide' : 'column'}">` +
        `<div class="table-caption"><span class="table-num">TABLE ${roman}</span><span class="table-title">${escapeHtml(sectionTitle.toUpperCase())} SUMMARY</span></div>` +
        m.replace(/<table\b/i, `<table class="ieee-booktabs" data-span-mode="${isWide ? 'wide' : 'column'}"`) +
        `</div>`
    );
  });

  // Preserve pre-rendered KaTeX display math if present, else convert $$...$$ with server KaTeX
  text = text.replace(
    /<div[^>]*class=["'][^"']*(?:math-display-block|equation-wrapper)[^"']*["'][^>]*>([\s\S]*?)<\/div>/gi,
    (m, inner) => {
      if (/class=["'][^"']*katex\b/i.test(m)) return hold(m);
      const unwrapped = String(inner || '').replace(/^\s*\$\$|\$\$\s*$/g, '');
      return hold(normalizeLatexEquation(unwrapped, counters.eq++));
    }
  );
  text = text.replace(/\$\$([\s\S]*?)\$\$/g, (_m, inner) => hold(normalizeLatexEquation(inner, counters.eq++)));
  text = text.replace(/\\\[([\s\S]*?)\\\]/g, (_m, inner) => hold(normalizeLatexEquation(inner, counters.eq++)));
  text = text.replace(/\\begin\{equation\*?\}([\s\S]*?)\\end\{equation\*?\}/g, (_m, inner) =>
    hold(normalizeLatexEquation(inner, counters.eq++))
  );
  // Render inline $...$ math (skip plain currency like $100 or $4.50)
  text = text.replace(/(?<!\\)\$([^\$\n]{1,220}?)(?<!\\)\$/g, (full, inner) => {
    if (/^\s*\d+(?:[.,]\d+)?\s*$/.test(inner)) return full;
    return holdInline(renderInlineLatex(inner));
  });

  // Markdown fenced code / mermaid / algorithm blocks
  text = text.replace(/```(\w*)\n([\s\S]*?)\n```/g, (_m, lang, code) => {
    const cleanCode = escapeHtml(String(code || '').trim());
    if ((lang || '').toLowerCase() === 'mermaid' || /^(?:graph|flowchart|sequenceDiagram)/i.test(code.trim())) {
      const fnum = counters.fig++;
      return hold(
        `<figure class="diagram-container">` +
          `<pre class="ascii-diagram-box"><code class="language-mermaid">${cleanCode}</code></pre>` +
          `<figcaption class="figure-caption"><strong>Fig. ${fnum}.</strong> Proposed system workflow schematic.</figcaption>` +
          `</figure>`
      );
    }
    return hold(`<pre class="ascii-diagram-box"><code>${cleanCode}</code></pre>`);
  });

  // Unicode box-drawing diagrams outside <pre>
  {
    const lines = text.split('\n');
    const rebuilt: string[] = [];
    let boxBuf: string[] = [];
    const flushBox = () => {
      if (boxBuf.length >= 3) {
        let cap = `${sectionTitle || 'System Architecture'} Workflow Schematic`;
        if (rebuilt.length > 0 && rebuilt[rebuilt.length - 1].trim().endsWith(':') && rebuilt[rebuilt.length - 1].trim().length < 80) {
          cap = rebuilt.pop()!.trim().replace(/:+$/, '');
        }
        const fnum = counters.fig++;
        rebuilt.push(
          hold(
            `<figure class="diagram-container ascii-diagram-figure">` +
              `<pre class="ascii-diagram-box">${escapeHtml(boxBuf.join('\n'))}</pre>` +
              `<figcaption class="figure-caption"><strong>Fig. ${fnum}.</strong> ${escapeHtml(cap)}.</figcaption>` +
              `</figure>`
          ).trim()
        );
      } else if (boxBuf.length > 0) {
        rebuilt.push(...boxBuf);
      }
      boxBuf = [];
    };
    for (const ln of lines) {
      if (/[┌─┐│└┘├┤┬┴┼]/.test(ln) && !ln.includes('@@IEEE_TOK_')) {
        boxBuf.push(ln);
      } else {
        if (boxBuf.length > 0) flushBox();
        rebuilt.push(ln);
      }
    }
    if (boxBuf.length > 0) flushBox();
    text = rebuilt.join('\n');
  }

  // Markdown pipe-tables with optional Table I: title line above
  {
    const lines = text.split('\n');
    const rebuilt: string[] = [];
    let tblBuf: string[] = [];
    let pendingCap = '';
    const flushTbl = () => {
      if (tblBuf.length >= 2) {
        const roman = PaperValidationService.toRoman(counters.table++);
        rebuilt.push(hold(renderMarkdownTableToIEEEHtml(tblBuf, pendingCap, roman)).trim());
      } else if (tblBuf.length > 0) {
        rebuilt.push(...tblBuf);
      }
      tblBuf = [];
      pendingCap = '';
    };
    for (let i = 0; i < lines.length; i++) {
      const tr = lines[i].trim();
      if (tblBuf.length === 0 && /^\*{0,2}Table\s+[IVXLCDM\d]*\s*[:.\-\u2014]/i.test(tr)) {
        const nextLine = (lines[i + 1] || '').trim() || (lines[i + 2] || '').trim();
        if (nextLine.startsWith('|') && nextLine.endsWith('|')) {
          pendingCap = tr.replace(/\*/g, '');
          continue;
        }
      }
      if (tr.startsWith('|') && tr.endsWith('|')) {
        tblBuf.push(tr);
      } else {
        if (tblBuf.length > 0) flushTbl();
        rebuilt.push(lines[i]);
      }
    }
    if (tblBuf.length > 0) flushTbl();
    text = rebuilt.join('\n');
  }

  // Subheadings H3 / H4 (convert IEEE numbered or 3.1 style -> A. / 1))
  let alphaIdx = 1;
  text = text.replace(/^(?:###|<h3[^>]*>)\s*(.+?)(?:<\/h3>)?$/gim, (_m, titleRaw) => {
    const clean = String(titleRaw).replace(/<[^>]+>/g, '').replace(/^#+\s*/, '').trim();
    const mLetter = clean.match(/^([A-Z])\.\s+(.*)$/);
    const mNum = clean.match(/^\d+\.(\d+)\.?\s+(.*)$/);
    const headingText = mLetter
      ? `${mLetter[1]}. ${mLetter[2]}`
      : mNum
      ? `${String.fromCharCode(64 + (parseInt(mNum[1], 10) || alphaIdx++))}. ${mNum[2]}`
      : `${String.fromCharCode(64 + alphaIdx++)}. ${clean}`;
    return hold(`<h3>${headingText}</h3>`);
  });
  text = text.replace(/^(?:####|<h4[^>]*>)\s*(.+?)(?:<\/h4>)?$/gim, (_m, titleRaw) => {
    const clean = String(titleRaw).replace(/<[^>]+>/g, '').replace(/^#+\s*/, '').trim();
    return hold(`<h4>${clean}</h4>`);
  });

  // Markdown inline bold/italic/code & images
  text = text
    .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_m, alt, url) => {
      const fnum = counters.fig++;
      return hold(
        `<figure class="paper-figure"><img src="${escapeHtml(url.trim())}" alt="${escapeHtml(alt)}" /><figcaption class="figure-caption"><strong>Fig. ${fnum}.</strong> ${escapeHtml(alt || 'System diagram')}.</figcaption></figure>`
      );
    })
    .replace(/\*\*\*([^*]+)\*\*\*/g, '<strong><em>$1</em></strong>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/(?<!\*)\*([^*\n<]+)\*(?!\*)/g, '<em>$1</em>')
    .replace(/`([^`\n]+)`/g, '<code>$1</code>');

  // Split by paragraphs cleanly while preserving existing HTML blocks & tokens in place
  const chunks = text
    .split(/\n{2,}/)
    .map((c) => c.trim())
    .filter(Boolean);

  const outParts: string[] = [];
  for (const chunk of chunks) {
    if (/^@@IEEE_TOK_\d+@@$/.test(chunk)) {
      outParts.push(chunk);
      continue;
    }
    if (/^<(?:p|h[1-6]|ul|ol|div|figure|table|section|blockquote)\b/i.test(chunk)) {
      outParts.push(chunk);
      continue;
    }
    const lines = chunk.split('\n').map((l) => l.trim()).filter(Boolean);
    const bulletLines = lines.filter((l) => /^(?:[-*•]|\d+[.)])\s+/.test(l));
    if (bulletLines.length >= 2 && bulletLines.length >= lines.length - 1) {
      const isOrdered = /^\d+[.)]\s+/.test(bulletLines[0]);
      const tag = isOrdered ? 'ol' : 'ul';
      const items = bulletLines
        .map((l) => `<li>${l.replace(/^(?:[-*•]|\d+[.)])\s+/, '')}</li>`)
        .join('');
      outParts.push(`<${tag}>${items}</${tag}>`);
      continue;
    }
    const flat = lines.join(' ').replace(/\s+/g, ' ').trim();
    if (!flat) continue;
    const isIntro = !isFirstIntroParagraph.used && /introduction/i.test(sectionTitle);
    if (isIntro) {
      isFirstIntroParagraph.used = true;
      outParts.push(`<p class="ieee-intro-first">${flat}</p>`);
    } else {
      outParts.push(`<p>${flat}</p>`);
    }
  }

  let html = outParts.join('\n');
  for (let i = tokens.length - 1; i >= 0; i--) {
    html = html
      .replace(`@@IEEE_TOK_${i}@@`, () => tokens[i])
      .replace(`@@IEEE_INL_${i}@@`, () => tokens[i]);
  }
  return html;
}

export function renderIEEEPublicationHTML(
  input: IEEERenderInput,
  options: {
    publicationType?: string;
    katexStyleBlock?: string;
    baseHref?: string;
  } = {}
): string {
  const pubType = (options.publicationType || 'ieee_conference').toLowerCase();
  const isJournalLike = pubType.includes('journal') || pubType.includes('transactions');
  const isAccess = pubType.includes('access');

  const rawTitle = String(input.title || 'Academic Synthesis Paper')
    .replace(/\t+/g, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^(?:Optimizing Research:\s*)+/i, '')
    .trim();

  const normalized = PaperValidationService.normalizeManuscript(
    rawTitle,
    (input.sections || []).map((s) => ({
      title: String(s.heading || s.title || '').replace(/^#+\s*/, '').trim(),
      content: String(s.content || ''),
    })),
    (input.references || []).map((r) =>
      typeof r === 'string' ? r : (r.ieee || r.apa || r.title || '')
    )
  );

  const counters = { fig: 1, table: 1, eq: 1 };
  const isFirstIntroParagraph = { used: false };

  const sectionsHtml = normalized.sections
    .map((sec) => {
      const heading = escapeHtml(sec.heading || sec.title.toUpperCase());
      const body = renderMarkdownOrHtmlSectionBody(sec.content, sec.title, counters, isFirstIntroParagraph);
      return `<h2 class="ieee-sec">${heading}</h2>\n${body}`;
    })
    .join('\n');

  const refsHtml =
    normalized.references.length > 0
      ? `<div class="references-section">\n<h2 class="ieee-sec ieee-unnumbered">REFERENCES</h2>\n` +
        normalized.references
          .map((ref, idx) => {
            const cleanRef = ref
              .replace(/https?:\/\/[^\s)]*r2\.cloudflarestorage\.com[^\s)]*/gi, '')
              .replace(/^\[\d+\]\s*/, '')
              .trim();
            return `<div class="bibliography-entry">[${idx + 1}] ${escapeHtml(cleanRef)}</div>`;
          })
          .join('\n') +
        `\n</div>`
      : '';

  const authors =
    input.authors && input.authors.length > 0
      ? input.authors
      : [
          {
            name: 'ResearcherGPT Manuscript Author',
            department: 'Department of Computer Science and Engineering',
            affiliation: 'ResearcherGPT Academic Workspace',
            email: 'author@institution.edu',
          },
        ];

  const authorsHtml = authors
    .map(
      (a) =>
        `<div class="ieee-author-col">` +
        `<div class="ieee-author-name">${escapeHtml(a.name)}</div>` +
        (a.department ? `<div class="ieee-author-aff">${escapeHtml(a.department)}</div>` : '') +
        (a.affiliation ? `<div class="ieee-author-aff">${escapeHtml(a.affiliation)}</div>` : '') +
        (a.email ? `<div class="ieee-author-aff">${escapeHtml(a.email)}</div>` : '') +
        `</div>`
    )
    .join('');

  const absClean = (normalized.abstract || '')
    .replace(/^(?:abstract)\s*[:.—-]?\s*/i, '')
    .trim();
  const kwClean = (normalized.keywords || '')
    .replace(/^(?:keywords|index terms)\s*[:.—-]?\s*/i, '')
    .split(/[,;]/)
    .map((k) => k.trim().replace(/\.+$/, ''))
    .filter((k) => k && !(k.length > 48 && rawTitle.toLowerCase().includes(k.toLowerCase())))
    .slice(0, 8)
    .join(', ');

  const runningHeaderCss = isJournalLike
    ? `@page { size: letter; margin: 0.75in 0.625in 0.95in 0.625in;
        @top-left { content: "IEEE MANUSCRIPT"; font-family: 'Liberation Serif', 'Times New Roman', serif; font-size: 7.5pt; color: #333; }
        @top-right { content: counter(page); font-family: 'Liberation Serif', 'Times New Roman', serif; font-size: 8pt; color: #333; }
       }
       @page :first { @top-left { content: none; } @top-right { content: none; } }`
    : `@page { size: letter; margin: 0.75in 0.625in 0.95in 0.625in; }`;

  const serifFamily = `'Liberation Serif', 'Nimbus Roman', 'Times New Roman', Times, 'DejaVu Serif', Georgia, serif`;

  return `<!doctype html>
<html>
<head>
  <meta charset="utf-8" />
  <title>${escapeHtml(normalized.title)}</title>
  ${options.baseHref ? `<base href="${options.baseHref}">` : ''}
  ${options.katexStyleBlock || '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.css">'}
  <style>
    ${runningHeaderCss}
    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      padding: 0;
      background: #ffffff;
      color: #000000;
      font-family: ${serifFamily};
      font-size: 10pt;
      line-height: 1.18;
      -webkit-font-smoothing: antialiased;
    }
    .ieee-title {
      font-size: 24pt;
      font-weight: normal;
      line-height: 1.15;
      text-align: center;
      margin: 0 0 12pt 0;
      color: ${isAccess ? '#00629b' : '#000000'};
    }
    .ieee-authors {
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      gap: 14pt;
      margin: 0 0 16pt 0;
      text-align: center;
    }
    .ieee-author-col {
      min-width: 140pt;
      max-width: 240pt;
    }
    .ieee-author-name {
      font-size: 11pt;
      font-weight: normal;
      margin-bottom: 2pt;
    }
    .ieee-author-aff {
      font-size: 9pt;
      font-style: italic;
      line-height: 1.2;
      color: #111;
    }
    .ieee-body {
      column-count: 2;
      column-gap: 0.24in;
      column-fill: auto;
      text-align: justify;
      text-justify: inter-word;
      hyphens: auto;
    }
    .ieee-abstract-block {
      margin: 0 0 10pt 0;
    }
    .ieee-abstract-p, .ieee-keywords-p {
      font-size: 9pt;
      font-weight: bold;
      line-height: 1.18;
      text-indent: 0 !important;
      margin: 0 0 5pt 0;
      text-align: justify;
    }
    .ieee-abstract-p em, .ieee-keywords-p em {
      font-style: italic;
      font-weight: bold;
    }
    h2.ieee-sec {
      font-size: 10pt;
      font-weight: normal;
      font-variant: small-caps;
      text-transform: uppercase;
      text-align: center;
      letter-spacing: 0.4px;
      margin: 12pt 0 5pt 0;
      break-after: avoid-column;
      page-break-after: avoid;
    }
    h3 {
      font-size: 10pt;
      font-weight: normal;
      font-style: italic;
      text-align: left;
      margin: 9pt 0 3pt 0;
      break-after: avoid-column;
      page-break-after: avoid;
    }
    h4 {
      font-size: 10pt;
      font-weight: normal;
      font-style: italic;
      text-indent: 1pc;
      margin: 6pt 0 2pt 0;
      break-after: avoid-column;
    }
    p {
      margin: 0 0 3pt 0;
      text-indent: 1pc;
      text-align: justify;
      line-height: 1.18;
      orphans: 2;
      widows: 2;
    }
    p.ieee-intro-first {
      text-indent: 0 !important;
    }
    p.ieee-intro-first::first-letter {
      float: left;
      font-size: 27pt;
      line-height: 0.84;
      padding-right: 4pt;
      padding-top: 1pt;
      font-weight: normal;
    }
    ul, ol {
      margin: 4pt 0 6pt 0;
      padding-left: 16pt;
    }
    li {
      margin-bottom: 2.5pt;
      text-align: justify;
    }
    .ieee-table-container {
      width: 100%;
      margin: 9pt 0 11pt 0;
      break-inside: avoid-column;
      page-break-inside: avoid;
    }
    [data-span-mode="wide"] {
      column-span: all !important;
      -webkit-column-span: all !important;
      width: 100% !important;
      margin: 10pt 0 !important;
    }
    .table-caption {
      text-align: center;
      text-transform: uppercase;
      font-size: 8pt;
      line-height: 1.25;
      margin-bottom: 4pt;
      break-after: avoid;
    }
    .table-num {
      display: block;
      font-weight: normal;
      letter-spacing: 0.5px;
    }
    .table-title {
      display: block;
    }
    table.ieee-booktabs, table {
      width: 100%;
      border-collapse: collapse;
      border-top: 1.3pt solid #000 !important;
      border-bottom: 1.3pt solid #000 !important;
      border-left: none !important;
      border-right: none !important;
      font-size: 7.5pt;
      line-height: 1.2;
      table-layout: fixed;
      word-wrap: break-word;
      overflow-wrap: anywhere;
    }
    table[data-span-mode="wide"] {
      table-layout: auto;
    }
    thead th, th {
      border: none !important;
      border-bottom: 0.75pt solid #000 !important;
      padding: 3pt 4pt;
      text-align: left;
      font-weight: bold;
      background: transparent !important;
    }
    tbody td, td {
      border: none !important;
      padding: 2.5pt 4pt;
      vertical-align: top;
      text-align: left;
      background: transparent !important;
    }
    figure, .paper-figure, .diagram-container {
      width: 100%;
      margin: 9pt auto 11pt auto;
      text-align: center;
      break-inside: avoid-column;
      page-break-inside: avoid;
    }
    figure img, .paper-figure img, .diagram-container img {
      max-width: 100%;
      max-height: 240pt;
      height: auto;
      display: block;
      margin: 0 auto;
    }
    figcaption, .figure-caption {
      font-size: 8pt;
      line-height: 1.22;
      text-align: justify;
      text-indent: 0 !important;
      margin-top: 5pt;
      color: #000;
    }
    pre.ascii-diagram-box {
      font-family: 'Liberation Mono', 'Courier New', monospace;
      font-size: 6pt;
      line-height: 1.15;
      white-space: pre;
      overflow-x: hidden;
      text-align: left;
      background: #fafafa;
      border: 0.75pt solid #cccccc;
      padding: 5pt;
      margin: 0 auto;
      max-width: 100%;
    }
    .ieee-equation-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6pt;
      margin: 7pt 0;
      width: 100%;
      break-inside: avoid-column;
    }
    .ieee-equation-math {
      flex: 1;
      min-width: 0;
      text-align: center;
      font-size: 8.5pt;
      overflow-x: visible;
    }
    .ieee-equation-math .katex-display {
      margin: 0 !important;
      max-width: 100% !important;
    }
    .ieee-equation-math .katex-display > .katex,
    .ieee-equation-math .katex-html {
      white-space: normal !important;
      max-width: 100% !important;
      line-height: 1.45 !important;
    }
    .ieee-equation-num {
      font-size: 9.5pt;
      white-space: nowrap;
    }
    .references-section {
      margin-top: 10pt;
    }
    .bibliography-entry {
      font-size: 8pt;
      line-height: 1.2;
      text-align: justify;
      padding-left: 1.5em;
      text-indent: -1.5em;
      margin-bottom: 3pt;
      break-inside: avoid-column;
    }
  </style>
</head>
<body>
  <h1 class="ieee-title">${escapeHtml(normalized.title)}</h1>
  <div class="ieee-authors">${authorsHtml}</div>
  <div class="ieee-body">
    ${
      absClean || kwClean
        ? `<div class="ieee-abstract-block">` +
          (absClean ? `<p class="ieee-abstract-p"><em>Abstract</em>—${escapeHtml(absClean)}</p>` : '') +
          (kwClean ? `<p class="ieee-keywords-p"><em>Index Terms</em>—${escapeHtml(kwClean)}</p>` : '') +
          `</div>`
        : ''
    }
    ${sectionsHtml}
    ${refsHtml}
  </div>
  <script>
    (function () {
      function finish() {
        try {
          if (typeof window.renderMathInElement === 'function') {
            window.renderMathInElement(document.body, {
              delimiters: [
                { left: '$$', right: '$$', display: true },
                { left: '$', right: '$', display: false },
                { left: '\\\\(', right: '\\\\)', display: false },
                { left: '\\\\[', right: '\\\\]', display: true }
              ],
              throwOnError: false
            });
          }
        } catch (e) {}
        window.__exportPipelineDone = true;
      }
      if (document.readyState === 'complete') {
        finish();
      } else {
        window.addEventListener('load', finish);
      }
    })();
  </script>
</body>
</html>`;
}
