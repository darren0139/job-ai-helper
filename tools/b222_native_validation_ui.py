"""Read-only Streamlit inspector for a native exact-document recognition replay."""
import json
import os
from pathlib import Path

import streamlit as st

from analysis_stability.stable_evidence_scoring import SCORING_VERSION
from tailoring.owned_recognition_selection import ACTIVE, ENV, TOKEN

st.set_page_config(page_title='Native recognition validation', layout='wide')
st.title('Native recognition validation')
st.caption('Scorer')
st.code(SCORING_VERSION, language=None)
configured = os.environ.get('JOB_AI_HELPER_NATIVE_VALIDATION_RECEIPT')
uploaded = st.file_uploader('Exact-document replay receipt', type=['json'])
if not configured and uploaded is None:
    st.info(f'Set {ENV} to {TOKEN} before starting this process to inspect the opt-in scorer.')
    st.stop()
try:
    receipt = json.loads(uploaded.getvalue() if uploaded is not None else Path(configured).read_bytes())
    if (receipt['scoring_version'] != SCORING_VERSION
            or receipt['document_authority'] != 'exact_historical_bytes_replayed'):
        raise ValueError('Receipt scorer or document authority does not match this process')
    cases = {r['application_id']: r for r in receipt['cases'] if r['comparable']}
    if not cases:
        raise ValueError('No independently comparable archived cases')
    st.caption('Opt-in full-stack and API recognition active' if ACTIVE else 'Baseline recognition active')
    choice = st.selectbox('Application', cases, format_func=lambda app: f'App {app}')
    case = cases[choice]
    metrics = st.columns(2)
    metrics[0].metric('Selected Base Job Match', case['job_match'][0])
    metrics[1].metric('Fitted Job Match', case['job_match'][1])
    st.caption('Fresh replay of preserved document bytes')
    rows = []
    for rid, tailored in case['phase8_after'].items():
        prior = case['phase8_before'][rid]
        final = case['best_of_fitted'][rid]
        rows.append({'Requirement ID': rid, 'Base': prior['label'], 'Phase 8': tailored['label'],
                     'Best-of document readback': final['label']})
    if rows:
        st.dataframe(rows, hide_index=True, width='stretch')
    else:
        st.info('This JD has no recognized full-stack or API development atom.')
    with st.expander('Project ranking and source evidence'):
        for title, observations in case['candidate_ranking'].items():
            st.markdown(f'**{title}**')
            for rid, match in observations.items():
                st.write(rid, match['label'])
                source = match.get('source_comparison')
                if source:
                    st.caption(f"Base {source['resume']} · Verified Library {source['evidence_library']}")
                for wording in match['snippets']:
                    st.write(wording)
    with st.expander('Exact document and JD identities'):
        st.json({k: case[k] for k in ('generation_id', 'jd_sha256', 'base_sha256', 'fitted_sha256')})
except (OSError, ValueError, KeyError, TypeError) as exc:
    st.error(str(exc))
