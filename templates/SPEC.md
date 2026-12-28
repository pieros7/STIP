# SPEC: <Nombre del proyecto>

## 1. Problema
<Describe en 2 o 3 líneas qué problema concreto resuelve el software hoy.>

## 2. Stack y arquitectura mínima
- **Lenguaje / Runtime:** <ej. Go 1.23 / Python 3.12 / TypeScript>
- **Almacenamiento:** <ej. SQLite / PostgreSQL / archivo local>
- **Despliegue:** <ej. binario único / monolito único>
- **Regla:** Librería estándar primero; cero servicios extra (colas, caché distribuida, brokers) sin dolor medido.

## 3. Modelo de datos base
<Lista breve de las entidades, tablas o estructuras centrales. Sin columnas especulativas.>

## 4. Requisitos No Funcionales verificables (RNF)
> **Regla Anti-Sobreingeniería:** Solo restricciones concretas y medibles. Prohibido escribir frases vagas como "rápido, escalable y seguro" (inducen caché, colas y capas innecesarias).
> Da un ID a los que se prueben, por ejemplo `- RNF-01: ...`, y cítalo en su test con `spec: RNF-01`.

- <ej. Precisión decimal exacta en montos (sin `float`)>
- <ej. Operación 100% offline sin llamadas a red externa>
- <ej. Consultas SQL parametrizadas (sin concatenación de strings)>
- <ej. Tiempo de respuesta < 100 ms con 10 000 registros locales>

## 5. Non-Goals globales (Prohibido)
- <ej. Sin sistema de roles ni permisos complejos>
- <ej. Sin abstracción multi-base de datos>
- <ej. Sin arquitectura de plugins ni microservicios>

## 6. Índice de Mini-Specs
> **Regla Anti-Cascada:** Solo 1 línea por característica. NO redactes ni crees los archivos en `specs/` por adelantado; cada mini-spec se escribe *just-in-time* al empezar su ciclo STIP.

- [ ] `specs/nombre.md` — <objetivo concreto en 1 línea>
- [ ] `specs/otro-nombre.md` — <objetivo concreto en 1 línea>
