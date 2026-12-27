"""Offline inspection of exported application debug bundles; no database access."""
import argparse
import json
from pathlib import Path


def inspect_bundle(bundle):
    workspace = bundle.get("workspace_provenance_debug") or {}
    execution = bundle.get("phase9f_tailoring_execution_debug") or {}
    fit = bundle.get("one_page_fitting_result") or {}
    generations = workspace.get("generations") or []
    return {"application_id": (bundle.get("debug_meta") or {}).get("application_id"),
            "execution_status": execution.get("status"), "execution_stage": execution.get("current_stage"),
            "loaded_generation": (workspace.get("workspace") or {}).get("loaded_generation_id"),
            "generations": [{"generation_id": g.get("generation_id"), "matches_current_phase9e": g.get("matches_current_phase9e")} for g in generations],
            "saved_docx_path": fit.get("docx_path"), "saved_pdf_path": fit.get("pdf_path"),
            "limitations": ["Exported snapshot only; not live database compatibility or artifact authentication.", "Six fingerprint values may be absent from the export."]}


def main():
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--bundle', type=Path)
    mode.add_argument('--db-path', type=Path)
    p.add_argument('--app-id', type=int)
    p.add_argument('--workspace-root', type=Path)
    p.add_argument('--generation-id')
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    if a.bundle:
        report = inspect_bundle(json.loads(a.bundle.read_text(encoding='utf-8-sig')))
    else:
        if a.app_id is None or a.workspace_root is None:
            p.error('--db-path requires --app-id and --workspace-root')
        from diagnostics.inspectors.live_lifecycle_b2550h2a import inspect_live
        report = inspect_live(a.db_path, a.app_id, a.workspace_root, a.generation_id)
    text = json.dumps(report, indent=2)
    if a.output:
        with a.output.open('x', encoding='utf-8') as f:
            f.write(text+'\n')
    print(text)


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    main()
