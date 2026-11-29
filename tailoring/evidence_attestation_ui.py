"""Bulk review of exact Evidence Library wordings and applicant-owned source files."""
from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import sqlite3
from zipfile import BadZipFile, ZipFile

import streamlit as st

from database import evidence_attestation_manager as attestation


MAX_SOURCE_BYTES = 32 * 1024 * 1024
STATES = {
    'pending_review': 'Needs review',
    'verified': 'Verified',
    'stale_source_or_lineage': 'Source or lineage unavailable',
}


def load_review_packet(manifest_bytes, archive_bytes):
    if len(manifest_bytes) > 2 * 1024 * 1024:
        raise ValueError('Review manifest exceeds the 2 MB limit')
    data = json.loads(manifest_bytes)
    if not isinstance(data, dict) or not isinstance(data.get('records'), list):
        raise ValueError('The manifest requires an applicant_scope and a records list')
    applicant, records = data.get('applicant_scope'), data['records']
    if not isinstance(applicant, str) or not applicant.strip() or not 0 < len(records) <= 500:
        raise ValueError('The packet requires one applicant scope and 1–500 evidence records')
    if any(not isinstance(row, dict) for row in records):
        raise ValueError('Each review record must be an object')
    references = {row['source_reference'] for row in records
                  if row.get('origin') == 'original_fact' and isinstance(row.get('source_reference'), str)}
    sources = {}
    if archive_bytes is not None:
        with ZipFile(BytesIO(archive_bytes)) as archive:
            entries = archive.infolist()
            if len({entry.filename for entry in entries}) != len(entries):
                raise ValueError('Source archive has duplicate file names')
            applicable = [entry for entry in entries if entry.filename in references and not entry.is_dir()]
            if sum(entry.file_size for entry in applicable) > MAX_SOURCE_BYTES:
                raise ValueError('Referenced source files exceed the 32 MB review limit')
            for entry in applicable:
                name = PurePosixPath(entry.filename)
                if name.is_absolute() or '..' in name.parts or '\\' in entry.filename:
                    raise ValueError('Source references must be relative archive paths')
                sources[entry.filename] = archive.read(entry)
    hashes = {name: sha256(content).hexdigest() for name, content in sources.items()}
    return applicant, records, sources, hashes


def render_evidence_attestation(db_path):
    with st.expander('Bulk review of source-backed evidence'):
        st.caption('Upload a review manifest and its original source files. Historical Library items need explicit source and project ownership before review.')
        manifest = st.file_uploader('Evidence review manifest', type=['json'], key='b226_attestation_manifest')
        archive = st.file_uploader('Original source files', type=['zip'], key='b226_attestation_sources')
        if manifest is None:
            return
        try:
            manifest_bytes = manifest.getvalue()
            source_bytes = archive.getvalue() if archive else None
            applicant, records, sources, hashes = load_review_packet(manifest_bytes, source_bytes)
            args = {'applicant_scope': applicant, 'records': records, 'source_hashes': hashes}
            packet_key = sha256(manifest_bytes).hexdigest() + (sha256(source_bytes).hexdigest() if source_bytes else '')
            uri = Path(db_path).resolve().as_uri()
            with closing(sqlite3.connect(uri+'?mode=ro', uri=True)) as db:
                statuses = attestation.review_status(db, **args)
                payload, digest = attestation.export_verified(db, **args)
        except (ValueError, BadZipFile, OSError, RuntimeError, sqlite3.Error) as error:
            st.error(str(error))
            return

        st.write(f'Applicant scope **{applicant}**')
        flash = st.session_state.pop('b226_attestation_flash', None)
        if flash:
            st.success(flash)
        by_id = {row['evidence_id']: row for row in records}
        projects = sorted({row['project_id'] for row in records})
        project_filter = st.multiselect('Filter projects', projects, key=f'b226_attestation_projects_{packet_key}')
        visible = [row for row in records if not project_filter or row['project_id'] in project_filter]
        st.dataframe([{'Evidence': row['text'], 'Project': row['project_id'], 'Type': row['kind'],
                       'Origin': 'Original fact' if row['origin'] == 'original_fact' else 'AI-derived wording',
                       'Review': STATES[statuses[row['evidence_id']]['review_state']]}
                      for row in visible], hide_index=True, width='stretch')

        def evidence_label(key):
            row = by_id[key]
            return f"{row['project_id']} · {row['text']}"

        detail_id = st.selectbox('Inspect evidence and its sources', [r['evidence_id'] for r in visible],
                                 format_func=evidence_label, key=f'b226_attestation_details_{packet_key}')
        if detail_id:
            detail = by_id[detail_id]
            st.write(detail['text'])
            facts = [detail] if detail['origin'] == 'original_fact' else [
                by_id[key] for key in detail['fact_ids'] if key in by_id]
            for fact in facts:
                reference = fact.get('source_reference')
                st.caption(f"{fact['evidence_id']} · {fact['project_id']} · {reference or 'Source unavailable'}")
                st.write(fact['text'])
                if reference in sources and hashes[reference] == fact.get('source_sha256'):
                    st.download_button('Download original source', sources[reference],
                                       file_name=PurePosixPath(reference).name,
                                       key=f'b226_attestation_source_{packet_key}_{fact["evidence_id"]}',
                                       on_click='ignore')
            if statuses[detail_id]['verification_reference']:
                st.caption('Confirmation ' + statuses[detail_id]['verification_reference'])

        pending = [row['evidence_id'] for row in visible
                   if statuses[row['evidence_id']]['review_state'] == 'pending_review']
        selection = st.multiselect('Wordings to confirm', pending, format_func=evidence_label,
                                   key=f'b226_attestation_select_{packet_key}')
        reviewer = st.text_input('Reviewer name or reference', key='b226_attestation_reviewer')
        role = st.radio('Reviewer role', ['applicant', 'reviewer'], horizontal=True, key='b226_attestation_role')
        consent = st.checkbox('I reviewed the exact wording, source facts, and project ownership for my selection.',
                              key=f'b226_attestation_consent_{packet_key}')
        if st.button('Confirm selected evidence', disabled=not (selection and reviewer.strip() and consent)):
            try:
                with closing(sqlite3.connect(uri+'?mode=rw', uri=True)) as db:
                    attestation.confirm_batch(
                        db, **args, reviewer=reviewer, reviewer_role=role,
                        approved_fingerprints={key: statuses[key]['content_fingerprint'] for key in selection},
                    )
                st.session_state['b226_attestation_flash'] = f'Confirmed {len(selection)} evidence records.'
                st.rerun()
            except (ValueError, sqlite3.Error) as error:
                st.error(str(error))

        if detail_id and statuses[detail_id]['review_state'] == 'verified':
            reason = st.text_input('Reason for withdrawing this confirmation', key=f'b226_attestation_revoke_{detail_id}')
            if st.button('Withdraw this confirmation', disabled=not (reviewer.strip() and reason.strip())):
                try:
                    with closing(sqlite3.connect(uri+'?mode=rw', uri=True)) as db:
                        attestation.revoke(db, applicant_scope=applicant, reviewer=reviewer, reason=reason,
                                           attestation_id=statuses[detail_id]['verification_reference'])
                    st.session_state['b226_attestation_flash'] = 'Confirmation withdrawn.'
                    st.rerun()
                except (ValueError, sqlite3.Error) as error:
                    st.error(str(error))

        verified = sum(row['review_state'] == 'verified' for row in statuses.values())
        st.caption(f'{verified} verified records in this complete B2.24c export · SHA-256 {digest}')
        st.download_button('Download verified evidence JSON', payload, file_name='verified_project_evidence.json',
                           mime='application/json', disabled=not verified, on_click='ignore')
