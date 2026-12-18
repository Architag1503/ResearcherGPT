"""Local LaTeX & BibTeX Compilation Manager (Tectonic-first, pdflatex+bibtex fallback)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from .template_manager import get_template_class_paths


@dataclass
class CompilationResult:
    success: bool
    pdf_bytes: Optional[bytes]
    log_text: str
    engine: str
    errors: List[str]


def locate_tex_compiler() -> Tuple[Optional[str], Optional[Path]]:
    """Locate working local LaTeX engine (`tectonic` or `pdflatex`)."""
    repo_root = Path(__file__).resolve().parent.parent.parent.parent
    candidates = [
        repo_root / "tectonic_bin" / "tectonic.exe",
        repo_root / "tectonic_bin" / "tectonic",
        Path("tectonic_bin/tectonic.exe"),
        Path("tectonic_bin/tectonic"),
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return "tectonic", cand.resolve()

    which_tectonic = shutil.which("tectonic")
    if which_tectonic:
        return "tectonic", Path(which_tectonic)

    which_latexmk = shutil.which("latexmk")
    if which_latexmk:
        return "latexmk", Path(which_latexmk)

    which_pdflatex = shutil.which("pdflatex")
    if which_pdflatex:
        return "pdflatex", Path(which_pdflatex)

    return None, None


def _stage_build_workspace(
    workdir: Path,
    latex_source: str,
    bib_source: str = "",
    asset_files: Optional[Dict[str, Path]] = None,
) -> Path:
    """Copy official IEEEtran class/bst files, images, main.tex, and references.bib into workdir."""
    for tpl_path in get_template_class_paths():
        shutil.copy2(tpl_path, workdir / tpl_path.name)

    if asset_files:
        for dest_name, src_path in asset_files.items():
            if src_path.exists() and src_path.is_file():
                target = workdir / dest_name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_path, target)

    if bib_source.strip():
        (workdir / "references.bib").write_text(bib_source, encoding="utf-8")

    tex_path = workdir / "main.tex"
    tex_path.write_text(latex_source, encoding="utf-8")
    return tex_path


def compile_latex_locally(
    latex_source: str,
    bib_source: str = "",
    asset_files: Optional[Dict[str, Path]] = None,
    *,
    preferred_engine: str = "auto",
    timeout_sec: int = 90,
) -> CompilationResult:
    """
    Compile LaTeX + BibTeX into PDF bytes using Tectonic or pdflatex/latexmk with full log capture.
    """
    engine, bin_path = locate_tex_compiler()
    if preferred_engine in ("pdflatex", "latexmk") and shutil.which(preferred_engine):
        engine = preferred_engine
        bin_path = Path(shutil.which(preferred_engine))

    if not engine or not bin_path:
        return CompilationResult(
            success=False,
            pdf_bytes=None,
            log_text="",
            engine="none",
            errors=["No local LaTeX compiler (tectonic, latexmk, or pdflatex) is available in this environment."],
        )

    with tempfile.TemporaryDirectory(prefix="formatex_build_") as tmp:
        workdir = Path(tmp)
        tex_path = _stage_build_workspace(workdir, latex_source, bib_source=bib_source, asset_files=asset_files)

        env = os.environ.copy()
        # Ensure Windows Tectonic locates cached bundle cleanly if run from service subprocess
        if os.name == "nt" and not env.get("LOCALAPPDATA"):
            home = Path.home()
            env["LOCALAPPDATA"] = str(home / "AppData" / "Local")

        combined_logs: List[str] = []
        pdf_path = workdir / "main.pdf"

        if engine == "tectonic":
            # Try strictly cached first (`-C`) for zero-latency deterministic builds; retry without `-C` only if cache missing
            cmd_cached = [str(bin_path), "-C", "--keep-logs", "-p", "-o", str(workdir), str(tex_path)]
            proc = subprocess.run(
                cmd_cached,
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            combined_logs.append(proc.stdout or "")
            combined_logs.append(proc.stderr or "")

            if proc.returncode != 0 and any(
                k in (proc.stderr or "").lower()
                for k in ("dns error", "cached", "not found", "not loadable")
            ):
                # Only fallback to network bundle fetch if cache didn't contain resource yet
                cmd_online = [str(bin_path), "--keep-logs", "-p", "-o", str(workdir), str(tex_path)]
                proc = subprocess.run(
                    cmd_online,
                    cwd=str(workdir),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_sec,
                )
                combined_logs.append(proc.stdout or "")
                combined_logs.append(proc.stderr or "")

        elif engine == "latexmk":
            proc = subprocess.run(
                [str(bin_path), "-pdf", "-interaction=nonstopmode", "-halt-on-error", tex_path.name],
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            combined_logs.extend([proc.stdout or "", proc.stderr or ""])

        else:
            # Classic pdflatex + bibtex sequence (max 3 passes)
            bib_bin = shutil.which("bibtex")
            subprocess.run(
                [str(bin_path), "-interaction=nonstopmode", tex_path.name],
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            if bib_bin and bib_source.strip():
                subprocess.run(
                    [bib_bin, "main"],
                    cwd=str(workdir),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_sec,
                )
            subprocess.run(
                [str(bin_path), "-interaction=nonstopmode", tex_path.name],
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            proc = subprocess.run(
                [str(bin_path), "-interaction=nonstopmode", tex_path.name],
                cwd=str(workdir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
            combined_logs.extend([proc.stdout or "", proc.stderr or ""])

        log_file = workdir / "main.log"
        blg_file = workdir / "main.blg"
        # Prefer final-pass main.log when produced so early Pass-1 BibTeX warnings don't pollute final validation
        if log_file.exists():
            final_logs: List[str] = [log_file.read_text(encoding="utf-8", errors="replace")]
            if blg_file.exists():
                final_logs.append(blg_file.read_text(encoding="utf-8", errors="replace"))
            if pdf_path.exists() and pdf_path.stat().st_size > 1000:
                full_log = "\n".join(final_logs)
            else:
                full_log = "\n".join(x for x in (final_logs + combined_logs) if x)
        else:
            full_log = "\n".join(x for x in combined_logs if x)
        if pdf_path.exists() and pdf_path.stat().st_size > 1000:
            return CompilationResult(
                success=True,
                pdf_bytes=pdf_path.read_bytes(),
                log_text=full_log,
                engine=engine,
                errors=[],
            )

        fatal = re.findall(r"^(?:!|error:).*", full_log, flags=re.M)
        return CompilationResult(
            success=False,
            pdf_bytes=None,
            log_text=full_log,
            engine=engine,
            errors=fatal[:10] or ["LaTeX compilation produced no valid PDF output."],
        )
