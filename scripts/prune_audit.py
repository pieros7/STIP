#!/usr/bin/env python3
"""Auditoría determinista de sobreingeniería para STIP (multi-OS, stdlib pura)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

STATE_FILENAME = "stip.state.json"
MAX_SCAN_BYTES = 256 * 1024

DEP_MANIFESTS = {
    "go.mod",
    "go.sum",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "Cargo.toml",
    "Cargo.lock",
    "pyproject.toml",
    "requirements.txt",
    "poetry.lock",
    "uv.lock",
    "Pipfile",
    "Pipfile.lock",
}

LOCK_FILES = {
    "go.sum",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "bun.lock",
    "bun.lockb",
    "Cargo.lock",
    "poetry.lock",
    "uv.lock",
    "Pipfile.lock",
}

DOC_EXTENSIONS = {".md", ".mdx", ".txt", ".rst"}

ABSTRACTION_RE = re.compile(
    r"\b(?:interface|abstract\s+class|trait|Protocol)\b|"
    r"(?:Factory|Manager|Provider|Adapter|Wrapper|Repository|ServiceImpl)\b"
)
DEFERRED_RE = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b", re.IGNORECASE)
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def run_git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def get_repo_paths() -> tuple[Path, Path]:
    cwd = Path.cwd()
    top = run_git(["rev-parse", "--show-toplevel"], cwd)
    gdir = run_git(["rev-parse", "--git-dir"], cwd)
    if top.returncode != 0 or gdir.returncode != 0:
        print("ERROR: Este script debe ejecutarse dentro de un repositorio Git.", file=sys.stderr)
        sys.exit(2)
    repo_root = Path(top.stdout.strip()).resolve()
    git_dir_raw = Path(gdir.stdout.strip())
    git_dir = git_dir_raw if git_dir_raw.is_absolute() else (cwd / git_dir_raw).resolve()
    return repo_root, git_dir


def to_exclude_pathspec(pattern: str) -> str:
    is_glob = any(ch in pattern for ch in "*?[")
    return f":(exclude,glob){pattern}" if is_glob else f":(exclude){pattern}"


def to_rel_posix(path: Path, repo_root: Path) -> str | None:
    try:
        return path.resolve().relative_to(repo_root).as_posix()
    except ValueError:
        return None


def extract_section(spec_path: Path, heading_pattern: str, missing_msg: str) -> str:
    if not spec_path.exists():
        return f"({spec_path.name} no encontrado)"
    lines = spec_path.read_text(encoding="utf-8", errors="replace").splitlines()
    captured: list[str] = []
    target_level: int | None = None

    for line in lines:
        match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if match:
            level, title = len(match.group(1)), match.group(2)
            if target_level is None and re.search(heading_pattern, title, re.IGNORECASE):
                target_level = level
                captured.append(line)
                continue
            if target_level is not None and level <= target_level:
                break
        if target_level is not None:
            captured.append(line)

    return "\n".join(captured).strip() or missing_msg


def collect_diff_added_lines(repo_root: Path, base_commit: str, exclude_specs: list[str]) -> list[tuple[str, int, str]]:
    res = run_git(["diff", "-U0", "--no-color", base_commit, "--", ".", *exclude_specs], repo_root)
    added: list[tuple[str, int, str]] = []
    current_file: str | None = None
    line_no = 0

    for line in res.stdout.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        if line.startswith("+++ /dev/null"):
            current_file = None
            continue
        hunk = HUNK_RE.match(line)
        if hunk:
            line_no = int(hunk.group(1))
            continue
        if current_file and line.startswith("+") and not line.startswith("+++"):
            if Path(current_file).suffix.lower() not in DOC_EXTENSIONS:
                added.append((current_file, line_no, line[1:]))
            line_no += 1

    return added


def collect_untracked_lines(repo_root: Path, rel_files: list[str]) -> list[tuple[str, int, str]]:
    added: list[tuple[str, int, str]] = []
    for rel in rel_files:
        if Path(rel).suffix.lower() in DOC_EXTENSIONS:
            continue
        path = repo_root / rel
        if not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:8192]:
            continue
        text = raw.decode("utf-8", errors="replace")
        for idx, line in enumerate(text.splitlines(), start=1):
            added.append((rel, idx, line))
    return added


def print_findings(title: str, ok_msg: str, hits: list[tuple[str, int, str]], limit: int = 20) -> None:
    if not hits:
        print(ok_msg)
        return
    print(title)
    for file_path, line_no, content in hits[:limit]:
        print(f"  {file_path}:{line_no}: {content.strip()}")
    if len(hits) > limit:
        print(f"  ... (+{len(hits) - limit} coincidencias más)")


def print_cold_diff(
    repo_root: Path,
    base_commit: str,
    exclude_specs: list[str],
    untracked_files: list[str],
    max_lines: int,
) -> None:
    print("\n=== 5. PAQUETE DE DIFF PARA REVISIÓN EN FRÍO ===")
    lock_excludes = [f":(exclude,glob)**/{name}" for name in sorted(LOCK_FILES)]
    diff_res = run_git(
        ["diff", "--no-color", base_commit, "--", ".", *exclude_specs, *lock_excludes],
        repo_root,
    )
    chunks: list[str] = []
    if diff_res.stdout.strip():
        chunks.extend(diff_res.stdout.splitlines())

    for rel in untracked_files:
        if Path(rel).name in LOCK_FILES:
            continue
        path = repo_root / rel
        if not path.is_file():
            continue
        try:
            if path.stat().st_size > MAX_SCAN_BYTES:
                chunks.append(f"--- [ARCHIVO NUEVO OMITIDO POR TAMAÑO]: {rel} ---")
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\x00" in raw[:8192]:
            chunks.append(f"--- [ARCHIVO NUEVO BINARIO]: {rel} ---")
            continue
        chunks.append(f"--- /dev/null\n+++ b/{rel} (archivo nuevo)")
        for line in raw.decode("utf-8", errors="replace").splitlines():
            chunks.append(f"+{line}")

    if not chunks:
        print("(Sin diff de código fuera de tests)")
        return

    if len(chunks) > max_lines:
        for line in chunks[:max_lines]:
            print(line)
        print(
            f"\n... [DIFF TRUNCADO: {len(chunks) - max_lines} líneas restantes. "
            "Inspecciona los archivos listados en la sección 2 si necesitas ver el resto.]"
        )
    else:
        for line in chunks:
            print(line)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Auditoría determinista de sobreingeniería para STIP.")
    parser.add_argument(
        "--with-diff",
        action="store_true",
        help="Incluye el diff de código y archivos nuevos (sin tests ni lockfiles) para revisión en contexto frío.",
    )
    parser.add_argument(
        "--max-diff-lines",
        type=int,
        default=300,
        help="Límite de líneas al imprimir el diff con --with-diff (por defecto 300).",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    repo_root, git_dir = get_repo_paths()
    state_file = git_dir / STATE_FILENAME
    if not state_file.exists():
        print("ERROR: No hay sesión activa de stip.", file=sys.stderr)
        sys.exit(2)

    state = json.loads(state_file.read_text(encoding="utf-8"))
    if not state.get("green"):
        print("ERROR: No se puede auditar en rojo. Pon los tests en verde con loop_guard.py check.", file=sys.stderr)
        sys.exit(1)

    base = state["base_commit"]
    exclude_specs = [to_exclude_pathspec(p) for p in [*state["test_paths"], "**/__pycache__/**", "**/*.py[co]"]]
    global_spec = Path(state["spec_path"])
    mini_spec = Path(state["mini_spec_path"]) if state.get("mini_spec_path") else None

    print("=== 1. NON-GOALS, RNF Y ALCANCE ===")
    print(f"--- Non-Goals globales ({global_spec.name}) ---")
    print(extract_section(global_spec, r"non[-\s]?goals", "(Sin sección 'Non-Goals' en el spec general)"))
    global_rnf = extract_section(global_spec, r"(?:requisitos\s+no\s+funcionales|\bRNF\b)", "")
    if global_rnf:
        print(f"\n--- RNF globales verificables ({global_spec.name}) ---")
        print(global_rnf)

    if mini_spec:
        print(f"\n--- Non-Goals locales ({mini_spec.name}) ---")
        print(extract_section(mini_spec, r"non[-\s]?goals", "(Sin sección 'Non-Goals' en la mini-spec)"))
        local_rnf = extract_section(mini_spec, r"(?:requisitos\s+no\s+funcionales|\bRNF\b)", "")
        if local_rnf:
            print(f"\n--- RNF locales verificables ({mini_spec.name}) ---")
            print(local_rnf)
        deps_auth = extract_section(mini_spec, r"dependencias.*autorizadas", "")
        if deps_auth:
            print(f"\n--- Dependencias autorizadas ({mini_spec.name}) ---")
            print(deps_auth)

    changed_tracked = [
        line
        for line in run_git(["diff", "--name-only", base, "--", ".", *exclude_specs], repo_root).stdout.splitlines()
        if line.strip()
    ]
    untracked_res = run_git(["ls-files", "--others", "--exclude-standard", "--", ".", *exclude_specs], repo_root)
    untracked_files = [line for line in untracked_res.stdout.splitlines() if line.strip()]

    spec_rels = {
        rel
        for p in (global_spec, mini_spec)
        if p is not None and (rel := to_rel_posix(p, repo_root)) is not None
    }
    tampered_specs = sorted(spec_rels.intersection(changed_tracked))
    if tampered_specs:
        print("\nALERTA: Se modificaron archivos de especificación durante la implementación:")
        for item in tampered_specs:
            print(f"  - {item}")
        print("Verifica que no se hayan relajado requisitos ni Non-Goals.")

    new_mini_specs = [f for f in untracked_files if f.startswith("specs/") and f.endswith(".md")]
    if new_mini_specs:
        print("\nALERTA (Anti-Cascada): Se crearon mini-specs nuevas durante la implementación:")
        for item in new_mini_specs:
            print(f"  - {item}")

    print("\n=== 2. TAMAÑO DEL CAMBIO ===")
    shortstat = run_git(["diff", "--shortstat", base, "--", ".", *exclude_specs], repo_root).stdout.strip()
    stat = run_git(["diff", "--stat", base, "--", ".", *exclude_specs], repo_root).stdout.rstrip()
    if shortstat:
        print(shortstat)
    if stat:
        print(stat)

    if untracked_files:
        print("Archivos nuevos (no rastreados):")
        for item in untracked_files:
            print(f"  + {item}")
        if len(untracked_files) > 2:
            print(f"ALERTA: Se crearon {len(untracked_files)} archivos nuevos. Revisa si puedes consolidarlos.")

    print("\n=== 3. DEPENDENCIAS MODIFICADAS ===")
    dep_hits = sorted({f for f in [*changed_tracked, *untracked_files] if Path(f).name in DEP_MANIFESTS})
    if dep_hits:
        print("ALERTA: Se modificaron o crearon manifiestos de dependencias:")
        for item in dep_hits:
            print(f"  - {item}")
        print("Confirma que estén autorizadas en el spec o explícitamente por el usuario.")
    else:
        print("OK: Sin cambios en manifiestos de dependencias.")

    print("\n=== 4. SEÑALES DE SOBREINGENIERÍA EN CÓDIGO NUEVO ===")
    lines_to_scan = collect_diff_added_lines(repo_root, base, exclude_specs) + collect_untracked_lines(
        repo_root, untracked_files
    )

    abstractions = [(f, n, c) for f, n, c in lines_to_scan if ABSTRACTION_RE.search(c)]
    deferred = [(f, n, c) for f, n, c in lines_to_scan if DEFERRED_RE.search(c)]

    print_findings(
        "Posibles abstracciones prematuras (verifica si tienen 2+ implementaciones reales):",
        "OK: No se detectaron nuevas interfaces ni wrappers típicos.",
        abstractions,
    )
    print()
    print("Anidamiento: no se detecta por script; evalúalo tú leyendo el diff (niveles lógicos, no espacios).")
    print()
    print_findings(
        "Notas diferidas / parches temporales detectados:",
        "OK: Sin TODO/FIXME/HACK nuevos.",
        deferred,
    )

    if args.with_diff:
        print_cold_diff(repo_root, base, exclude_specs, untracked_files, args.max_diff_lines)

    state["audited"] = True
    tmp = git_dir / f"{STATE_FILENAME}.tmp"
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(state_file)

    print("\nAUDIT_DONE: Revisa cada alerta arriba, poda el código y vuelve a correr loop_guard.py check.")


if __name__ == "__main__":
    main()
