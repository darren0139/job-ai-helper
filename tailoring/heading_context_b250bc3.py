"""Only remove a publication suffix independently corroborated by its source bullet."""
import re
CONTEXT=re.compile(r'(?:Published|Released) on ([A-Za-z0-9][A-Za-z0-9 .&+_-]{1,40})',re.I)
SUFFIX=re.compile(r'(?P<prefix>.+\b(?:game|application|app)) (?:published|released) on (?P<channel>[A-Za-z0-9][A-Za-z0-9 .&+_-]{1,40})\.',re.I)
UNSAFE=re.compile(r'\b(?:not|never|planned|would|without|instead|unreleased|prototype|another|only|previously|formerly|before|after)\b',re.I)
def publication_context(row):
    context=row.get('resume_header_context')
    if not isinstance(context,list) or any(not isinstance(t,str) for t in context):return set()
    return {m[1].casefold() for t in context if not UNSAFE.search(t) and (m:=CONTEXT.fullmatch(t))}
def trim(row,old):
    if not isinstance(old,str) or UNSAFE.search(old):return None
    m=SUFFIX.fullmatch(old)
    if not m or m['channel'].casefold() not in publication_context(row):return None
    return m['prefix']+'.'
def repeated_count(row):
    return sum(trim(row,t) is not None for t in row.get('draft_bullets',[]))
