#!/usr/bin/env python
"""Offline material-library reader: parse any data/*.mph material library
(zipped .mph, dmodel.xml typed entities) into a structured map, joined with
the material_requirement_map registry.

Usage:
  python scripts/material_lib_map.py [lib1.mph lib2.mph ...]
  (default: all *_lib.mph under $COMSOL_ROOT/data)
Output: src/resources/static_catalog/material_lib_map.json + console summary.
"""
import glob
import json
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
CAT = os.path.join(REPO_ROOT, "src", "resources", "static_catalog")


def parse_lib(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("dmodel.xml").decode("utf-8", "replace"))
    mats = []
    for m in root.iter("Material"):
        entry = {"name": m.get("name"), "tag": m.get("tag"),
                 "models": [], "n_functions": 0, "function_types": []}
        for mm in m.iter("MaterialModel"):
            entry["models"].append({"op": mm.get("op"), "name": mm.get("name"),
                                    "n_params": len(mm.findall(".//param"))})
        funcs = [f for f in m.iter("FunctionFeature")]
        entry["n_functions"] = len(funcs)
        entry["function_types"] = sorted(set(f.get("op") for f in funcs))
        mats.append(entry)
    return mats


def main():
    if len(sys.argv) > 1:
        libs = sys.argv[1:]
    else:
        comsol_root = os.environ.get("COMSOL_ROOT", "")
        data_dir = os.path.join(comsol_root, "data") if comsol_root else ""
        if not data_dir or not os.path.isdir(data_dir):
            sys.exit("Pass *_lib.mph paths or set COMSOL_ROOT to your COMSOL Multiphysics directory.")
        libs = sorted(glob.glob(os.path.join(data_dir, "*_lib.mph")))

    req_path = os.path.join(CAT, "material_requirement_map.json")
    if os.path.isfile(req_path):
        with open(req_path, encoding="utf-8") as f:
            reg_models = set(json.load(f).get("material_models", {}))
    else:
        reg_models = set()

    out = {}
    for p in libs:
        name = os.path.basename(p)
        try:
            mats = parse_lib(p)
        except Exception as e:
            print(name, "ERR", e)
            continue
        out[name] = {"n_materials": len(mats), "materials": mats}
        in_reg = sum(1 for m in mats for mm in m["models"] if mm["op"] in reg_models)
        total_mm = sum(len(m["models"]) for m in mats)
        nfun = sum(m["n_functions"] for m in mats)
        print(f"{name:32s} materials={len(mats):3d} materialModels={total_mm:3d} "
              f"(registry-hit {in_reg}) functions={nfun}")
        for m in mats[:3]:
            ms = [x["op"] for x in m["models"]][:4]
            print(f"    e.g. {(m['name'] or '')[:44]:46s} models={ms} funcs={m['n_functions']}")
    os.makedirs(CAT, exist_ok=True)
    dst = os.path.join(CAT, "material_lib_map.json")
    with open(dst, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("->", dst)


if __name__ == "__main__":
    main()
