"""Offline tests for simknowledge (model_dossier, solver_recipe) and knowledge_query."""

import json
import os
import sys
import tempfile
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from src.tools.knowledge_query import _KEYS, query_knowledge
from src.tools.simknowledge import _RECIPES, _catalog_index, _read_dossier


def _make_synthetic_mph(path: str, include_licenses: bool = True) -> None:
    dmodel = """<?xml version="1.0" encoding="UTF-8"?>
<Model>
  <ModelParam>
    <expressions name="U_cell" expr="1.5[V]" descr="Cell voltage"/>
    <expressions name="T0" expr="298.15[K]" descr="Ambient temp"/>
  </ModelParam>
  <Physics tag="tcd" op="TertiaryCurrentDistributionNernstPlanck">
    <PhysicsFeature op="ElectrodeSurface"/>
    <PhysicsFeature op="ElectrodeSurface"/>
    <PhysicsFeature op="Electrolyte"/>
  </Physics>
  <Material op="Common"/>
  <Study tag="std1">
    <Step op="Transient"/>
  </Study>
  <SolverSequence tag="sol1">
    <SolverFeature op="Compile"/>
    <SolverFeature op="Time"/>
  </SolverSequence>
  <explicit geom="geom1" dim="2" entities="1 2 3"/>
</Model>"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("fileversion", "1900:COMSOL 6.3.0.290\n")
        if include_licenses:
            z.writestr("usedlicenses.txt", "COMSOL ELECTROCHEMISTRY\n")
        z.writestr("dmodel.xml", dmodel)
        z.writestr("mesh1.mphbin", b"\x00\x01\x02")


def test_model_dossier_synthetic_and_catalog_crossref():
    with tempfile.TemporaryDirectory() as td:
        mph = os.path.join(td, "sample.mph")
        _make_synthetic_mph(mph)
        d = _read_dossier(mph)
        assert "error" not in d
        assert d["file"] == "sample.mph"
        assert "6.3" in d["fileversion"]
        assert "COMSOL" in d["licenses"]
        assert d["blobs"] == ["mesh1.mphbin"]
        assert d["parameters"]["U_cell"]["expr"] == "1.5[V]"
        assert len(d["physics"]) == 1
        phys = d["physics"][0]
        assert phys["tag"] == "tcd"
        assert phys["feature_types"]["ElectrodeSurface"] == 2
        cat = _catalog_index()
        assert phys["type"] in cat
        assert d["studies"]["std1"] == ["Transient"]
        assert d["solver_sequences"]["sol1"]["n_features"] == 2
        assert d["n_explicit_selections"] == 1
        assert d["explicit_selections"][0]["n_entities"] == 3


def test_model_dossier_optional_members_and_errors():
    with tempfile.TemporaryDirectory() as td:
        # Missing optional usedlicenses.txt should still succeed
        minimal = os.path.join(td, "minimal.mph")
        _make_synthetic_mph(minimal, include_licenses=False)
        d = _read_dossier(minimal)
        assert "error" not in d and d["licenses"] == []

        # Missing file
        err1 = _read_dossier(os.path.join(td, "does_not_exist.mph"))
        assert "error" in err1

        # Not a zip
        bad = os.path.join(td, "bad.mph")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("not a zip")
        err2 = _read_dossier(bad)
        assert "error" in err2

        # Zip missing dmodel.xml
        no_xml = os.path.join(td, "no_xml.mph")
        with zipfile.ZipFile(no_xml, "w") as z:
            z.writestr("fileversion", "1900\n")
        err3 = _read_dossier(no_xml)
        assert "error" in err3


def test_model_dossier_repo_sample():
    sample = os.path.join(REPO_ROOT, "2D_Solenoid.mph")
    if os.path.isfile(sample):
        d = _read_dossier(sample)
        assert "error" not in d
        assert d["fileversion"]
        assert len(d["parameters"]) >= 1


def test_knowledge_query_all_keys_resolve():
    for key in sorted(_KEYS):
        res = query_knowledge(key)
        assert "error" not in res, f"key {key} failed: {res}"
        assert res["key"] == key


def test_knowledge_query_nested_search_across_all_json_assets():
    cases = [
        ("physics_variables", "eta"),
        ("geometry_map", "Block"),
        ("mesh_map", "FreeTet"),
        ("results_map", "PlotGroup"),
        ("material_lib_map", "Copper"),
        ("material_requirement_map", "sigma"),
        ("discretization_index", "LaminarFlow"),
        ("expression_functions", "integrate"),
        ("coupling_wiring", "BFCChemistryCoupling"),
        ("mph_dmodel_schema", "Physics"),
        ("orchestration_map", "Parametric"),
    ]
    for key, q in cases:
        res = query_knowledge(key, query=q, limit=5)
        assert "error" not in res, f"{key}({q}) error: {res}"
        hits = res.get("hits", [])
        assert len(hits) >= 1, f"{key}({q}) returned 0 hits"
        assert len(hits) <= 5
        # Ensure response stays bounded for LLM tool context
        assert len(json.dumps(res, ensure_ascii=False)) < 100_000


def test_knowledge_query_markdown_and_security():
    md = query_knowledge("Heat_SME_solver_recipe")
    assert "content" in md and "pardiso" in md["content"].lower()

    md_q = query_knowledge("CFD_solver_recipe", query="CFL", limit=5)
    assert md_q.get("hits") and any("cfl" in line.lower() for line in md_q["hits"])

    # Path traversal must be rejected by strict _KEYS allowlist
    for bad_key in ("../server", "../../pyproject", "nonexistent_key"):
        res = query_knowledge(bad_key)
        assert "error" in res and "available" in res


def test_solver_recipes_present():
    recipes_dir = os.path.join(REPO_ROOT, "src", "resources", "solver_recipes")
    for alias, fname in _RECIPES.items():
        p = os.path.join(recipes_dir, fname)
        assert os.path.isfile(p), f"missing recipe for {alias}: {p}"


if __name__ == "__main__":
    for name, fn in sorted({k: v for k, v in globals().items()
                            if k.startswith("test_") and callable(v)}.items()):
        fn()
        print(f"PASS {name}")
    print("all simknowledge tests passed")
