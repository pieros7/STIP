---
name: stip
description: STIP (Spec → Test → Implement → Prune). Ejecuta desarrollo guiado por especificación, con las specs como fuente única de verdad (Spec general + specs vivas por funcionalidad, just-in-time) y tests con foco estricto en simpleza, evitando sobreingeniería mediante checkpoints humanos, tres contextos aislados (definición, implementación, poda) y guardrails deterministas en Python. Usar al definir specs, implementar features/fixes con STIP (incluye una vía corta para bugs pequeños) o podar un diff en verde, y al cambiar o eliminar una spec.
---

# STIP: Spec → Test → Implement → Prune (Anti-Sobreingeniería)

Resuelve cada requisito con el código más simple y plano posible trabajando por incrementos verticales pequeños y en **3 contextos aislados**: **Sesión 1 (Spec general + Mini-Spec + Tests)** -> **Sesión 2 (Implementación mínima en contexto limpio)** -> **Sesión 3 (Poda y cierre en contexto limpio)**.

Los scripts en `scripts/` (relativos al directorio donde reside este `SKILL.md`) son vinculantes: **NUNCA LOS OMITAS NI EDITES SU LOGICA PARA SALTAR BLOQUEOS.**

## Entorno e invocación
- Resuelve `<SKILL_DIR>` como el directorio que contiene este archivo `SKILL.md`.
- Ejecuta los scripts con `python3` (en Windows usa `py -3` o `python` si `python3` no está disponible). No dependas de permisos ejecutables (`chmod +x`) ni de `bash`.

## Reglas de diseño y control
- **Una mini-spec a la vez (Anti-Cascada):** En `SPEC.md` solo se lista un índice de 1 línea por característica. **Prohibido redactar o crear varias mini-specs por adelantado.** Cada `specs/<funcionalidad>.md` se redacta *just-in-time*, justo antes de su propio ciclo STIP.
- **Checkpoints humanos inviolables (Anti-Autopilot):** Nunca encadenes definición de specs, creación de tests e implementación en un mismo turno. Al cerrar **Fase 0**, **Fase 1** y **Fase 2**, **DETENTE**, muestra el resultado al usuario y espera aprobación explícita antes de avanzar. Prohibido hacer `git commit` automático para saltar un checkpoint.
- **Contextos limpios entre bloques (Anti-Ruido y Anti-Sesgo):**
  - **Corte Fase 2 -> Fase 3:** Tras aprobar y commitear la mini-spec y los tests, **NO inicies la Fase 3 en el mismo hilo de definición**. Arranca la implementación en un contexto limpio (sesión nueva `/new` o `/clear`, o subagente aislado) para trabajar únicamente sobre los artefactos commiteados sin arrastrar borradores descartados ni sesgos de arquitectura temprana.
  - **Corte Fase 3 -> Fase 4:** El hilo que peleó para pasar los tests en la Fase 3 **tiene prohibido ejecutar la Fase 4 (`prune_audit.py` y recortes)**. Al recibir `HANDOFF_TO_CLEAN_CONTEXT`, delega a un subagente con contexto aislado o detente para continuar en una sesión nueva (`/new` o `/clear`).
  - **Excepción:** la **Vía corta** no cambia de contexto.
- **Non-Goals sagrados:** Respeta estrictamente los `Non-Goals` globales de `SPEC.md` y los `Non-Goals` locales de la mini-spec activa.
- **Tests inmutables:** Prohibido modificar, borrar, añadir o relajar archivos que coincidan con las rutas de test durante la implementación o la poda.
- **Sin dependencias especulativas:** No agregues librerías externas salvo que `SPEC.md` / la mini-spec lo autorice explícitamente, o lo consultes con el usuario y lo autorice explícitamente.
- **Cero abstracciones prematuras:** Prohibido crear interfaces, clases abstractas o wrappers con una sola implementación.
- **Regla de Tres (WET / AHA):** Tolera duplicación en 2 lugares antes de extraer un helper compartido (utilidad, función auxiliar, módulo común o abstracción compartida).
- **Flujo plano:** Usa *early returns* (*guard clauses*) y evita más de 2 o 3 niveles de anidamiento.
- **Cambios quirúrgicos:** Toca únicamente los archivos indispensables para pasar los tests de la mini-spec activa.

## Specs como fuente única de verdad (SSOT)
- `SPEC.md` y `specs/*.md` definen el comportamiento. El orden es siempre **spec -> tests -> código**: nunca ajustes la spec para que describa lo que el código ya hace, salvo que el usuario lo pida.
- Las specs son **documentos vivos**, uno por funcionalidad (aquí "mini-spec"). Cambiar un comportamiento es editar su spec, no crear otra que la contradiga; la historia la guarda Git.
- Cada criterio va en **una línea con ID**: `- REG-02: Un email repetido se rechaza con 409.` Los RNF que se prueben también llevan ID.
- **Si cambia el significado, cambia el ID.** No reutilices IDs retirados. Una corrección de redacción conserva el ID.
- Cada test cita sus criterios en un comentario: `# spec: REG-02` (o `// spec: REG-02, REG-03`).
- Verifica el vínculo con `python3 "<SKILL_DIR>/scripts/spec_check.py" --test-path "<tests>"`. `init` también lo exige. El script comprueba que el vínculo existe, no que el test sea correcto: eso se revisa en el checkpoint.
- `--test-path` debe cubrir **todos** los tests y `--test-cmd` ejecutar la **suite completa**.

## Cómo escribir y presentar tests
El usuario aprueba los tests, así que debe poder entenderlos.

- **DAMP antes que DRY:** repite datos literales y claros en cada test en lugar de esconderlos en helpers o factories. Cada test es autocontenido. Se puede compartir montaje técnico (cliente HTTP, base de datos temporal), pero los datos que explican el resultado se ven dentro del test.
- **Estructura AAA obligatoria:** separa con una línea en blanco y los comentarios `Preparar`, `Actuar` y `Verificar`. Una sola acción principal en `Actuar`; `Preparar` puede llamar a la misma operación y `Verificar` puede tener varios `assert` sobre su resultado. Si se espera una excepción, `Actuar` y `Verificar` pueden ir juntos.
- **Nombres en lenguaje de negocio:** el nombre se lee como una regla de la mini-spec (`test_rechaza_monto_negativo`), nunca como un detalle interno (`test_error_branch_2`). La cita `spec: ID` va en un comentario.

En **cada checkpoint de tests**, presenta esta tabla en lenguaje llano:

| Criterio | Situación | Acción | Resultado esperado | Sin comprobar |
|---|---|---|---|---|

Rellénala a partir de lo que los `assert` comprueban de verdad, no de lo que dice la spec. En `Sin comprobar` indica la parte del criterio o el caso relevante que ningún test cubre (o `-`). Si hay tests eliminados, lístalos con su motivo.

## Punto de entrada obligatorio (re-entrante)

Antes de hacer cualquier otra cosa, detecta en qué fase está el repositorio ejecutando:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" next
```

Salta directamente a la fase indicada por el script:
- **`PHASE_4_PRUNE` o `PHASE_4_OR_5`:** Entra directo a **Fase 4** (o **Fase 5** si ya no queda nada por podar). **No leas plantillas ni repases Fases 0–3.**
- **`PHASE_3_IMPLEMENT`:** Continúa en **Fase 3** (paso 2).
- **`PHASE_3_BLOCKED`:** El *circuit breaker* ya saltó; detente y pide revisión humana. Para reanudar, el usuario revisa la mini-spec o los tests, commitea los cambios y **autoriza explícitamente** `loop_guard.py reset`; después se repite `init`. Nunca ejecutes `reset` por tu cuenta.
- **`FAST_FIX_IMPLEMENT` o `FAST_FIX_FINISH`:** Continúa la **Vía corta** (paso 3 o 4).
- **`SPEC_CHANGE_PENDING`** (dentro de `NO_ACTIVE_SESSION`): Hay specs sin commitear. Si es una spec nueva, sigue la Fase 1; si cambia o borra algo existente, sigue **Cambio o eliminación de una spec**.
- **`NO_ACTIVE_SESSION`:** Revisa si faltan `SPEC.md`, la mini-spec activa o los tests commiteados y entra en la primera fase pendiente (**Fase 0**, **Fase 1**, **Fase 2** o **Fase 3**). Si se trata de un bug pequeño, usa la **Vía corta**.

---

## Vía corta: fix pequeño
Úsala solo si se cumple todo: corrige un comportamiento que ya debería funcionar, no cambia el contrato ni el modelo de datos, no requiere dependencias nuevas y afecta a 1 o 2 archivos de producción. No necesita mini-spec nueva. Si el proyecto tiene specs, el bug debe incumplir un criterio existente y el test lo cita (`spec: ID`); si ningún criterio lo cubre, añade esa línea a su spec y apruébala en el mismo checkpoint. Si el usuario quiere un comportamiento distinto del que dice la spec, no es un fix: es un cambio de spec. Si al implementar deja de cumplirse, detente y propón el flujo completo.

1. Escribe **un test de comportamiento que reproduzca el bug** (ver **Cómo escribir y presentar tests**), ejecútalo y verifica que falle por esa razón. No toques producción.
2. **CHECKPOINT HUMANO (el único):** muestra el test, su tabla resumen y su fallo, **DETENTE** y pide que lo apruebe y haga `git commit` (o te autorice a hacerlo).
3. En la misma sesión, ancla e implementa lo mínimo (máximo 3 intentos). `--test-path` cubre los tests y `--test-cmd` corre la suite completa:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" init --fast --test-path "<ruta_o_glob_tests>" --test-cmd "<comando_tests>"
python3 "<SKILL_DIR>/scripts/loop_guard.py" check
```

4. Con `check` en verde, revisa `git diff`, quita lo que no haga falta, repite `check` si cambiaste algo y cierra con `loop_guard.py finish`.

---

## Cambio o eliminación de una spec
Trabaja **una spec por ciclo**. No toques código hasta el paso 4.

1. Edita la spec con el usuario: añade, cambia (con ID nuevo si cambia el significado) o borra criterios. Si se elimina la funcionalidad, borra su archivo y su línea del índice.
2. Analiza el impacto:

```bash
python3 "<SKILL_DIR>/scripts/spec_check.py" --impact --test-path "<tests>"
```

   Resume criterios afectados, tests que los citan, otras specs que dependen de ellos, código involucrado y datos o migraciones. **CHECKPOINT HUMANO:** **DETENTE** y espera aprobación. No borres datos ni migraciones sin una orden explícita.
3. Actualiza los tests: escribe en rojo los nuevos o modificados y borra los de criterios eliminados (si un test cubre varios, quita solo ese ID y sus aserciones). `spec_check.py` debe terminar en `0`. Presenta la tabla resumen de tests. **CHECKPOINT HUMANO:** el usuario revisa y commitea specs y tests juntos.
4. En contexto limpio, ejecuta la Fase 3 indicando en el prompt los IDs afectados:
   - **Con criterios nuevos o modificados:** fase roja normal.
   - **Solo eliminación:** no hay fase roja; que `init` avise que los tests pasan es lo esperado. Elimina el código que solo servía a los IDs retirados y ejecuta `check`.
5. Poda y cierra (Fases 4 y 5). En una eliminación, busca expresamente código, configuración y dependencias que hayan quedado sin uso.

Si la desaparición es observable e importa (un endpoint o comando que no debe existir), decláralo como criterio con ID y test.

**Cambio global en `SPEC.md`** (RNF, modelo de datos, Non-Goals): analiza primero qué specs afecta y haz un ciclo por cada una.

**La spec cambia con una sesión abierta:** `check` devuelve `11`. Detente; con autorización del usuario haz `reset`, decidid qué hacer con el código a medias y vuelve al paso 1.

---

## Flujo obligatorio

### Fase 0: Definir Spec general (`SPEC.md`)
*(Ejecutar solo si el proyecto aún no tiene `SPEC.md`)*

1. Lee `<SKILL_DIR>/templates/SPEC.md` como estructura base.
2. Si falta contexto, haz preguntas concretas y breves al usuario para definir: problema, stack mínimo, modelo de datos base, **RNF verificables** (solo restricciones medibles, sin adjetivos vagos), **Non-Goals globales** e índice de mini-specs (exactamente 1 línea por característica).
3. Crea `SPEC.md` en la raíz del proyecto. **No crees todavía ningún archivo dentro de `specs/`.**
4. **CHECKPOINT HUMANO:** Muestra `SPEC.md` al usuario, **DETENTE** y espera su aprobación explícita antes de pasar a la Fase 1.

### Fase 1: Definir Mini-Spec activa (`specs/<funcionalidad>.md`)
*(Just-in-time: una sola característica por ciclo)*

1. Selecciona **una sola** característica pendiente del índice de `SPEC.md` (o la que indique el usuario).
2. Lee `<SKILL_DIR>/templates/MINI_SPEC.md` y ayuda al usuario a redactar `specs/<funcionalidad>.md` con: objetivo, contrato de entradas/salidas, **criterios con ID** (caminos felices, errores y casos borde), **RNF locales verificables** (solo si aplican), **Non-Goals locales** y dependencias autorizadas.
3. Confirma que no contradiga ningún `Non-Goal` global de `SPEC.md`.
4. **CHECKPOINT HUMANO:** Muestra la mini-spec al usuario, **DETENTE** y espera su aprobación explícita antes de escribir tests.

### Fase 2: Escribir tests de comportamiento (Fase Roja)
**Regla de oro:** Probar comportamiento observable, nunca estructura interna. Un test bien diseñado debe permitir refactorizar o podar por completo la implementación en la Fase 4 sin romperse mientras el contrato se mantenga. Aplica además **Cómo escribir y presentar tests**.

**Qué tipos de test escribir:**
- **Integración / caja negra (protagonistas):** Prueba el flujo completo de la mini-spec (endpoint HTTP, comando CLI o función pública) contra almacenamiento real efímero (BD en memoria o archivo temporal), verificando respuesta, estado persistido y contrato básico (status/esquema). Cubren aceptación (ATDD) y contrato ligero sin frameworks extra.
- **Unitarios solo para lógica pura:** Úsalos únicamente en cálculos, parsers, validadores o reglas de dominio sin I/O y sin mocks.
- **Fakes / HTTP local solo en bordes externos:** Usa un *fake* en memoria o servidor HTTP local únicamente para servicios fuera de tu control (APIs de terceros, SMTP, pagos, LLMs).

**Qué evitar dentro del bucle STIP:**
- **Mocks de tu propio código** (repositorios, servicios o clases internas): obligan a crear interfaces de una sola implementación e inyección de dependencias innecesaria.
- **Spies / verificación de llamadas internas** (`assert_called_with` o equivalentes): se rompen en falso al simplificar en la Fase 4.
- **E2E lentos de infraestructura completa:** Frenan el bucle `check`; si hacen falta, corren fuera de STIP solo para flujos críticos.

**Pasos obligatorios:**
1. Mapea la mini-spec aprobada a casos concretos sin redundancia: **1–2 caminos felices**, **1 test por cada error esperado**, **1 test por cada caso borde** y **1 test por cada RNF crítico verificable** (global o local) que aplique a esta característica. Cada test cita su criterio (`spec: ID`) y ningún criterio de la mini-spec queda sin test.
2. No escribas todavía la implementación de producción (salvo firmas mínimas vacías si el lenguaje compilado lo exige para que los tests compilen).
3. Ejecuta los tests y verifica que **fallen por la razón esperada** (funcionalidad aún no implementada, no errores de sintaxis en el test).
4. **CHECKPOINT HUMANO + TRASPASO A CONTEXTO LIMPIO:** Muestra los tests, su tabla resumen y su fallo inicial, **DETENTE** y pide al usuario que apruebe y haga `git commit` (o te autorice explícitamente a hacerlo) de la mini-spec y los tests. Ese commit es el ancla inmutable de STIP.
   - **NO inicies la Fase 3 en esta misma sesión** (salvo que, tras el commit, lances un subagente con contexto completamente aislado).
   - Entrega al usuario este prompt listo para pegar en una sesión nueva (`/new` o `/clear`) una vez hecho el commit:
     > `Usa la skill stip para ejecutar la Fase 3 (implementación en contexto limpio) sobre specs/<funcionalidad>.md con --test-path "<ruta_o_glob_tests>" y --test-cmd "<comando_tests>".`

### Fase 3: Anclar e implementar lo mínimo en contexto limpio (máximo 3 intentos)
*(Esta fase se ejecuta en una sesión nueva o subagente aislado, leyendo únicamente `SPEC.md`, la mini-spec activa y los tests commiteados —sin historial de la Fase 0–2)*

1. Con la mini-spec y los tests ya commiteados en `HEAD`, inicia la sesión (puedes repetir `--test-path` si hay varias rutas o globs; omite `--mini-spec` solo si trabajas directamente contra `SPEC.md`):

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" init \
  --test-path "<ruta_o_glob_tests>" \
  --test-cmd "<comando_tests>" \
  --spec "SPEC.md" \
  --mini-spec "specs/<funcionalidad>.md" \
  --max-retries 3
```

Si `init` advierte que los tests ya pasan en el commit base, **detente** y valida con el usuario (salvo en una eliminación de spec, donde es lo esperado; si borraste el archivo de la spec, omite `--mini-spec`). En rojo, `init` muestra el final de la salida: confirma que el fallo es el esperado. Si la suite no llega a ejecutarse (comando inexistente, sin tests), `init` termina con error y no abre sesión. Con una sesión ya activa, `init` se niega a reemplazarla. También se niega si hay specs sin commitear, criterios sin test o tests que citan IDs inexistentes.

2. Escribe la implementación mínima para poner los tests en verde y verifica únicamente con:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" check
```

Actúa según el código de salida:
- **`0` (`HANDOFF_TO_CLEAN_CONTEXT`):** Tests en verde. **NO ejecutes `prune_audit.py` en esta sesión.** Aplica la regla de traspaso a contexto limpio:
  - **Si el entorno soporta subagentes aislados (sin historial previo):** Lanza un subagente limpio con esta única instrucción: *"Usa la skill stip y ejecuta la Fase 4 y Fase 5 sobre la sesión activa (empieza corriendo `loop_guard.py next`)."* No le pases tu explicación ni justifiques tus decisiones de diseño.
  - **Si NO hay subagentes aislados (o el usuario prefiere cambio manual):** **DETENTE**, reporta que la Fase 3 quedó en verde y entrega al usuario este comando listo para pegar en una sesión nueva (`/new` o `/clear`):
    > `Usa la skill stip para continuar con la Fase 4 (poda en contexto limpio).`
- **`1` (FAIL):** Lee el fallo, corrige solo la causa raíz y vuelve a ejecutar `check`.
- **`10` (VIOLATION):** Tocaste archivos de test (el script revirtió los cambios rastreados). Elimina cualquier test nuevo no rastreado y corrige solo código de producción.
- **`11` (SPEC_CHANGED):** Las specs cambiaron durante la sesión. Detente y sigue **Cambio o eliminación de una spec**.
- **`42` (CIRCUIT_BREAKER):** Se agotó el límite de 3 intentos. **DETENTE inmediatamente**, no hagas más cambios y reporta al usuario qué falla para revisar la mini-spec o los tests.

### Fase 4: Podar el diff en contexto limpio (obligatorio antes de cerrar)
*(Esta fase solo se ejecuta en un subagente aislado o en una sesión nueva)*

1. Obtén en un solo paso el paquete completo de auditoría (Non-Goals globales y locales, alertas y diff exacto sin tests) sin explorar archivos innecesarios del repositorio:

```bash
python3 "<SKILL_DIR>/scripts/prune_audit.py" --with-diff
```

2. Audita el diff con mentalidad estricta de revisor externo:
   - Elimina cualquier violación a `Non-Goals` globales o locales, y cualquier dependencia no autorizada (sin recortar salvaguardas exigidas por los **RNF verificables**).
   - Haz *inline* de helpers privados triviales llamados una sola vez que solo añaden indirección (conserva los que reducen anidamiento o dan un nombre claro a una lógica no trivial).
   - Borra interfaces de una sola implementación, wrappers triviales y ramas defensivas para casos imposibles.
   - Evalúa tú el anidamiento (ningún script lo detecta): cuenta niveles lógicos de control de flujo dentro de cada función, sin contar clases, módulos, sangría ni literales de datos. Si hay más de 2 o 3, aplana cuando mejore la lectura. Si el diff no muestra contexto suficiente o sale truncado, abre el archivo.
   - Si el diff ya es mínimo y no tiene nada que recortar, no fuerces cambios estéticos innecesarios.
3. Haz un recorte cada vez y valida con:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" check
```

Cada `check` en verde guarda un snapshot del árbol de trabajo (sin commits). Si devuelve **`20` (PRUNE_REGRESSION)**, restaura el último verde y continúa:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" rollback
```

`rollback` deshace **todo** lo cambiado desde ese verde, incluidos archivos nuevos; no toques otros archivos entre un `check` y el siguiente.

### Fase 5: Puerta final y cierre de la mini-spec
Cuando no quede nada más por simplificar y `check` esté en verde, cierra la sesión:

```bash
python3 "<SKILL_DIR>/scripts/loop_guard.py" finish
```

Solo cuando `finish` devuelva **`0`**:
1. Marca la mini-spec como completada (`[x]`) en el índice de `SPEC.md` (si aplica) y avisa que ese cambio va en el commit: `init` no arranca con specs sin commitear.
2. Entrega al usuario el resumen final (qué se simplificó/podó y el resumen del diff) y deja el árbol de trabajo listo para su revisión antes de `commit`/`push`.
3. **No inicies la siguiente mini-spec automáticamente** hasta que el usuario lo indique.
