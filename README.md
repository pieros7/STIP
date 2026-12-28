# STIP: Spec → Test → Implement → Prune

Metodología para desarrollar con un agente de IA sin sobreingeniería. Las specs son la fuente única de verdad: se define poco, se prueba el comportamiento, se implementa lo mínimo y se poda lo que sobra.

## Requisitos e instalación
- Git y Python 3 (probado con 3.12 en Linux). `rollback` necesita Git 2.23 o superior.
- El proyecto debe ser un repositorio Git con al menos un commit.
- Copia la carpeta `stip/` en `.claude/skills/` (solo ese proyecto) o en `~/.claude/skills/` (todos tus proyectos). En otro agente, usa su carpeta de skills.

## Flujo completo (una característica por ciclo)

| Paso | Sesión | Qué le pides al agente | Qué haces tú |
|---|---|---|---|
| 0. Spec general (una vez) | 1 | `Usa stip para definir el SPEC de <proyecto>.` | Revisar y aprobar `SPEC.md` |
| 1. Mini-spec | 1 | `Sigue con la mini-spec de <característica>.` | Aprobar `specs/<funcionalidad>.md` |
| 2. Tests en rojo | 1 | `Escribe los tests.` | Ver que fallan por la razón correcta y hacer commit |
| 3. Implementación | 2 (limpia) | El prompt que te entrega el agente al cerrar el paso 2 | Intervenir solo si se bloquea |
| 4 y 5. Poda y cierre | 3 (limpia) | `Usa stip para continuar con la Fase 4.` | Revisar el diff y hacer commit |

Sesión limpia significa `/new`, `/clear` o un subagente sin historial.

## Specs como fuente de verdad
- El orden es siempre spec, tests, código.
- Hay una spec viva por funcionalidad. Para cambiar un comportamiento se edita, no se crea otra.
- Cada criterio tiene un ID: `- REG-02: Un email repetido se rechaza con 409.`
- Sus tests lo citan en un comentario: `# spec: REG-02`.
- Si cambia el significado, cambia el ID.

## Cómo revisar los tests
Cada test tiene tres bloques (Preparar, Actuar, Verificar) y un nombre que dice la regla. Antes de aprobar, el agente te muestra una tabla con cada caso:

1. Comprueba que el resultado esperado sea el que quieres.
2. Mira la columna `Sin comprobar` y piensa si falta algún caso.
3. Verifica en el bloque `Verificar` que los `assert` digan lo mismo que la tabla.

## Cambiar o eliminar una spec
1. Pide: `Usa stip para cambiar (o eliminar) <criterio o funcionalidad>.`
2. Revisa la spec editada y el análisis de impacto.
3. Revisa los tests actualizados y haz commit junto con la spec.
4. Sigue con implementación y poda en sesiones limpias, como siempre.

Si al eliminar algo hay datos guardados, tú decides qué pasa con ellos.

## Proyectos existentes
Migra una funcionalidad a la vez: reúne en una sola spec lo que hoy esté repartido (por ejemplo en `specs/01-...`, `specs/07-...`), pon ID a sus criterios y añade `spec: ID` a sus tests.

## Vía corta (bugs pequeños)
Para un comportamiento que ya debería funcionar, sin cambios de contrato, de modelo de datos ni de dependencias, y que toque 1 o 2 archivos.

1. Pide: `Usa stip con la vía corta para corregir: <bug>.`
2. El agente escribe un test que reproduce el bug, cita el criterio incumplido (o lo añade a la spec) y se detiene.
3. Lo apruebas y haces commit.
4. En la misma sesión implementa, revisa el diff y cierra.

## Si algo se atasca
El agente tiene 3 intentos. Si se agotan:

1. Revisa la mini-spec y los tests, corrige lo que esté mal y haz commit.
2. Autoriza o ejecuta tú: `python3 <carpeta-skill>/scripts/loop_guard.py reset`
3. Pide al agente que vuelva a iniciar la fase.

## Comandos útiles
Se ejecutan desde el proyecto con `python3 <carpeta-skill>/scripts/loop_guard.py <comando>`.

| Comando | Para qué |
|---|---|
| `next` | Saber en qué fase estás (empieza por aquí si te pierdes) |
| `status` | Ver los datos de la sesión |
| `check` | Validar que tests y specs sigan intactos y correr la suite |
| `rollback` | Volver al último `check` en verde |
| `finish` | Verificación final y cierre |
| `reset` | Descartar la sesión (no toca tu código) |

Códigos de salida de `check`: `0` verde, `1` fallo, `2` error de uso o de Git, `10` se tocaron los tests, `11` se tocaron las specs, `20` la poda rompió algo, `42` sin más intentos.

Para revisar que specs y tests coincidan: `python3 <carpeta-skill>/scripts/spec_check.py --test-path <tests>`. Con `--impact` muestra qué criterios cambiaron desde el último commit.

## Consejos
- No pidas varias mini-specs por adelantado.
- Haz commit o guarda tus cambios antes de usar `rollback`: deshace todo lo posterior al último verde.
- El guardián evita descuidos, pero no sustituye tu revisión del diff.
