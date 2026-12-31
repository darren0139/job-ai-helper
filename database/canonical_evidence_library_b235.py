"""Explicit, reversible promotion to the existing Evidence Library.

Promotion appends verified wording to the existing user_evidence description.
Original sources, historical generations, approvals and Base files are never
modified. No paid calls. The audit table is created only on an explicit write.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from datetime import datetime
from contextlib import closing
import json
import sqlite3

VERSION = 'b235-library-promotion-v1'
TABLE = 'user_evidence_consolidation_b235'


def _digest(data):
    return sha256(data).hexdigest()


def _key(s):
    return ' '.join(str(s or '').split()).casefold()


def _id(row):
    return _digest(json.dumps([row['library_id'], row['canonical'], sorted(row['sources'])],
                              ensure_ascii=False).encode('utf-8'))


def _read_db(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)


def list_promotions(db_path):
    with closing(_read_db(db_path)) as conn:
        if not conn.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?', ('table', TABLE)).fetchone():
            return []
        return [dict(id=i, record=json.loads(r), status=s) for i,r,s in conn.execute(
            f'SELECT id, record_json, status FROM {TABLE} ORDER BY created_at DESC, id')]


def _plan_from_sources(*, projects, actual, base_projects, live_items, frozen_items, verification, to_candidate):
    from tailoring.optimizer_consolidation_b234 import PROOF, _proof_valid
    from tailoring.project_title_resolution_v1 import full_title, mutually_resolve_project
    from tailoring.canonical_achievement_b235 import covered_pairs
    # Resolve all identities together; never use fuzzy/first-hit matching.
    def records(items):
        return [(row, candidate) for row in items if (candidate := to_candidate(row)) is not None]
    live = records(live_items); frozen = records(frozen_items)
    base_rows = list(base_projects)
    lineage = verification['claim_lineage']['verified_project_bullets']
    plans, held = [], []
    for project in projects:
        title = full_title(project)
        for proof in project.get(PROOF, []):
            canonical = proof.get('retained', '')
            def hold(reason):
                held.append({'project':title, 'canonical':canonical, 'reason':reason})
            if proof.get('method') != 'shared_clause_fusion' or not _proof_valid(proof, actual.get(title, [])):
                hold('consolidation_not_reproducible_in_exact_docx'); continue
            if actual[title].count(canonical) != 1:
                hold('canonical_not_unique_in_docx'); continue
            witnesses = [r for r in lineage if r.get('project') == title and r.get('bullet') == canonical
                         and r.get('supported') is True and r.get('numbers_supported') is True]
            if len(witnesses) != 1:
                hold('exact_claim_lineage_missing'); continue
            live_match, _ = mutually_resolve_project(project, projects, [c for _,c in live])
            frozen_match, _ = mutually_resolve_project(project, projects, [c for _,c in frozen])
            base_match, _ = mutually_resolve_project(project, projects, base_rows)
            if live_match is None or frozen_match is None or base_match is None:
                hold('source_project_ambiguous_or_missing'); continue
            live_row = next(r for r,c in live if c is live_match)
            frozen_row = next(r for r,c in frozen if c is frozen_match)
            if live_row['id'] != frozen_row['id']:
                hold('library_identity_changed'); continue
            lt = live_match['evidence_library_evidence']['bullets']
            ft = frozen_match['evidence_library_evidence']['bullets']
            bt = base_match['bullets']
            live_keys, frozen_keys, base_keys = map(lambda xs: {_key(t) for t in xs}, (lt,ft,bt))
            sources = []
            for source in proof['sources']:
                k = _key(source)
                owners = []
                if k in base_keys: owners.append('base')
                if k in live_keys and k in frozen_keys: owners.append('library')
                if not owners: break
                sources.append({'text':source, 'owners':owners, 'sha256':_digest(source.encode('utf-8'))})
            if len(sources) != len(proof['sources']):
                hold('original_source_no_longer_authenticated'); continue
            alternatives = sorted({b for _,b in covered_pairs([canonical,*lt,*bt])})
            # Do not append a style-only variant when the verified original
            # consolidation already exists in the Library (or vice versa).
            from tailoring.optimizer_consolidation_b234 import candidate_wording
            from tailoring.project_narrative_b236 import ci_style_variant
            original = candidate_wording(*proof['sources'])
            equivalent = {_key(canonical)}
            if original:
                equivalent.add(_key(original[0]))
                styled = ci_style_variant(original[0])
                if styled: equivalent.add(_key(styled))
            plan = dict(version=VERSION, project=title, library_id=int(live_row['id']),
                        canonical=canonical, sources=list(proof['sources']), source_witnesses=sources,
                        related_alternatives=alternatives, method=proof['method'],
                        expected_description=live_row['description'],
                        expected_title=live_row['title'], expected_subtitle=live_row.get('subtitle',''),
                        application_id=verification['application_id'], generation_id=verification['generation_id'],
                        verification_fingerprint=verification['verification_fingerprint'],
                        final_docx_sha256=verification['document_analysis']['final_document_sha256'],
                        base_docx_sha256=verification['b228_base_preservation']['base_docx_sha256'],
                        already_present=bool(equivalent & live_keys))
            plan['id'] = _id(plan)
            plans.append(plan)
    return plans, held


def preview_generation(*, generation, execution, verification, repo_root):
    from database import phase9f_tailoring_execution_manager as manager
    from database.user_profile_manager import get_all_evidence_items_for_snapshot
    from tailoring.b228_base_preservation import recorded_approval_matches
    from tailoring.phase9f_final_evidence_comparison_v2_4 import _docx_path, _read_exact_docx_bullets
    from tailoring.project_section_tailor import _evidence_item_to_candidate
    from tailoring.project_title_resolution_v1 import full_title
    from resume_builder.car_retention import evaluate_car_retention
    if not execution or not manager._normal_generation_matches_context(execution=execution,generation=generation):
        raise ValueError('Frozen execution no longer matches this generation.')
    if (verification.get('approval_ready') is not True or not recorded_approval_matches(verification,generation)
            or verification.get('claim_lineage',{}).get('claim_review_required_count') != 0):
        raise ValueError('Current exact Phase 8 approval-ready receipt required; no approval is performed.')
    fit = generation['fit_result']
    path, error = _docx_path(fit,Path(repo_root),generation['application_id'])
    if error or path is None: raise ValueError(error)
    data = path.read_bytes()
    if _digest(data) != verification['document_analysis']['final_document_sha256']:
        raise ValueError('Final DOCX identity mismatch.')
    projects = fit['tailored_projects_used']['recommended_projects']
    actual, error = _read_exact_docx_bullets(BytesIO(data),[full_title(p) for p in projects], strict_layout=True)
    if error: raise ValueError(error)
    prepared = manager._prepare_frozen_phase8_context(execution)
    artifact = manager._resolve_prepared_source_artifact(decision=prepared['decision'],confirmation=prepared['confirmation'],
                    expected_identity=execution['source_artifact'])
    base_data = artifact['artifact_bytes']
    if _digest(base_data) != verification['b228_base_preservation']['base_docx_sha256']:
        raise ValueError('Selected Base identity mismatch.')
    base_rows = prepared['baseline_report']['resume_profile']['projects']
    base_actual, error = _read_exact_docx_bullets(BytesIO(base_data),[full_title(p) for p in base_rows],strict_layout=True)
    if error: raise ValueError(error)
    base_rows = [{**p,'bullets':base_actual[full_title(p)]} for p in base_rows]
    frozen = manager._normal_generation_evidence_pool(execution=execution)['rows']
    live = get_all_evidence_items_for_snapshot(read_only=True)
    plans, held = _plan_from_sources(projects=projects, actual=actual, base_projects=base_rows, live_items=live,
                                     frozen_items=frozen, verification=verification,to_candidate=_evidence_item_to_candidate)
    safe = []
    for row in plans:
        if not evaluate_car_retention(row['sources'],row['canonical']).get('preserves_minimum'):
            held.append({'project':row['project'],'canonical':row['canonical'],'reason':'current_car_gate_failed'})
        else: safe.append(row)
    return safe, held


def _write_plans(db_path, plans):
    """Transaction over existing Library rows only, after fresh authentication."""
    if not plans: return []
    if not Path(db_path).is_file(): raise ValueError('Existing Evidence Library database required.')
    now = datetime.now().isoformat(timespec='seconds')
    conn = sqlite3.connect(db_path)
    try:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE} (
            id TEXT PRIMARY KEY, library_id INTEGER NOT NULL, record_json TEXT NOT NULL,
            before_description TEXT NOT NULL, after_description TEXT NOT NULL,
            status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)''')
        result = []
        # At most one change per project per transaction; no silent merge of
        # independently prepared description revisions.
        if len({p['library_id'] for p in plans}) != len(plans):
            raise ValueError('Multiple promotions to one project require separate verification.')
        for row in plans:
            current = conn.execute('SELECT category,title,subtitle,description FROM user_evidence WHERE id=?',(row['library_id'],)).fetchone()
            if current != ('Project',row['expected_title'],row['expected_subtitle'],row['expected_description']):
                raise ValueError('Library project changed after preview; no promotion was applied.')
            existing = conn.execute(f'SELECT status FROM {TABLE} WHERE id=?',(row['id'],)).fetchone()
            if row['already_present']:
                result.append({'project':row['project'],'status':'already_present'}); continue
            if existing and existing[0]=='active':
                raise ValueError('Previously promoted wording changed; inspect the existing record.')
            before = current[3]; after = before.rstrip()+'\n'+row['canonical']
            audit = {k:v for k,v in row.items() if k not in {'expected_description','already_present'}}
            conn.execute('UPDATE user_evidence SET description=?,updated_at=? WHERE id=?',(after,now,row['library_id']))
            conn.execute(f'''INSERT INTO {TABLE}(id,library_id,record_json,before_description,after_description,status,created_at,updated_at)
                VALUES(?,?,?,?,?,'active',?,?) ON CONFLICT(id) DO UPDATE SET record_json=excluded.record_json,
                before_description=excluded.before_description,after_description=excluded.after_description,status='active',updated_at=excluded.updated_at''',
                (row['id'],row['library_id'],json.dumps(audit,ensure_ascii=False),before,after,now,now))
            result.append({'project':row['project'],'status':'promoted','id':row['id']})
        conn.commit(); return result
    except BaseException:
        conn.rollback(); raise
    finally: conn.close()


def promote_generation(*, generation, execution, verification, repo_root):
    from database.user_profile_manager import DB_PATH
    plans, held = preview_generation(generation=generation,execution=execution,verification=verification,repo_root=repo_root)
    return _write_plans(DB_PATH,plans),held


def revoke(db_path, promotion_id):
    """Restore exact previous description only if no later edit would be lost."""
    if not Path(db_path).is_file(): raise ValueError('Library missing.')
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute(f'SELECT library_id,before_description,after_description,status,record_json FROM {TABLE} WHERE id=?',(promotion_id,)).fetchone()
        if not row or row[3]!='active': raise ValueError('Active promotion not found.')
        original = json.loads(row[4])
        current=conn.execute('SELECT category,title,subtitle,description FROM user_evidence WHERE id=?',(row[0],)).fetchone()
        if current != ('Project',original['expected_title'],original['expected_subtitle'],row[2]):
            raise ValueError('Library edited since promotion. Refusing to overwrite later edits.')
        now=datetime.now().isoformat(timespec='seconds')
        conn.execute('UPDATE user_evidence SET description=?,updated_at=? WHERE id=?',(row[1],now,row[0]))
        conn.execute(f"UPDATE {TABLE} SET status='revoked',updated_at=? WHERE id=?",(now,promotion_id))
