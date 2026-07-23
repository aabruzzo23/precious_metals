# Annotated Source Trace — `services/pipeline_runner.py`

> Symbol-by-symbol trace of the pipeline executor. Same format as the other
> `TRACE_*.md` files: **what / why / where created / constructed by / used in /
> why it matters / trace map**. Low-altitude companion to `DEVELOPER.md` §3 (the
> pipeline) & §5 (the three shared services).

## Overview

`PipelineRunner` is the platform's **"compute derived tables" authority**. Given a set
of pipeline keys, it works out the **correct order** to build them (a topological sort
of the dependency graph) and then **runs each transform**, feeding it its inputs and
saving its outputs.

It is generic in the same way the other services are: the runner contains **no
business logic**. All the actual computation lives in project-defined transform
**functions**; the runner only orchestrates — resolve order, fetch inputs, call the
function, save results. Projects contribute two things via
`TRANSFORMATION_PIPELINES`: a **dependency map** (`depends_on`) and a **function**.

Four capabilities, from the docstring:

1. **Topological sort** — pipelines execute in dependency order (Kahn's algorithm).
2. **Self-reference support** — a pipeline may depend on its *own* previous output
   (e.g. to preserve enrichment across rebuilds) without creating a false cycle.
3. **Multi-table output** — a transform may return a `dict` of DataFrames, each saved
   separately.
4. **Missing-dependency handling** — a table that doesn't exist yet is passed as an
   **empty DataFrame**, so first runs don't crash.

The runner is a **two-phase** design: `get_build_plan` (decide the order) then
`execute_build_plan` (do the work).

---

# Section 1 — Module docstring (lines 3–14)

- **What:** declares the runner generic ("projects only define dependency maps and
  functions") and lists the four features above.
- **Why it matters:** it draws the line — **order and I/O are the runner's job;
  computation is the project's.** That separation is why one runner serves every
  project's pipelines unchanged.

---

# Section 2 — Imports (lines 17–24)

```python
from __future__ import annotations
import logging
from collections import defaultdict, deque      # line 20
from services.data_registry import DataRegistry  # line 22
logger = logging.getLogger(__name__)
```

| Import | Used for |
|---|---|
| `defaultdict, deque` | the Kahn's-algorithm graph (`in_degree`, `adjacency`) and BFS queue |
| `DataRegistry` | the runner builds its **own** registry to read inputs & save outputs |

- **Note:** `pandas` is **not** imported at module top — it's imported *locally* inside
  the missing-dependency fallback (line 180, `import pandas as _pd`). A deliberate
  micro-optimization: pandas is only needed on the rare empty-DataFrame path.

---

# Section 3 — `class PipelineRunner` & `__init__` (lines 27–38)

```python
def __init__(self, all_projects: dict):
    self.all_projects = all_projects
    self.data_registry = DataRegistry(all_projects=all_projects)   # line 38
```

- **What:** stores the project registry and constructs its **own** `DataRegistry`.
- **`self.data_registry = DataRegistry(...)` — why its own:** the runner needs to read
  dependency tables and write outputs, so it holds a registry directly rather than
  receiving one. **Consequence:** this creates *another* SQLAlchemy engine — the same
  redundancy noted in the `main_app.py` trace (Appendix B there). Harmless (stateless,
  same config), but a shared registry would remove the duplicate engine.
- **Where constructed:** `main_app.py` line 73, `dash_app/services.py`, and `manage.py`
  (which drives `run-project` / `run-all`). Each passes `ALL_PROJECTS`.
- **Trace map:**
  ```
  PipelineRunner(all_projects=ALL_PROJECTS)
     ├─ self.all_projects
     └─ DataRegistry(all_projects=ALL_PROJECTS)  → self.data_registry (own engine)
  ```

---

# Section 4 — `get_build_plan(target_asset_ids)` (lines 44–137)

The DAG resolver. Turns a set of pipeline keys into an ordered list where every
pipeline runs **after** the pipelines it depends on.

## Short-circuit (lines 72–73)

```python
if len(target_asset_ids) <= 1:
    return target_asset_ids
```

- Zero or one pipeline has nothing to order — return as-is.

## Build the pipeline-to-pipeline graph (lines 76–100)

```python
pipeline_outputs = set(target_asset_ids)
pipeline_deps: dict[str, set[str]] = {}
for pipeline_key in target_asset_ids:
    depends_on = self._get_pipeline_depends_on(pipeline_key)
    if depends_on is None:
        continue
    upstream_pipelines = set()
    for dep in depends_on:
        if dep in pipeline_outputs and dep != pipeline_key:   # line 88
            upstream_pipelines.add(dep)
    pipeline_deps[pipeline_key] = upstream_pipelines
for key in target_asset_ids:                                  # lines 98–100
    pipeline_deps.setdefault-style guard → every key present
```

- **The key filter (line 88):** an edge is added **only** when a dependency is *itself
  another pipeline output* in the target set **and** is not the pipeline itself.
  - **Raw tables are ignored here.** `depends_on` often lists raw tables (e.g.
    `holdings_raw`, `spot_prices_raw`) — those aren't pipeline keys, so they create no
    ordering edge. They're fetched later at execution, not scheduled.
  - **Self-references are excluded (`dep != pipeline_key`).** A pipeline that depends
    on its own prior output (for enrichment preservation) would otherwise look like a
    1-node cycle. Excluding it keeps the graph acyclic while still allowing the
    self-input to be fetched at execution time (Section 7).
- Lines 98–100 ensure **every** target key appears in the graph, even ones with no
  pipeline dependencies, so none are dropped from the sort.

## Kahn's algorithm (lines 102–137)

```python
in_degree = defaultdict(int); adjacency = defaultdict(list)
for node, deps in pipeline_deps.items():
    in_degree.setdefault(node, 0)
    for dep in deps:
        adjacency[dep].append(node)     # dep → node edge
        in_degree[node] += 1
queue = deque(n for n in target_asset_ids if in_degree.get(n, 0) == 0)  # roots first
sorted_plan = []
while queue:
    node = queue.popleft(); sorted_plan.append(node)
    for downstream in adjacency.get(node, []):
        in_degree[downstream] -= 1
        if in_degree[downstream] == 0:
            queue.append(downstream)
if len(sorted_plan) != len(target_asset_ids):        # line 129 — cycle detection
    raise ValueError("Circular dependency detected ...")
return sorted_plan
```

- **How it sorts:** start from nodes with **zero incoming edges** (no pipeline
  dependencies), emit them, decrement their downstream neighbors' in-degrees, and
  enqueue any that reach zero — classic Kahn BFS. Result: dependencies always precede
  dependents.
- **Cycle detection (lines 129–134):** if a real cycle exists, some nodes never reach
  in-degree 0, so `sorted_plan` is shorter than the input — the length mismatch raises
  a `ValueError` naming the stuck pipelines and pointing at their `depends_on` fields.
- **Trace map:**
  ```
  get_build_plan([keys])
     ├─ for each key: _get_pipeline_depends_on() → keep deps that are other pipeline outputs
     │       (raw tables ignored; self-refs excluded)
     ├─ Kahn: in_degree + adjacency → queue(roots) → BFS → sorted_plan
     └─ len mismatch? → ValueError (cycle)   else → ordered list
  ```

---

# Section 5 — `_get_pipeline_depends_on(pipeline_key)` (lines 139–145)

```python
for project_module in self.all_projects.values():
    pipelines = getattr(project_module, "TRANSFORMATION_PIPELINES", {})
    if pipeline_key in pipelines:
        return pipelines[pipeline_key].get("depends_on", [])
return None
```

- **What:** finds a pipeline's `depends_on` list by scanning every project's
  `TRANSFORMATION_PIPELINES`. Returns `None` if the key belongs to no project.
- **Why scan all projects:** pipeline keys are looked up **globally**, not per-project
  — the runner is handed keys and finds whichever project owns each. `getattr(..., {})`
  keeps projects without pipelines from erroring.

---

# Section 6 — `execute_build_plan(build_plan)` (lines 151–158)

```python
for pipeline_key in build_plan:
    self._execute_single_pipeline(pipeline_key)
```

- **What:** runs each pipeline **in the given order** — which is assumed to already be
  the topologically sorted output of `get_build_plan`.
- **Why it's this thin:** phase 1 (`get_build_plan`) did the hard part; phase 2 just
  walks the list. Keeping them separate means the plan can be logged/inspected before
  anything is executed.

---

# Section 7 — `_execute_single_pipeline(pipeline_key)` (lines 160–216)

The workhorse — find the pipeline, fetch inputs, run the function, save outputs.

## Find the owning project (lines 165–167)

```python
for project_name, project_module in self.all_projects.items():
    if pipeline_key in project_module.TRANSFORMATION_PIPELINES:
        pipeline_definition = project_module.TRANSFORMATION_PIPELINES[pipeline_key]
```

- Scans projects for the one that defines this key; falls through to a `ValueError`
  (line 216) if none do.

## Fetch inputs, with the empty-DataFrame fallback (lines 169–185)

```python
input_data = {}
for dependency_name in pipeline_definition["depends_on"]:
    try:
        input_data[dependency_name] = self.data_registry.get_asset(
            schema_name=project_module.SCHEMA_NAME, table_name=dependency_name)
    except Exception:
        import pandas as _pd
        input_data[dependency_name] = _pd.DataFrame()   # empty on first run
        logger.info("Dependency '%s' not found — passing empty DataFrame", dependency_name)
```

- **What:** loads **every** `depends_on` table (raw *and* pipeline-produced) into a
  dict keyed by table name.
- **The fallback that makes first runs work:** if a dependency table doesn't exist yet
  — most importantly a pipeline's **own** output on the very first run
  (self-reference for enrichment preservation) — `get_asset` raises, and the runner
  substitutes an **empty DataFrame**. This is why **transforms must tolerate empty
  inputs**: on run #1 the self-input is empty; on later runs it holds the prior output.

## Run the transform — inputs passed by keyword (lines 187–191)

```python
result = pipeline_definition["function"](**input_data)
```

- **The load-bearing contract:** inputs are passed with `**input_data`, whose keys are
  the **`depends_on` table names**. So a transform's **parameter names must match its
  `depends_on` entries exactly** (`def build_positions(holdings_raw, spot_prices_raw):`).
  This is the single most important thing to get right when writing a transform.
- The runner stays fully generic here — it calls an opaque function and hands back the
  result; all domain logic is inside that function.

## Save outputs — single or multi-table (lines 193–214)

```python
if isinstance(result, dict):
    for output_name, output_df in result.items():
        self.data_registry.save_asset(schema_name=..., table_name=output_name,
                                       df=output_df, load_mode="replace")
else:
    self.data_registry.save_asset(schema_name=..., table_name=pipeline_key,
                                   df=result, load_mode="replace")
```

- **Two return shapes:**
  - a **single DataFrame** → saved as the table named by `pipeline_key`.
  - a **`dict` of `{table_name: DataFrame}`** → each entry saved separately (multi-table
    output, e.g. a pipeline that emits a main table *and* a deltas table).
- **Always `load_mode="replace"`:** every run **rebuilds outputs from scratch**. This
  is the flip side of self-reference + empty-df tolerance: because the table is
  replaced wholesale, any manual/enrichment data must be **carried forward by the
  transform** (which reads its own prior output as an input), not left sitting in the
  table.
- **Fall-through (line 216):** if no project owned the key, `raise ValueError(f"No
  pipeline configuration found for: {pipeline_key}")`.
- **Trace map:**
  ```
  _execute_single_pipeline(key)
     ├─ find project owning key   (else ValueError)
     ├─ for each depends_on: get_asset(schema, dep)  (missing → empty DataFrame)
     ├─ result = function(**input_data)   (params ↔ depends_on names)
     └─ dict?  each → save_asset(replace)
        else   → save_asset(key, replace)
  ```

---

# Appendix A — The pipeline contract (what a transform author must honor)

| Rule | Enforced by |
|---|---|
| Parameter names **==** `depends_on` table names | `function(**input_data)` (line 191) |
| Must tolerate an **empty** input DataFrame on first run | the try/except fallback (lines 176–185) |
| Returns one DataFrame **or** `{table: df}` | the save branch (lines 196–211) |
| Outputs are **replaced**, so carry manual data forward via a self-dependency | `load_mode="replace"` (lines 202/210) |

# Appendix B — Self-reference in two runs (enrichment preservation)

A pipeline like `master_roster` that lists **itself** in `depends_on`:

```
Run #1  master_roster table doesn't exist
        → get_asset raises → empty DataFrame passed as the self-input
        → transform builds from raw sources only → save_asset(replace)

Run #2  master_roster now exists (with any manual enrichment)
        → get_asset returns it → transform merges new raw data with prior
          enrichment → save_asset(replace) rewrites it
```

`get_build_plan` **excludes** the self-edge (line 88) so this isn't seen as a cycle;
`_execute_single_pipeline` still **fetches** the self-input (with the empty-df
fallback) so the enrichment-preservation pattern works. The two halves cooperate.

# Appendix C — Why this file is thin and generic

The runner never imports a project, a UI, or a transform. It reads
`TRANSFORMATION_PIPELINES` off whatever project owns a key, and it calls
`DataRegistry` for all I/O. Order-resolution (Kahn's) and orchestration are the only
logic here — everything domain-specific is in the project transform functions it
invokes. That is what lets one runner serve every project, and what makes it testable
with a fake `all_projects` and a mocked registry.

*Trust the symbol names over the line numbers if the file has moved.*
