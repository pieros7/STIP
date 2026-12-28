#!/usr/bin/env python3
"""Máquina de estados y guardián determinista para STIP (multi-OS, stdlib pura)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

STATE_FILENAME = "stip.state.json"
SNAPSHOT_REF = "refs/stip/last-green"
DISCARDED_REF = "refs/stip/discarded"
# Artefactos que generan los propios tests: no cuentan como cambios aunque falte .gitignore.
GENERATED = ["**/__pycache__/**", "**/*.py[co]"]
EXCLUDE_GENERATED = [f":(exclude,glob){p}" for p in GENERATED]
# Salidas que indican que la suite no llegó a ejecutarse (no es una fase roja válida).
NOT_RUNNABLE_CODES = {126, 127, 9009}
NOT_RUNNABLE_RE = re.compile(
    r"is not recognized as an internal or external command|no se reconoce como un comando|"
    r"Missing script:|No module named '?(?:pytest|nose2?)\b|no tests ran|\bRan 0 tests\b",
    re.IGNORECASE,
)


def run_git(args: list[str], cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )


def git_list(args: list[str], cwd: Path) -> list[str]:
    """Ejecuta un comando git con salida separada por NUL (-z)."""
    res = run_git(args, cwd)
    if res.returncode != 0:
        print(f"ERROR: git {args[0]} falló: {res.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return [item for item in res.stdout.split("\0") if item]


def changed_files(repo_root: Path, base: str, specs: list[str]) -> list[tuple[str, str]]:
    out = git_list(["diff", "--no-renames", "--name-status", "-z", base, "--", *specs], repo_root)
    return list(zip(out[::2], out[1::2]))


def untracked_files(repo_root: Path, specs: list[str]) -> list[str]:
    return git_list(["ls-files", "--others", "--exclude-standard", "-z", "--", *specs], repo_root)


def literal(paths: list[str]) -> list[str]:
    return [f":(literal){p}" for p in paths]


def write_worktree_tree(repo_root: Path, git_dir: Path) -> str | None:
    """Guarda el árbol de trabajo como objeto git usando un índice temporal (no toca el del usuario)."""
    index = git_dir / "stip.index"
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    index.unlink(missing_ok=True)
    try:
        for args in (
            ["read-tree", "HEAD"],
            ["add", "-A"],
            ["rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *[f":(glob){p}" for p in GENERATED]],
        ):
            if run_git(args, repo_root, env).returncode != 0:
                return None
        res = run_git(["write-tree"], repo_root, env)
        return res.stdout.strip() if res.returncode == 0 else None
    finally:
        index.unlink(missing_ok=True)


def delete_snapshots(repo_root: Path) -> None:
    for ref in (SNAPSHOT_REF, DISCARDED_REF):
        run_git(["update-ref", "-d", ref], repo_root)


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


def state_path(git_dir: Path) -> Path:
    return git_dir / STATE_FILENAME


def save_state(git_dir: Path, data: dict) -> None:
    tmp = git_dir / f"{STATE_FILENAME}.tmp"
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(state_path(git_dir))


def load_state(git_dir: Path) -> dict:
    path = state_path(git_dir)
    if not path.exists():
        print("ERROR: No hay sesión activa. Ejecuta primero: loop_guard.py init ...", file=sys.stderr)
        sys.exit(2)
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_repo_pattern(raw: str, repo_root: Path, work_dir: Path, flag_name: str) -> str:
    cleaned = raw.replace("\\", "/").strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    cleaned = cleaned.rstrip("/")
    if not cleaned:
        print(f"ERROR: {flag_name} no puede estar vacío.", file=sys.stderr)
        sys.exit(2)

    rel_work = work_dir.relative_to(repo_root).as_posix()
    if rel_work != ".":
        if not (cleaned == rel_work or cleaned.startswith(f"{rel_work}/") or (repo_root / cleaned).exists()):
            cleaned = f"{rel_work}/{cleaned}"
    return cleaned


def resolve_existing_file(raw: str, repo_root: Path, work_dir: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    cand_work = (work_dir / p).resolve()
    if cand_work.exists():
        return cand_work
    cand_root = (repo_root / p).resolve()
    if cand_root.exists():
        return cand_root
    return cand_work


def to_rel_posix(path: Path, repo_root: Path) -> str | None:
    try:
        return path.resolve().relative_to(repo_root).as_posix()
    except ValueError:
        return None


def to_pathspec(pattern: str, exclude: bool = False) -> str:
    is_glob = any(ch in pattern for ch in "*?[")
    if exclude and is_glob:
        return f":(exclude,glob){pattern}"
    if exclude:
        return f":(exclude){pattern}"
    if is_glob:
        return f":(glob){pattern}"
    return pattern


def check_tests_untouched(repo_root: Path, state: dict) -> bool:
    specs = [to_pathspec(p) for p in state["test_paths"]] + EXCLUDE_GENERATED
    base = state["base_commit"]

    changed = changed_files(repo_root, base, specs)
    if not changed and not untracked_files(repo_root, specs):
        return True

    print("VIOLATION: Se detectaron cambios en rutas protegidas de tests.")
    added = [path for status, path in changed if status == "A"]
    restore = [path for status, path in changed if status != "A"]

    if restore:
        res = run_git(["checkout", base, "--", *literal(restore)], repo_root)
        if res.returncode == 0:
            print(f"Archivos revertidos al commit base ({base[:8]}):")
        else:
            print(f"ERROR: NO se pudieron revertir ({res.stderr.strip()}). Restáuralos a mano:")
        for item in restore:
            print(f"  - {item}")

    if added:
        # No existen en el commit base: se sacan del índice y quedan en disco para que se eliminen.
        res = run_git(["rm", "--cached", "-f", "-q", "--", *literal(added)], repo_root)
        if res.returncode != 0:
            print(f"ERROR: No se pudieron sacar del índice: {res.stderr.strip()}")

    untracked = untracked_files(repo_root, specs)
    if untracked:
        print("Archivos nuevos en rutas de tests (elimínalos antes de continuar):")
        for item in untracked:
            print(f"  - {item}")
    return False


def run_test_cmd(test_cmd: str, work_dir: Path) -> int:
    return subprocess.run(test_cmd, cwd=str(work_dir), shell=True).returncode


def run_test_capture(test_cmd: str, work_dir: Path) -> tuple[int, str]:
    res = subprocess.run(
        test_cmd,
        cwd=str(work_dir),
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return res.returncode, res.stdout + res.stderr


def changed_specs(repo_root: Path, base: str, paths: list[str]) -> list[str]:
    if not paths:  # sin rutas, git compararía todo el repositorio
        return []
    specs = literal(paths)
    return [path for _, path in changed_files(repo_root, base, specs)] + untracked_files(repo_root, specs)


def check_specs_untouched(repo_root: Path, state: dict) -> bool:
    dirty = changed_specs(repo_root, state["base_commit"], state.get("spec_paths", []))
    if not dirty:
        return True
    print("SPEC_CHANGED: Las specs cambiaron durante la sesión. DETENTE.")
    for item in dirty:
        print(f"  - {item}")
    print("Si el cambio es intencional: con autorización del usuario, reset y sigue el flujo de cambio de spec.")
    print("Si lo hiciste tú (agente), deshazlo.")
    return False


def check_committed_file(repo_root: Path, path: Path, label: str) -> None:
    if not path.exists():
        print(f"ERROR: No se encontró {label}: {path}", file=sys.stderr)
        sys.exit(2)
    rel = to_rel_posix(path, repo_root)
    if rel is None:
        return
    tracked = run_git(["ls-files", "--", rel], repo_root)
    if not tracked.stdout.strip():
        print(
            f"ERROR: {label} ({rel}) aún no está commiteado en Git. "
            "Completa el checkpoint humano y haz commit antes de iniciar STIP.",
            file=sys.stderr,
        )
        sys.exit(2)
    dirty = run_git(["status", "--porcelain", "--", rel], repo_root)
    if dirty.stdout.strip():
        print(
            f"ERROR: {label} ({rel}) tiene cambios sin commitear. "
            "Completa el checkpoint humano y haz commit antes de iniciar STIP.",
            file=sys.stderr,
        )
        sys.exit(2)


def cmd_next(_: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    path = state_path(git_dir)
    if not path.exists():
        spec_exists = (repo_root / "SPEC.md").exists()
        print("STATE: NO_ACTIVE_SESSION")
        import spec_check

        root = spec_check.find_spec_root(repo_root, Path.cwd().resolve())
        has_head = run_git(["rev-parse", "--verify", "-q", "HEAD"], repo_root).returncode == 0
        pending = changed_specs(repo_root, "HEAD", spec_check.spec_pathspecs(repo_root, root)) if has_head else []
        if pending:
            print(f"NEXT_PHASE: SPEC_CHANGE_PENDING (specs sin commitear: {', '.join(pending)}).")
        elif not spec_exists:
            print("NEXT_PHASE: PHASE_0_SPEC (No existe SPEC.md en la raíz del repositorio).")
        else:
            print("NEXT_PHASE: PHASE_1_OR_2_OR_3 (SPEC.md existe; revisa mini-spec activa y tests commiteados).")
        return

    state = json.loads(path.read_text(encoding="utf-8"))
    mini = state.get("mini_spec_path") or "(sin mini-spec)"
    fast = state.get("fast", False)
    if not state["green"]:
        if state["attempts"] >= state["max_retries"]:
            print("STATE: PHASE_3_BLOCKED")
            print(f"DETALLE: Circuit breaker activado ({state['attempts']}/{state['max_retries']}).")
            print("ACCION: Detente y pide revisión humana. Solo con su autorización: loop_guard.py reset y nuevo init.")
            return
        print("STATE: FAST_FIX_IMPLEMENT" if fast else "STATE: PHASE_3_IMPLEMENT")
        print(f"MINI_SPEC: {mini}")
        print(f"INTENTOS: {state['attempts']}/{state['max_retries']}")
        print("ACCION: Implementa lo mínimo para pasar los tests y ejecuta loop_guard.py check.")
        return

    if fast:
        print("STATE: FAST_FIX_FINISH")
        print("ACCION: Revisa git diff y ejecuta loop_guard.py finish.")
        return

    if not state["audited"]:
        print("STATE: PHASE_4_PRUNE")
        print(f"MINI_SPEC: {mini}")
        print(f"BASE_COMMIT: {state['base_commit']}")
        print("ACCION: En contexto limpio, ejecuta prune_audit.py --with-diff, poda y valida con loop_guard.py check.")
        return

    print("STATE: PHASE_4_OR_5")
    print(f"MINI_SPEC: {mini}")
    print(f"BASE_COMMIT: {state['base_commit']}")
    print("ACCION: Si terminaste de podar y tests están en verde, ejecuta loop_guard.py finish.")


def cmd_init(args: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    work_dir = Path.cwd().resolve()

    if state_path(git_dir).exists():
        print(
            "ERROR: Ya hay una sesión activa. Usa 'next' para continuarla. "
            "Descartarla (reset) requiere autorización explícita del usuario.",
            file=sys.stderr,
        )
        sys.exit(2)
    if args.fast and args.mini_spec:
        print("ERROR: --fast es para fixes sin mini-spec; no lo combines con --mini-spec.", file=sys.stderr)
        sys.exit(2)

    head = run_git(["rev-parse", "HEAD"], repo_root)
    if head.returncode != 0:
        print("ERROR: El repositorio necesita al menos un commit en HEAD.", file=sys.stderr)
        sys.exit(2)

    norm_paths = [normalize_repo_pattern(p, repo_root, work_dir, "--test-path") for p in args.test_path]
    specs = [to_pathspec(p) for p in norm_paths] + EXCLUDE_GENERATED

    tracked_files = git_list(["ls-files", "-z", "--", *specs], repo_root)
    if not tracked_files:
        print(
            f"ERROR: No hay archivos de test rastreados por Git que coincidan con: {', '.join(norm_paths)}. "
            "Completa el checkpoint humano y haz commit de los tests antes de iniciar.",
            file=sys.stderr,
        )
        sys.exit(2)

    dirty = [path for _, path in changed_files(repo_root, "HEAD", specs)] + untracked_files(repo_root, specs)
    if dirty:
        print(
            "ERROR: Hay cambios sin commitear en los tests protegidos. "
            "Completa el checkpoint humano y haz commit primero.",
            file=sys.stderr,
        )
        for item in dirty:
            print(f"  - {item}", file=sys.stderr)
        sys.exit(2)

    spec_path = resolve_existing_file(args.spec, repo_root, work_dir)
    mini_spec_path: Path | None = None
    if args.mini_spec:
        mini_spec_path = resolve_existing_file(args.mini_spec, repo_root, work_dir)
        check_committed_file(repo_root, mini_spec_path, "La mini-spec activa")

    import spec_check

    spec_root = spec_check.find_spec_root(repo_root, work_dir)
    spec_paths = spec_check.spec_pathspecs(repo_root, spec_root)
    for extra in (spec_path, mini_spec_path):
        rel = to_rel_posix(extra, repo_root) if extra and extra.exists() else None
        if rel and rel not in spec_paths and not any(rel.startswith(f"{p}/") for p in spec_paths):
            spec_paths.append(rel)
    dirty_specs = changed_specs(repo_root, "HEAD", spec_paths)
    if dirty_specs:
        print("ERROR: Hay specs sin commitear. La spec es la fuente de verdad: apruébala y haz commit.", file=sys.stderr)
        for item in dirty_specs:
            print(f"  - {item}", file=sys.stderr)
        sys.exit(2)
    errors, warnings = spec_check.verify(repo_root, spec_root, norm_paths)
    for item in warnings:
        print(f"AVISO: {item}")
    if errors:
        print("ERROR: Specs y tests no coinciden (¿--test-path cubre toda la suite?):", file=sys.stderr)
        for item in errors:
            print(f"  - {item}", file=sys.stderr)
        sys.exit(2)

    rc, output = run_test_capture(args.test_cmd, work_dir)
    tail = "\n".join(output.strip().splitlines()[-15:])
    if rc in NOT_RUNNABLE_CODES or NOT_RUNNABLE_RE.search(output):
        print(tail)
        print(
            f"ERROR: La suite no llegó a ejecutarse (código {rc}). Eso no es una fase roja. "
            "Corrige --test-cmd o la instalación y repite init.",
            file=sys.stderr,
        )
        sys.exit(2)
    if args.fast and rc == 0:
        print("ERROR: Los tests pasan: ninguno reproduce el bug. Escribe y commitea el test que falle.", file=sys.stderr)
        sys.exit(2)

    state = {
        "base_commit": head.stdout.strip(),
        "work_dir": str(work_dir),
        "spec_path": str(spec_path),
        "mini_spec_path": str(mini_spec_path) if mini_spec_path else None,
        "spec_paths": spec_paths,
        "test_paths": norm_paths,
        "test_cmd": args.test_cmd,
        "max_retries": args.max_retries,
        "attempts": 0,
        "green": False,
        "audited": False,
        "fast": args.fast,
    }
    save_state(git_dir, state)

    print(f"Sesión anclada en commit: {state['base_commit']}")
    print(f"Tests protegidos ({len(tracked_files)} archivos): {', '.join(norm_paths)}")
    if mini_spec_path:
        print(f"Mini-spec activa: {to_rel_posix(mini_spec_path, repo_root) or mini_spec_path}")
    print(f"Límite de intentos: {args.max_retries}")

    if not spec_path.exists():
        print(f"AVISO: No se encontró {args.spec} en el directorio de trabajo ni en la raíz.")

    if rc == 0:
        print("AVISO: Los tests ya pasan en el commit base. Confirma que el test falle primero (fase roja).")
    else:
        print(f"ROJO (código {rc}). Confirma en la salida que falla por la razón esperada:")
        print(tail)


def cmd_check(_: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    state = load_state(git_dir)
    work_dir = Path(state["work_dir"])

    was_green = bool(state["green"])

    if not was_green and state["attempts"] >= state["max_retries"]:
        print(
            f"CIRCUIT_BREAKER: Límite de {state['max_retries']} intentos agotado. "
            "DETENTE y pide revisión humana de la mini-spec o los tests."
        )
        sys.exit(42)

    if not check_tests_untouched(repo_root, state):
        sys.exit(10)
    if not check_specs_untouched(repo_root, state):
        sys.exit(11)

    if not was_green:
        state["attempts"] += 1
        save_state(git_dir, state)

    rc = run_test_cmd(state["test_cmd"], work_dir)
    if rc == 0:
        state["green"] = True
        tree = write_worktree_tree(repo_root, git_dir)
        if tree and run_git(["update-ref", SNAPSHOT_REF, tree], repo_root).returncode == 0:
            state["snapshot"] = tree
        else:
            state.pop("snapshot", None)
            print("AVISO: No se pudo guardar el snapshot de este verde.")
        save_state(git_dir, state)
        if state.get("fast"):
            print("PASS (vía corta): Revisa git diff y ejecuta loop_guard.py finish.")
        elif not was_green:
            print(f"PASS: Tests en verde (intento {state['attempts']}/{state['max_retries']}).")
            print("HANDOFF_TO_CLEAN_CONTEXT: NO ejecutes prune_audit.py ni podes en este hilo.")
            print("Delega Fase 4 a un subagente aislado o detente para continuar en una sesión nueva (/new o /clear).")
        elif not state["audited"]:
            print("PASS: Tests en verde. Aún falta ejecutar prune_audit.py --with-diff en contexto limpio.")
        else:
            print("PRUNE_PASS: Poda validada en verde. Sigue podando o ejecuta scripts/loop_guard.py finish.")
        sys.exit(0)

    if was_green:
        print("PRUNE_REGRESSION: La simplificación rompió los tests. Ejecuta loop_guard.py rollback y vuelve a correr check.")
        sys.exit(20)

    if state["attempts"] >= state["max_retries"]:
        print(
            f"CIRCUIT_BREAKER: Falló el intento {state['attempts']}/{state['max_retries']}. "
            "DETENTE y pide revisión humana de la mini-spec o los tests."
        )
        sys.exit(42)

    print(f"FAIL: Intento {state['attempts']}/{state['max_retries']} fallido. Corrige lo mínimo sin tocar tests.")
    sys.exit(1)


def cmd_finish(_: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    state = load_state(git_dir)
    work_dir = Path(state["work_dir"])

    if not state["green"]:
        print("ERROR: Los tests aún no están en verde. Ejecuta 'check' primero.", file=sys.stderr)
        sys.exit(1)

    if not state.get("fast") and not state["audited"]:
        print("ERROR: Falta la fase de poda en contexto limpio. Ejecuta primero scripts/prune_audit.py --with-diff", file=sys.stderr)
        sys.exit(1)

    if not check_tests_untouched(repo_root, state):
        sys.exit(10)
    if not check_specs_untouched(repo_root, state):
        sys.exit(11)

    if run_test_cmd(state["test_cmd"], work_dir) != 0:
        print("ERROR: Los tests fallaron en la verificación final.", file=sys.stderr)
        sys.exit(1)

    print("=== RESUMEN FINAL DEL DIFF ===")
    stat = run_git(["diff", "--stat", state["base_commit"]], repo_root)
    if stat.stdout.strip():
        print(stat.stdout.rstrip())

    exclude_specs = [to_pathspec(p, exclude=True) for p in state["test_paths"]] + EXCLUDE_GENERATED
    new_files = untracked_files(repo_root, [".", *exclude_specs])
    if new_files:
        print("Archivos nuevos (no rastreados):")
        for item in new_files:
            print(f"  + {item}")

    state_path(git_dir).unlink(missing_ok=True)
    delete_snapshots(repo_root)
    print("READY_FOR_COMMIT: Verificación completa y sesión limpiada.")
    if state.get("mini_spec_path"):
        print("Recuerda marcar esta mini-spec como completada [x] en el índice de SPEC.md.")


def cmd_rollback(_: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    state = load_state(git_dir)
    snapshot = state.get("snapshot")
    current = write_worktree_tree(repo_root, git_dir) if snapshot else None
    if not current:
        print("ERROR: No hay snapshot en verde que restaurar.", file=sys.stderr)
        sys.exit(2)

    out = git_list(["diff-tree", "-r", "--no-renames", "--name-status", "-z", snapshot, current], repo_root)
    spec_paths = state.get("spec_paths", [])
    changes = [  # las specs nunca se revierten: un cambio suyo lo decide el usuario
        (status, path)
        for status, path in zip(out[::2], out[1::2])
        if not any(path == p or path.startswith(f"{p}/") for p in spec_paths)
    ]
    if not changes:
        print("Nada que restaurar: el árbol coincide con el último verde.")
        return

    # Lo descartado queda guardado por si hay que recuperar algo.
    if run_git(["update-ref", DISCARDED_REF, current], repo_root).returncode != 0:
        print("ERROR: No se pudo respaldar el estado actual; no se restaura nada.", file=sys.stderr)
        sys.exit(2)

    for status, path in changes:
        if status == "A":
            (repo_root / path).unlink(missing_ok=True)
    restore = [path for status, path in changes if status != "A"]
    if restore:
        res = run_git(["restore", f"--source={snapshot}", "--worktree", "--", *literal(restore)], repo_root)
        if res.returncode != 0:
            print(f"ERROR: No se pudo restaurar: {res.stderr.strip()}", file=sys.stderr)
            sys.exit(2)
    run_git(["reset", "-q", "HEAD", "--", *literal([path for _, path in changes])], repo_root)

    print("ROLLBACK: Árbol restaurado al último verde:")
    for _, path in changes:
        print(f"  - {path}")
    print(f"Lo descartado se puede ver con: git show {DISCARDED_REF}:<archivo>")


def cmd_status(_: argparse.Namespace) -> None:
    _, git_dir = get_repo_paths()
    state = load_state(git_dir)
    print(json.dumps(state, indent=2, ensure_ascii=False))


def cmd_reset(_: argparse.Namespace) -> None:
    repo_root, git_dir = get_repo_paths()
    state_path(git_dir).unlink(missing_ok=True)
    delete_snapshots(repo_root)
    print("Estado de stip eliminado.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guardián determinista para STIP.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_next = sub.add_parser("next", help="Detecta el estado actual y qué fase corresponde ejecutar.")
    p_next.set_defaults(func=cmd_next)

    p_init = sub.add_parser("init", help="Ancla el commit base y valida fase roja.")
    p_init.add_argument("--test-path", action="append", required=True, help="Ruta o glob de tests protegidos (repetible).")
    p_init.add_argument("--test-cmd", required=True, help="Comando para ejecutar la suite de tests.")
    p_init.add_argument("--max-retries", type=int, default=3, help="Límite de intentos antes del circuit breaker.")
    p_init.add_argument("--spec", default="SPEC.md", help="Ruta al spec general (por defecto SPEC.md).")
    p_init.add_argument("--mini-spec", default=None, help="Ruta a la mini-spec activa (ej. specs/01-registro.md).")
    p_init.add_argument("--fast", action="store_true", help="Vía corta para un fix pequeño (sin mini-spec ni poda formal).")
    p_init.set_defaults(func=cmd_init)

    p_check = sub.add_parser("check", help="Valida inmutabilidad de tests y corre la suite.")
    p_check.set_defaults(func=cmd_check)

    p_rollback = sub.add_parser("rollback", help="Restaura el árbol de trabajo al último check en verde.")
    p_rollback.set_defaults(func=cmd_rollback)

    p_finish = sub.add_parser("finish", help="Verifica gate final y cierra sesión.")
    p_finish.set_defaults(func=cmd_finish)

    p_status = sub.add_parser("status", help="Muestra el estado actual de la sesión.")
    p_status.set_defaults(func=cmd_status)

    p_reset = sub.add_parser("reset", help="Limpia el estado de la sesión actual.")
    p_reset.set_defaults(func=cmd_reset)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
