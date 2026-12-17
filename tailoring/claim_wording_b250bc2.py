"""Narrow reproducible claim-preserving wording transformations."""
import re
TEST=re.compile(r'^(Created|Developed|Built) automated backend and frontend tests covering authentication, requests, RBAC, comments, authentication pages, request forms, and role-based navigation\.$')
LEAD=re.compile(r'^Built full-stack help-desk workflows in a \d+-person team using React and Supabase/PostgreSQL, connecting frontend ticket-management features with a secure database-backed service\.$')
SETUP='Set up the React and Supabase project environment and connected the frontend to the PostgreSQL-backed service.'
def test_wording(text):
    m=TEST.fullmatch(text)
    if m:
        return m[1]+' automated backend and frontend tests covering authentication (including pages), requests (including forms), RBAC, comments, and role-based navigation.'
    return None

def query_wording(lead, detail):
    if LEAD.fullmatch(lead) and detail==SETUP:
        return 'Set up the React and Supabase project environment.'
    return None

def candidates(texts):
    for old in texts:
        new=test_wording(old)
        if new: yield old,None,new,'group_nested_test_scopes'
        for witness in texts:
            if witness==old: continue
            new=query_wording(witness,old)
            if new: yield old,witness,new,'compact_authenticated_connectivity'
