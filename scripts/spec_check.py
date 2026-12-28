#!/usr/bin/env python3
"""Trazabilidad SSOT entre specs y tests.

Criterio en una spec:  - REG-01: Un email válido crea el usuario.
Cita en un test:       # spec: REG-01, REG-02   (con el comentario de cada lenguaje)

Verifica que no haya IDs duplicados, criterios sin test ni tests que citen IDs inexistentes.
Con --impact muestra qué criterios cambiaron respecto de un commit y qué tests los citan.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from loop_guard import (
    EXCLUDE_GENERATED,
    get_repo_paths,
    git_list,
    normalize_repo_pattern,
    run_git,
    to_pathspec,
)

ID = r"[A-Z][A-Z0-9]*-\d+"
CRITERION_RE = re.compile(rf"^\s*[-*]\s+(?:\[[ xX]\]\s+)?[*`]*({ID})[*`]*\s*:[*`]*\s*(.*)$")
CITATION_RE = re.compile(rf"\bspec:\s*({ID}(?:\s*,\s*{ID})*)")


def find_spec_root(repo_root: Path, work_dir: Path) -> Path:
    """En monorepos las specs pueden vivir en el subproyecto."""
    if (work_dir / "specs").is_dir() or (work_dir / "SPEC.md").exists():
        return work_dir
    return repo_root


def spec_pathspecs(repo_root: Path, spec_root: Path) -> list[str]:
    rel = spec_root.relative_to(repo_root)
    return [(rel / "SPEC.md").as_posix(), (rel / "specs").as_posix()]


def current_specs(repo_root: Path, paths: list[str]) -> dict[str, str]:
    files = git_list(["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths], repo_root)
    return {
        f: (repo_root / f).read_text(encoding="utf-8", errors="replace")
        for f in files
        if f.endswith(".md") and (repo_root / f).is_file()
    }


def base_specs(repo_root: Path, base: str, paths: list[str]) -> dict[str, str]:
    files = git_list(["ls-tree", "-r", "-z", "--name-only", base, "--", *paths], repo_root)
    return {f: run_git(["show", f"{base}:{f}"], repo_root).stdout for f in files if f.endswith(".md")}


def parse_criteria(specs: dict[str, str]) -> dict[str, list[tuple[str, str]]]:
    """ID -> [(archivo, texto)]. Ignora bloques de código."""
    found: dict[str, list[tuple[str, str]]] = {}
    for path, content in specs.items():
        fenced = False
        for line in content.splitlines():
            if line.lstrip().startswith("```"):
                fenced = not fenced
                continue
            match = None if fenced else CRITERION_RE.match(line)
            if match:
                found.setdefault(match[1], []).append((path, " ".join(match[2].split())))
    return found


def citations(repo_root: Path, test_paths: list[str]) -> dict[str, set[str]]:
    """ID -> archivos de test que lo citan."""
    pathspecs = [to_pathspec(p) for p in test_paths] + EXCLUDE_GENERATED
    files = git_list(["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *pathspecs], repo_root)
    found: dict[str, set[str]] = {}
    for f in files:
        if f.endswith(".md") or not (repo_root / f).is_file():
            continue
        for match in CITATION_RE.finditer((repo_root / f).read_text(encoding="utf-8", errors="replace")):
            for cid in re.findall(ID, match[1]):
                found.setdefault(cid, set()).add(f)
    return found


def verify(repo_root: Path, spec_root: Path, test_paths: list[str]) -> tuple[list[str], list[str]]:
    """Devuelve (errores, avisos)."""
    paths = spec_pathspecs(repo_root, spec_root)
    specs = current_specs(repo_root, paths)
    criteria = parse_criteria(specs)
    cited = citations(repo_root, test_paths)
    general = paths[0]
    errors: list[str] = []
    warnings: list[str] = []

    for cid, places in sorted(criteria.items()):
        files = ", ".join(path for path, _ in places)
        if len(places) > 1:
            errors.append(f"ID DUPLICADO: {cid} ({files})")
        if cid not in cited:
            # Los RNF globales pueden aplicar a funcionalidades aún no construidas.
            if all(path == general for path, _ in places):
                warnings.append(f"Criterio global sin test todavía: {cid}")
            else:
                errors.append(f"SIN TEST: {cid} ({files})")
    for cid in sorted(set(cited) - set(criteria)):
        errors.append(f"TEST HUÉRFANO: {', '.join(sorted(cited[cid]))} cita {cid}, que no está en ninguna spec")

    for path, content in specs.items():
        if path != general and not parse_criteria({path: content}):
            warnings.append(f"Spec sin criterios con ID (no se puede trazar): {path}")
    return errors, warnings


def print_impact(repo_root: Path, spec_root: Path, test_paths: list[str], base: str) -> None:
    paths = spec_pathspecs(repo_root, spec_root)
    old_specs, new_specs = base_specs(repo_root, base, paths), current_specs(repo_root, paths)
    old, new = parse_criteria(old_specs), parse_criteria(new_specs)
    cited = citations(repo_root, test_paths)

    def tests(cid: str) -> str:
        return ", ".join(sorted(cited.get(cid, []))) or "(ninguno)"

    print(f"=== IMPACTO RESPECTO DE {base} ===")
    for cid in sorted(set(new) - set(old)):
        print(f"NUEVO      {cid} ({new[cid][0][0]}): {new[cid][0][1]}")
    for cid in sorted(set(new) & set(old)):
        if new[cid][0][1] != old[cid][0][1]:
            print(f"MODIFICADO {cid} ({new[cid][0][0]})")
            print(f"  antes: {old[cid][0][1]}")
            print(f"  ahora: {new[cid][0][1]}")
            print(f"  tests: {tests(cid)}")
            print("  OJO: si cambió el significado, retira este ID y usa uno nuevo.")
    removed = sorted(set(old) - set(new))
    for cid in removed:
        print(f"ELIMINADO  {cid} ({old[cid][0][0]}): {old[cid][0][1]}")
        print(f"  tests: {tests(cid)}")

    changed = sorted(f for f in set(old_specs) | set(new_specs) if old_specs.get(f) != new_specs.get(f))
    print("ARCHIVOS DE SPEC CAMBIADOS (revisa también contrato, RNF y Non-Goals):")
    for f in changed:
        state = "borrado" if f not in new_specs else "nuevo" if f not in old_specs else "editado"
        print(f"  - {f} ({state})")
    if not changed:
        print("  (ninguno)")

    gone = [f for f in old_specs if f not in new_specs]
    needles = removed + [Path(f).name for f in gone]
    for f, content in new_specs.items():
        hits = [n for n in needles if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", content)]
        if hits:
            print(f"DEPENDENCIA: {f} todavía menciona {', '.join(hits)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Trazabilidad entre specs y tests (SSOT).")
    parser.add_argument("--test-path", action="append", required=True, help="Ruta o glob de tests (toda la suite).")
    parser.add_argument("--impact", action="store_true", help="Muestra el impacto de los cambios en las specs.")
    parser.add_argument("--base", default="HEAD", help="Commit de comparación para --impact.")
    args = parser.parse_args()

    repo_root, _ = get_repo_paths()
    work_dir = Path.cwd().resolve()
    spec_root = find_spec_root(repo_root, work_dir)
    test_paths = [normalize_repo_pattern(p, repo_root, work_dir, "--test-path") for p in args.test_path]

    if args.impact:
        if run_git(["rev-parse", "--verify", "-q", f"{args.base}^{{commit}}"], repo_root).returncode != 0:
            print(f"ERROR: No existe el commit base '{args.base}'.", file=sys.stderr)
            sys.exit(2)
        print_impact(repo_root, spec_root, test_paths, args.base)
        return

    errors, warnings = verify(repo_root, spec_root, test_paths)
    for item in warnings:
        print(f"AVISO: {item}")
    for item in errors:
        print(item)
    if errors:
        sys.exit(1)
    print("OK: specs y tests trazados.")


if __name__ == "__main__":
    main()
