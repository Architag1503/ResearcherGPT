# ResearcherGPT — Permanent IEEE Formatting & Validation Engine Architecture

## 1. Design Philosophy
IEEE formatting is enforced **programmatically at template-compilation and PDF-inspection time**, rather than relying on an LLM to remember typesetting macros or margins. Content generation produces or normalizes into a typed intermediate representation (`PaperContent`), which is then rendered exclusively by trusted official `IEEEtran` profiles, compiled locally via Tectonic/pdfLaTeX + BibTeX, verified with PyMuPDF/pdfplumber + compiler log diagnostics, and boundedly auto-corrected if layout overflow occurs.

---

## 2. Module Layout (`ai-service/formatex/`)

```text
ai-service/formatex/
├── templates/ieee/
│   ├── IEEEtran.cls            # Official CTAN IEEEtran V1.8b
│   ├── IEEEtran.bst            # Official IEEEtran BibTeX V1.14
│   ├── conference/bare_conf.tex
│   ├── journal/bare_jrnl.tex
│   ├── transactions/bare_jrnl_compsoc.tex
│   └── access/                 # Optional proprietary ieeeaccess.cls location
├── profiles/
│   ├── ieee_conference.yaml    # \documentclass[conference]{IEEEtran}
│   ├── ieee_journal.yaml       # \documentclass[journal]{IEEEtran}
│   ├── ieee_transactions.yaml  # \documentclass[10pt,journal,compsoc]{IEEEtran}
│   └── ieee_access.yaml        # ieeeaccess (honest fallback status if absent)
├── engine/
│   ├── schema.py               # PaperContent IR, CheckStatus, IEEEValidationReport
│   ├── template_manager.py     # Profile resolution (strict ambiguity check vs legacy warn)
│   ├── document_normalizer.py  # HTML/Markdown/DB dict -> PaperContent + override stripping
│   ├── latex_generator.py      # Deterministic profile rendering & escaping
│   ├── bibliography_manager.py # Grounded BibTeX generation & [n] -> \cite{} linkage
│   ├── figure_manager.py       # Mermaid/ASCII -> TikZ, bottom captions, asset resolution
│   ├── table_manager.py        # Booktabs + tabularx column wrapping, top captions, table*
│   ├── equation_manager.py     # AMS equation & wide single-column aligned splitting
│   ├── compilation_manager.py  # Tectonic (-C offline-first) / latexmk / pdflatex+bibtex
│   ├── pdf_validator.py        # PyMuPDF + pdfplumber post-compile verification
│   ├── layout_validator.py     # Source + log + PDF orchestrator
│   ├── auto_corrector.py       # Bounded retry loop (max 3 passes, zero content loss)
│   └── validation_report.py    # Explicit PASS / FAIL / WARNING / NOT_APPLICABLE report
├── validators/                 # 10 single-responsibility validators
└── tests/                      # 7 regression modules (19 unit & E2E PDF tests)
```

---

## 3. Pipeline Execution Flow

```text
Structured / Legacy / HTML Manuscript
  │
  ▼
template_manager.resolve_ieee_profile(publication_type)
  ├─ Explicit: ieee_conference | ieee_journal | ieee_transactions | ieee_access
  └─ strict=True on bare "IEEE" -> AmbiguousProfileError (requests subtype)
  │
  ▼
document_normalizer.normalize_to_paper_content()
  ├─ Strips unauthorized overrides (\usepackage{geometry}, \geometry{}, \fontsize, negative \vspace)
  ├─ Parses Abstract, Index Terms, hierarchical sections, tables, equations, figures, bibliography
  └─ Maps numeric `[n]` citations cleanly without fabricating metadata or DOIs
  │
  ▼
latex_generator.generate_ieee_latex()  ──► main.tex + references.bib + embedded images
  │
  ▼
compilation_manager.compile_latex_locally()  ──► Tectonic 0.15.0 / pdfLaTeX + BibTeX
  │
  ▼
layout_validator.run_full_ieee_validation()
  ├─ Source checks: Document Class, Typography Overrides, Headings, Tables, Equations, Figures, Refs
  ├─ Compiler log check (final-pass main.log): Overfull \hbox/\vbox, Undefined citations, Missing glyphs
  └─ PDF inspection (PyMuPDF + pdfplumber): US Letter (612x792pt), Margin bounds, 2-Column flow, Span overlap, Blanks
  │
  ▼
auto_corrector.compile_and_validate_ieee(max_retries=3)
  ├─ Safe fixes on overflow: promote table->table*, split wide equations, clamp diagram size, fix glyphs
  └─ Emits explicit PASS / FAIL / WARNING / NOT_APPLICABLE validation report
```

---

## 4. API & Frontend Integration
- **FastAPI (`ai-service/main.py`)**:
  - `GET /api/formatex/ieee/profiles` — lists supported profiles and active fallback status.
  - `POST /api/formatex/ieee/build` — runs full IR normalization, LaTeX/BibTeX build, TeX compile, PyMuPDF validation, and bounded retries (`pdfBase64`, `filePath`, `latex`, `bibtex`, `validationReport`).
  - `/api/formatex/format`, `/api/formatex/compile`, `/api/formatex/validate`, `/api/formatex/compliance` updated with IEEE profile enforcement while preserving ACM, Springer, Elsevier, Harvard, and APA workflows.
- **Express (`server/`)**:
  - `POST /api/projects/:projectId/export-pdf` prioritizes validated IEEE TeX compilation (`X-IEEE-Validation-Status`, `X-IEEE-Profile`, `X-IEEE-Compiler` headers) and returns structured `422` errors when TeX layout validation fails rather than silently masquerading an invalid layout.
  - `POST /api/projects/:projectId/validate-ieee` runs pre-export IEEE validation.
- **Next.js (`client/src/app/projects/[projectId]/page.tsx`)**:
  - Exposes IEEE publication profile selector (`Conference`, `Journal`, `Transactions`, `Access`), live `Validate IEEE` inspection button, and structured per-category `PASS/FAIL/WARNING/NOT_APPLICABLE` report banner.

---

## 5. Deployment Requirements
- **Windows / Local Dev**: Uses bundled `tectonic_bin/tectonic.exe` (0.15.0) + official CTAN `IEEEtran.cls` / `IEEEtran.bst` stored in `ai-service/formatex/templates/ieee/`.
- **Docker (`ai-service/Dockerfile`)**: Installs `texlive-latex-base`, `texlive-publishers`, `texlive-science`, `texlive-latex-extra`, and `texlive-fonts-recommended` alongside Python `PyMuPDF`, `pdfplumber`, `PyYAML`, and `pydantic`.
- **Validation Guarantee**: `validation_report.py` never outputs `PASS` for `compilation_status` or PDF geometry/column checks unless local TeX compilation and PyMuPDF inspection actually executed. Passing internal validation does not claim official IEEE editorial acceptance.
