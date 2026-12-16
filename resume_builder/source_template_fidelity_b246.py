"""Base-owned project presentation. No evidence or scoring mutations."""
from collections import Counter
import re
from pathlib import Path

VERSION = "b246-source-template-fidelity-v1"
MONTHS = ("January","February","March","April","May","June","July","August",
          "September","October","November","December")
MONTH_MAP = {s.casefold(): i for i,m in enumerate(MONTHS,1)
             for s in (m,m[:3],m+".",m[:3]+".")}
MONTH_MAP.update({"sept":9,"sept.":9})
MONTH = "|".join(sorted(map(re.escape,MONTH_MAP),key=len,reverse=True))
ENDPOINT = rf"(?:(?:{MONTH})\s+)?\d{{4}}"
RANGE = re.compile(rf"^\s*(?P<a>{ENDPOINT})(?P<sep>\s*[-–—−]\s*)(?P<b>{ENDPOINT}|Present|Current|Ongoing)\s*$",re.I)
HEADINGS = {"EDUCATION","WORK EXPERIENCE","EXPERIENCE","PROJECTS","TECHNICAL PROJECTS",
            "SKILLS","TECHNICAL SKILLS","CERTIFICATIONS","AWARDS","PROFILE","SUMMARY",
            "PUBLICATIONS","INTERESTS","VOLUNTEERING","ACHIEVEMENTS"}

def parse_period(text):
    return RANGE.fullmatch(str(text or ""))

def date_fact(text):
    words=text.casefold().split()
    if len(words)==1:
        return (None,int(words[0])) if words[0].isdigit() else (words[0],None)
    return (MONTH_MAP[words[0]],int(words[1]))

def title_key(text):
    # Exact semantic heading, with only presentation whitespace normalized.
    return " ".join(text.split("|",1)[0].split()).casefold()

def project_paragraphs(document):
    active=False
    for p in document.paragraphs:
        heading=p.text.strip().rstrip(":").upper()
        if heading in {"PROJECTS","TECHNICAL PROJECTS"}:
            active=True
            continue
        if active and heading in HEADINGS:
            return
        if active:
            yield p

def inline_header(p):
    left=p.text.split("\t",1)[0]
    if " | " in left:
        return True
    # Parenthesized metadata in the generator is an italic run, not a title.
    before_tab=True
    for run in p.runs:
        chunk=run.text.split("\t",1)[0]
        if before_tab and run.italic is True and chunk.strip().startswith("("):
            return True
        if "\t" in run.text:
            before_tab=False
    return False

def inspect_source(document):
    dates=[]
    for p in document.paragraphs:
        if "\t" in p.text:
            m=parse_period(p.text.rsplit("\t",1)[-1])
            if m:
                dates.append(m)
    separators=Counter(m["sep"] for m in dates)
    # Prefer the majority, and the first observed on ties. Unknown is unchanged.
    sep=separators.most_common(1)[0][0] if separators else None
    month_styles=set()
    for m in dates:
        for endpoint in (m["a"],m["b"]):
            parts=endpoint.split()
            if len(parts)==2:
                token=parts[0]
                full=MONTHS[MONTH_MAP[token.casefold()]-1]
                if full=="May":continue
                month_styles.add("full" if token.casefold()==full.casefold() else
                                 "abbrev_dot" if token.endswith(".") else "abbrev")
    project_dates={}
    layouts=[]
    for p in project_paragraphs(document):
        if "\t" not in p.text:continue
        title,period=p.text.rsplit("\t",1)
        m=parse_period(period)
        if not m:continue
        layouts.append("inline" if inline_header(p) else "stacked")
        key=title_key(title)
        if key in project_dates:
            project_dates[key]=None  # ambiguous; never borrow display dates
        else:
            project_dates[key]=period
    layout=layouts[0] if layouts and len(set(layouts))==1 else "stacked"
    return {"version":VERSION,"layout":layout,
            "layout_detection":"uniform" if layouts and len(set(layouts))==1 else "mixed_or_unknown",
            "separator":sep,"month_style":next(iter(month_styles)) if len(month_styles)==1 else None,
            "project_dates":project_dates}

def resolve_layout(requested, source):
    return source["layout"] if requested=="auto" else requested

def render_period(text,title,source):
    value=str(text or "").strip()
    m=parse_period(value)
    if not m:return value
    other=parse_period(source.get("project_dates",{}).get(title_key(title)))
    if other and tuple(date_fact(other[k]) for k in ("a","b"))==tuple(date_fact(m[k]) for k in ("a","b")):
        a,b=other["a"],other["b"]
    else:
        def month_style(endpoint):
            parts=endpoint.split()
            style=source.get("month_style")
            if len(parts)!=2 or not style:return endpoint
            full=MONTHS[MONTH_MAP[parts[0].casefold()]-1]
            return (full if style=="full" else full[:3]+("." if style=="abbrev_dot" else ""))+" "+parts[1]
        a,b=month_style(m["a"]),month_style(m["b"])
    return a+(source.get("separator") or m["sep"])+b

def set_right_date_tab(paragraph, body_width):
    """Clear inherited competing tabs and add one real body-right tab."""
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu
    # Word tab positions are measured from the left margin; account for right indent.
    pf=paragraph.paragraph_format
    indent=pf.right_indent
    styles=[]
    style=paragraph.style
    seen=set()
    while style is not None and style.style_id not in seen:
        seen.add(style.style_id);styles.append(style)
        if indent is None:indent=style.paragraph_format.right_indent
        style=style.base_style
    position=Emu(int(body_width)-int(indent or 0))
    if position<=0:raise ValueError("Invalid right date tab position")
    inherited={round(t.position.twips) for s in styles for t in s.paragraph_format.tab_stops}
    stops=pf.tab_stops
    stops.clear_all()
    # Explicit w:clear neutralizes inherited tab stops rather than just removing direct ones.
    for pos in sorted(inherited-{round(position.twips)}):
        tabs=paragraph._p.get_or_add_pPr().get_or_add_tabs()
        tab=OxmlElement("w:tab")
        tab.set(qn("w:val"),"clear");tab.set(qn("w:pos"),str(pos))
        tabs.append(tab)
    stops.add_tab_stop(position,WD_TAB_ALIGNMENT.RIGHT)

def audit_rendered_headers(docx_path,pdf_path,expected_layout,*,check_projects=True,source=None):
    """Observe final Word and PDF header layout; no claim/scoring authority.
    Unknown PDF extraction is explicitly unavailable, not a passing receipt.
    """
    result={"version":VERSION,"expected_layout":expected_layout,"status":"unavailable",
            "headers":[],"violations":[],"unresolved":[]}
    if not check_projects:
        result["status"]="not_applicable";return result
    try:
        from docx import Document
        import pymupdf
        document=Document(str(docx_path))
        if len(document.sections)!=1:
            result["unresolved"].append("multiple_sections");return result
        section=document.sections[0]
        with pymupdf.open(str(pdf_path)) as pdf:
            if len(pdf)!=1:
                result["unresolved"].append("not_one_page");return result
            page=pdf[0]
            for p in project_paragraphs(document):
                if "\t" not in p.text:continue
                heading,period=p.text.rsplit("\t",1)
                if not parse_period(period):continue
                title=heading.split(" | ",1)[0].strip()
                if inline_header(p) and " | " not in heading:
                    title="".join(r.text for r in p.runs
                        if "\t" not in r.text and r.italic is not True).strip()
                actual="inline" if inline_header(p) else "stacked"
                record={"title":title,"period":period,"layout":actual}
                result["headers"].append(record)
                if source and source.get("separator") and parse_period(period)["sep"]!=source["separator"]:
                    result["violations"].append({"title":title,"reason":"date_separator_changed"})
                if expected_layout=="stacked" and actual=="inline":
                    result["violations"].append({"title":title,"reason":"header_layout_changed"})
                dates=page.search_for(period)
                titles=page.search_for(title) if title else []
                def complete_date(rect):
                    # search_for may return one rectangle per fragment of a wrapped date.
                    box=pymupdf.Rect(rect.x0-0.5,rect.y0-0.5,rect.x1+0.5,rect.y1+0.5)
                    return " ".join(period.split()) in " ".join(page.get_textbox(box).split())
                full_dates=[d for d in dates if complete_date(d)]
                if dates and not full_dates:
                    result["violations"].append({"title":title,"reason":"date_range_wrapped_or_fragmented"})
                    continue
                dates=full_dates
                if not dates or not titles:
                    result["unresolved"].append({"title":title,"reason":"pdf_text_not_located"});continue
                # Only dates at or after a title, choose closest. Repeated date values
                # in other sections do not authorize an unrelated alignment match.
                pairs=[(t,d) for t in titles for d in dates if d.y0>=t.y0-5]
                if not pairs:
                    result["unresolved"].append({"title":title,"reason":"ambiguous_pdf_match"});continue
                t,d=min(pairs,key=lambda pair:abs(pair[1].y0-pair[0].y0))
                right=page.rect.width-section.right_margin.pt
                # Respect an intentional paragraph right indent, if present.
                indent=p.paragraph_format.right_indent
                style=p.style
                seen=set()
                while indent is None and style is not None and style.style_id not in seen:
                    seen.add(style.style_id)
                    indent=style.paragraph_format.right_indent
                    style=style.base_style
                right-=indent.pt if indent is not None else 0
                slack=right-d.x1
                record.update(date_right_slack_pt=round(slack,2),
                              date_title_y_delta_pt=round(d.y0-t.y0,2))
                # Word/PDF glyph boxes differ slightly, use conservative tolerance.
                if abs(slack)>6 or abs(d.y0-t.y0)>5:
                    result["violations"].append({"title":title,"reason":"date_not_on_title_line_or_right_aligned"})
            if not result["headers"]:
                result["unresolved"].append("no_recognized_project_date_headers")
        result["status"]="failed" if result["violations"] else "unavailable" if result["unresolved"] else "passed"
    except (ImportError,OSError,RuntimeError,ValueError,AttributeError,KeyError) as exc:
        result["unresolved"].append(type(exc).__name__)
    return result
