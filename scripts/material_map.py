#!/usr/bin/env python
"""Material <-> physics requirement map generator.

1) Reads materialmodel registry from COMSOL plugins/com.comsol.*.jar plugin.xml
2) Optionally scans a Java source tree (--src-dir) for mat.<prop> references
3) Writes material_requirement_map.json to src/resources/static_catalog/ (or --out)

Usage:
  python scripts/material_map.py [--comsol-root <COMSOL_ROOT>] [--src-dir <DIR>] [--out <JSON>]
"""
import argparse
import glob
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUT = os.path.join(REPO_ROOT, "src", "resources", "static_catalog",
                           "material_requirement_map.json")


def build_material_map(plugins_dir: str, src_dir: str = "", out_path: str = DEFAULT_OUT) -> dict:
    # --- 1) registry ---
    models = {}
    for jp in sorted(glob.glob(os.path.join(plugins_dir, "com.comsol.*.jar"))):
        try:
            with zipfile.ZipFile(jp) as z:
                if "plugin.xml" not in z.namelist():
                    continue
                txt = re.sub(
                    r"[\x00-\x08\x0b\x0c\x0e-\x1f]",
                    "",
                    z.read("plugin.xml").decode("utf-8", "replace").replace("\ufeff", ""),
                )
            r = ET.fromstring(txt)
            mod = os.path.basename(jp).replace("com.comsol.", "").replace("_1.0.0.jar", "")
            for ext in r.iter("extension"):
                if ext.get("point") != "com.comsol.model.physicalquantityprovider":
                    continue
                for el in ext:
                    if el.tag != "materialmodel":
                        continue
                    m = {
                        "module": mod,
                        "parent": el.get("parent"),
                        "descr": el.get("descr"),
                        "properties": [],
                        "model_inputs": [],
                    }
                    for c in el:
                        if c.tag == "materialproperty":
                            m["properties"].append({
                                k: c.get(k)
                                for k in ("name", "materialtype", "unit", "expr",
                                          "physicalquantity", "size", "descr")
                                if c.get(k)
                            })
                        elif c.tag == "modelinput":
                            m["model_inputs"].append(c.get("physicalquantity"))
                    models[el.get("name")] = m
        except Exception:
            continue

    # prop -> supplying models
    prop2models = {}
    for name, m in models.items():
        for p in m["properties"]:
            prop2models.setdefault(p["name"], []).append({
                "model": name,
                "module": m["module"],
                "unit": p.get("unit"),
                "default": p.get("expr"),
            })

    # --- 2) optional mat.X references per class ---
    re_mat = re.compile(r'"mat\.([a-zA-Z_][a-zA-Z0-9_]*)"')
    classes = {}
    if src_dir and os.path.isdir(src_dir):
        for root, _, files in os.walk(src_dir):
            for fn in files:
                if not fn.endswith(".java"):
                    continue
                fp = os.path.join(root, fn)
                rel = os.path.relpath(fp, src_dir).replace("\\", "/")
                with open(fp, encoding="utf-8", errors="replace") as f:
                    txt = f.read()
                refs = sorted(set(re_mat.findall(txt)))
                if refs:
                    classes[rel] = refs

    # --- 3) join summary ---
    unsupplied = {}
    for rel, refs in classes.items():
        for p in refs:
            if p not in prop2models:
                unsupplied.setdefault(p, []).append(rel.split("/")[-1])

    summary = {
        "registry": {"n_material_models": len(models)},
        "physics_side": {"n_classes_referencing_mat": len(classes)},
        "props_total": len(prop2models),
        "props_unsupplied_by_registry": {k: v[:3] for k, v in sorted(unsupplied.items())[:20]},
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    top = sorted(classes.items(), key=lambda x: -len(x[1]))[:8]
    for rel, refs in top:
        print(f"  {rel.split('/')[-1]:45s} uses {len(refs)} mat props")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    payload = {
        "material_models": models,
        "prop2supplying_models": prop2models,
        "physics_class_mat_refs": classes,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    print("wrote", out_path)
    return payload


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--comsol-root", default=os.environ.get("COMSOL_ROOT", ""),
                    help="COMSOL Multiphysics root directory (or set COMSOL_ROOT)")
    ap.add_argument("--src-dir", default="",
                    help="Optional Java source directory to scan for mat.<prop> references")
    ap.add_argument("--out", default=DEFAULT_OUT,
                    help="Output JSON path (default: src/resources/static_catalog/material_requirement_map.json)")
    args = ap.parse_args()
    plugins_dir = os.path.join(args.comsol_root, "plugins") if args.comsol_root else ""
    if not plugins_dir or not os.path.isdir(plugins_dir):
        sys.exit(f"COMSOL plugins directory not found (pass --comsol-root or set COMSOL_ROOT): {plugins_dir!r}")
    build_material_map(plugins_dir, args.src_dir, args.out)


if __name__ == "__main__":
    main()
