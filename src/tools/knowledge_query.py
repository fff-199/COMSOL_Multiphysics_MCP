"""Generic knowledge query tool: serve any static JSON/MD from the resources
directory through one MCP interface. Eliminates 'AI needs to know file path' overhead.

Query keys map to files in src/resources/static_catalog/ and src/resources/solver_recipes/:
  geometry_map, mesh_map, results_map, orchestration_map, material_requirement_map,
  material_lib_map, discretization_index, expression_functions, physics_variables,
  coupling_wiring, mph_dmodel_schema, CFD_solver_recipe, EC_solver_recipe,
  Heat_SME_solver_recipe, mph_binary_format
"""
from functools import lru_cache
import json
import os
from typing import Any, Optional

_RES_DIRS = [
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "resources", "static_catalog"),
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                 "resources", "solver_recipes"),
]

# description of each key for the tool docstring (also serves as strict allowlist)
_KEYS = {
    "geometry_map": "135 geometry features / 16 categories + finalize/kernel/tolerance",
    "mesh_map": "46 mesh features / 9 categories + adapt/BLM/reuse mechanics",
    "results_map": "7 result families (plot/dataset/numerical/probe/export/table/evalGroup)",
    "orchestration_map": "3 sweep types essence + batch job command + study schemas",
    "material_requirement_map": "87 models/375 props + 103 physics classes mat.X needs",
    "material_lib_map": "17 official material libraries (battery/fce/corr/acdc...)",
    "discretization_index": "181 interfaces / 371 element-order fields",
    "expression_functions": "165 built-in expression function signatures",
    "physics_variables": "19,170 physics variables with defining expressions",
    "coupling_wiring": "142 coupling classes: arg.X_here conventions + interface refs",
    "mph_dmodel_schema": "338 entity tags in .mph dmodel.xml",
    "CFD_solver_recipe": "CFD default solver: pseudo-transient CFL/PID/Anderson, two-phase segaacc",
    "EC_solver_recipe": "Electrochemistry default solver: initstep=1/pardiso/mumpsalloc",
    "mph_binary_format": ".mph binary format: 17 segment types, LE f64 solution vectors",
    "Heat_SME_solver_recipe": "Heat/Structural solver defaults (4-module comparison + AI guide)",
}

_MAX_INLINE_CHARS = 4000


def _find(key: str) -> Optional[str]:
    if key not in _KEYS:
        return None
    for d in _RES_DIRS:
        for ext in (".json", ".md"):
            p = os.path.join(d, key + ext)
            if os.path.isfile(p):
                return p
    return None


def _is_container_dict(d: dict) -> bool:
    """Return True if d is a grouping container whose values are dicts or lists of dicts."""
    for v in d.values():
        if isinstance(v, dict):
            return True
        if isinstance(v, list) and any(isinstance(item, dict) for item in v):
            return True
    return False


def _compact_summary(val: Any) -> Any:
    if isinstance(val, dict):
        return {k: (f"list[{len(v)}]" if isinstance(v, list)
                    else f"dict[{len(v)}]" if isinstance(v, dict) else v)
                for k, v in list(val.items())[:25]}
    if isinstance(val, list):
        return {"count": len(val), "sample": val[:5]}
    return val


def _search_json(obj: Any, q: str, limit: int, path: str = "", hits: Optional[list] = None) -> list:
    """Recursively search dict/list knowledge JSONs while keeping hit payloads bounded."""
    if hits is None:
        hits = []
    if len(hits) >= limit:
        return hits

    if isinstance(obj, list):
        for idx, item in enumerate(obj):
            if len(hits) >= limit:
                break
            if isinstance(item, dict):
                if _is_container_dict(item) and len(json.dumps(item, ensure_ascii=False)) > _MAX_INLINE_CHARS:
                    _search_json(item, q, limit, f"{path}[{idx}]" if path else f"[{idx}]", hits)
                elif q in json.dumps(item, ensure_ascii=False).lower():
                    label = item.get("class") or item.get("name") or item.get("op") or item.get("id")
                    match_path = f"{path}.{label}" if (path and label) else (label or path or f"[{idx}]")
                    hits.append({"match": match_path, "data": item})
            else:
                if q in str(item).lower():
                    hits.append({"match": f"{path}[{idx}]" if path else f"[{idx}]", "data": item})
        return hits

    if isinstance(obj, dict):
        for k, v in obj.items():
            if len(hits) >= limit:
                break
            child_path = f"{path}.{k}" if path else k
            key_matched = q in k.lower()
            if key_matched:
                serialized = json.dumps(v, ensure_ascii=False)
                if len(serialized) <= _MAX_INLINE_CHARS:
                    hits.append({"match": child_path, "data": v})
                    continue
                hits.append({"match": child_path, "summary": _compact_summary(v)})
                if len(hits) >= limit:
                    break
                # Continue recursing so specific sub-entries inside large matched containers are also surfaced.
                _search_json(v, q, limit, child_path, hits)
                continue

            if isinstance(v, dict):
                if _is_container_dict(v):
                    _search_json(v, q, limit, child_path, hits)
                elif q in json.dumps(v, ensure_ascii=False).lower():
                    hits.append({"match": child_path, "data": v})
            elif isinstance(v, list):
                if any(isinstance(item, (dict, list)) for item in v):
                    _search_json(v, q, limit, child_path, hits)
                elif any(q in str(item).lower() for item in v):
                    hits.append({"match": child_path, "data": v})
            elif isinstance(v, str) and q in v.lower():
                hits.append({"match": child_path, "data": v})

    return hits


@lru_cache(maxsize=None)
def _load_text(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


@lru_cache(maxsize=None)
def _load_json(path: str) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def query_knowledge(key: str, query: Optional[str] = None, limit: int = 20) -> dict:
    """Core offline lookup for knowledge assets (shared by MCP tool and tests)."""
    path = _find(key)
    if not path:
        return {"error": f"unknown key '{key}'", "available": sorted(_KEYS)}
    limit = max(1, min(int(limit), 200))

    if path.endswith(".md"):
        content = _load_text(path)
        if not query:
            return {"key": key, "content": content}
        q = query.lower()
        lines = [line for line in content.splitlines() if q in line.lower()]
        return {"key": key, "query": query, "hits": lines[:limit]}

    data = _load_json(path)

    if not query:
        if isinstance(data, dict):
            summary = {k: (len(v) if isinstance(v, (list, dict)) else v)
                       for k, v in list(data.items())[:10]}
            return {"key": key, "summary": summary, "note": _KEYS.get(key, ""),
                    "full_size": os.path.getsize(path)}
        if isinstance(data, list):
            return {"key": key, "note": _KEYS.get(key, ""), "count": len(data),
                    "sample": data[:limit]}
        return {"key": key, "note": _KEYS.get(key, ""), "data": data}

    hits = _search_json(data, query.lower(), limit)
    return {"key": key, "query": query, "hits": hits[:limit]}


def register_knowledge_query_tools(mcp) -> None:
    @mcp.tool()
    def knowledge_query(key: str, query: Optional[str] = None, limit: int = 20) -> dict:
        """Query the COMSOL knowledge base (offline, no session). Returns structured
        data from the static registries, solver recipes, and format docs.

        Keys: geometry_map, mesh_map, results_map, orchestration_map,
        material_requirement_map, material_lib_map, discretization_index,
        expression_functions, physics_variables, coupling_wiring, mph_dmodel_schema,
        CFD_solver_recipe, EC_solver_recipe, Heat_SME_solver_recipe, mph_binary_format

        Args:
            key: which knowledge asset to query (see list above)
            query: optional sub-query (e.g. search within variables/functions/materials)
            limit: max results when query is used (default 20, max 200)
        """
        return query_knowledge(key=key, query=query, limit=limit)
