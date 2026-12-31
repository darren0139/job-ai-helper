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

# Pure parallel objects with the same action. Keep the grammar closed so
# context, qualification and compound scope cannot move between clauses.
_PARALLEL_ACTION = re.compile(
    r'(?P<verb>implemented|configured|developed|created|built|integrated|added) '
    r'(?P<left>[\w -]+) and (?P=verb) (?P<right>[\w -]+)\.', re.I)
_SCOPE_WORDS = re.compile(
    r'\b(?:and|or|not|only|without|with|using|for|during|in|on|through|via|before|after|except|unless|rather)\b', re.I)


def compact_parallel_action(text):
    match = _PARALLEL_ACTION.fullmatch(text)
    if not match or any(_SCOPE_WORDS.search(match[key]) for key in ('left', 'right')):
        return None
    if match['left'].casefold() == match['right'].casefold():
        return None
    return f"{match['verb']} {match['left']} and {match['right']}."


def candidates(texts):
    for old in texts:
        parallel = compact_parallel_action(old)
        if parallel:
            yield old, None, parallel, 'compact_parallel_action'
        new=test_wording(old)
        if new: yield old,None,new,'group_nested_test_scopes'
        for witness in texts:
            if witness==old: continue
            new=query_wording(witness,old)
            if new: yield old,witness,new,'compact_authenticated_connectivity'
