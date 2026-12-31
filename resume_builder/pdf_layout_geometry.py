"""Measurements of rendered résumé geometry. DOCX margins describe the usable box."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from math import isfinite
from zipfile import BadZipFile

from docx.opc.exceptions import OpcError

VERSION = "b228-native-layout-geometry-v6-project-vertical-opportunities"
_HEADINGS = {
    "EDUCATION", "WORK EXPERIENCE", "EXPERIENCE", "PROJECTS", "TECHNICAL PROJECTS",
    "SKILLS", "TECHNICAL SKILLS", "CERTIFICATIONS", "AWARDS", "PROFILE", "SUMMARY",
}


def measure_resume_layout(pdf_path, docx_path, *, skill_categories=()):
    if not pdf_path or not docx_path:
        return {}
    try:
        import pymupdf
        from docx import Document

        sections = Document(str(docx_path)).sections
        if len(sections) != 1:
            return {"version": VERSION, "status": "multiple_docx_sections"}
        section = sections[0]
        margins = [getattr(section, key) for key in ("left_margin", "top_margin", "right_margin", "bottom_margin")]
        if any(value is None for value in margins):
            return {"version": VERSION, "status": "unresolved_docx_margins"}
        left, top, right, bottom = [value.pt for value in margins]
        from resume_builder.native_render_cache_b230 import _hash, _json_hash, active_render_cache

        cache = active_render_cache()
        key = None
        categories = tuple(skill_categories)
        if cache is not None:
            pdf_bytes = Path(pdf_path).read_bytes()
            key = _json_hash([VERSION, pymupdf.VersionBind, _hash(pdf_bytes),
                              [left, top, right, bottom], categories,
                              None if cache.cross_application else cache.application_id])
            cached = cache.get_layout(key)
            if cached is not None:
                return cached
            document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        else:
            document = pymupdf.open(str(pdf_path))
        with document as doc:
            flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
            pages = [_measure_page(page, left, top, right, bottom, categories, flags) for page in doc]
        result = {"version": VERSION, "status": "measured", "pages": pages}
        if key is not None:
            cache.put_layout(key, result)
        return result
    except (ImportError, OSError, RuntimeError, ValueError, AttributeError, BadZipFile, OpcError):
        return {"version": VERSION, "status": "measurement_unavailable"}


def _measure_page(page, left, top, right, bottom, skill_categories, flags):
    body_right, body_bottom = page.rect.width - right, page.rect.height - bottom
    width = max(1.0, body_right - left)
    height = max(1.0, body_bottom - top)
    layout = page.get_text("rawdict", flags=flags)
    lines = []
    advances_by_style = {}
    for block in layout["blocks"]:
        for line in block.get("lines", []):
            spans = line["spans"]
            text = "".join(char["c"] for span in spans for char in span["chars"]).strip()
            if text and line["dir"][0] > 0.99:
                for span in spans:
                    style = (span["font"], span["size"], span["flags"])
                    samples = advances_by_style.setdefault(style, {})
                    chars = span["chars"]
                    for index, char in enumerate(chars):
                        advance = (chars[index + 1]["origin"][0] - char["origin"][0]
                                   if index + 1 < len(chars) else char["bbox"][2] - char["origin"][0])
                        if 0 < advance <= span["size"] * 2:
                            samples.setdefault(char["c"], []).append(advance)
                tail = spans[-1]
                lines.append((line["bbox"], text, (tail["font"], tail["size"], tail["flags"])))
    lines.sort(key=lambda row: (round(row[0][1], 0), row[0][0]))
    skill_lines = {}
    project_lines = []
    project_text_lines = []
    previous = None
    current_section = ""
    active_category = None
    gaps = {"between_sections": [], "within_sections": []}
    text_heights = [box[3] - box[1] for box, _, _ in lines]
    gap_threshold = max(4.0, median(text_heights) * 0.55) if text_heights else 4.0
    for box, text, tail_style in lines:
        heading = text.upper().rstrip(":")
        is_heading = heading in _HEADINGS
        if previous and box[1] - previous > gap_threshold:
            lane = "between_sections" if is_heading else "within_sections"
            gaps[lane].append({"preceding_bottom_pt": round(previous, 2),
                               "next_top_pt": round(box[1], 2),
                               "gap_pt": round(box[1] - previous, 2),
                               "section": heading if is_heading else current_section})
        previous = max(previous or 0.0, box[3])
        if is_heading:
            active_category = None
            current_section = heading
        elif current_section in {"PROJECTS", "TECHNICAL PROJECTS"}:
            project_text_lines.append((box, text, tail_style))
            project_lines.append({"width_pt": round(box[2] - box[0], 2),
                                  "height_pt": round(box[3] - box[1], 2),
                                  "top_pt": round(box[1], 2), "bottom_pt": round(box[3], 2),
                                  "left_pt": round(box[0], 2), "right_pt": round(box[2], 2),
                                  "text_sha256": _line_identity(text)})
        elif current_section in {"SKILLS", "TECHNICAL SKILLS"}:
            for category in skill_categories:
                if text.casefold().startswith(category.casefold() + ":"):
                    active_category = category
                    break
            if active_category:
                glyphs = {char: round(median(samples), 3)
                          for char, samples in advances_by_style.get(tail_style, {}).items()}
                skill_lines.setdefault(active_category, []).append({
                    "width_pt": round(box[2] - box[0], 2),
                    "right_slack_pt": round(max(0, body_right - box[2]), 2),
                    "characters": len(text),
                    "bottom_pt": round(box[3], 2),
                    "glyph_advances_pt": glyphs,
                })
    # A complete Skills paragraph on an actual PDF line is stronger
    # evidence than inferring no wrapping from a category heading alone.
    # Matching the full text also works when Skills continues on a new page.
    prefixes = tuple(f"{category.casefold()}:" for category in skill_categories)
    complete_skill_line_ids = sorted({_line_identity(text) for _, text, _ in lines
                                      if text.casefold().startswith(prefixes)})
    top_y = min((box[1] for box, _, _ in lines), default=top)
    bottom_y = max((box[3] for box, _, _ in lines), default=top)
    return {
        "page_size_pt": [round(page.rect.width, 2), round(page.rect.height, 2)],
        "margins_pt": {"left": left, "top": top, "right": right, "bottom": bottom},
        "usable_width_pt": round(width, 2), "usable_height_pt": round(height, 2),
        "first_text_top_pt": round(top_y, 2), "last_text_bottom_pt": round(bottom_y, 2),
        "vertical_text_extent_pt": round(bottom_y - top_y, 2),
        "unused_top_body_pt": round(max(0, top_y - top), 2),
        "unused_bottom_body_pt": round(max(0, body_bottom - bottom_y), 2),
        "text_above_body_pt": round(max(0, top - top_y), 2),
        "text_below_body_pt": round(max(0, bottom_y - body_bottom), 2),
        "mean_horizontal_line_utilization": round(mean(min(1.0, (box[2] - box[0]) / width)
                                                       for box, _, _ in lines), 4) if lines else None,
        "line_count": len(lines),
        "complete_skill_line_ids": complete_skill_line_ids,
        "skill_categories": {key: {"line_count": len(rows), "wrapped_lines": len(rows) - 1,
                                   "last_line": rows[-1]} for key, rows in skill_lines.items()},
        "project_line_measurements": project_lines,
        "project_wrap_opportunities": _project_wrap_opportunities(
            project_text_lines, body_right, width, advances_by_style),
        "observed_internal_gaps": gaps,
    }


def _project_wrap_opportunities(lines, body_right, body_width, advances):
    """Hash measured adjacent project fragments for exact source matching.

    Only short continuations are actionable hints. Their adjacent text must
    match an entire authenticated bullet before a caller can use the hint.
    """
    opportunities = []
    for (first, start, style), (tail, end, _) in zip(lines, lines[1:]):
        first_width, tail_width = first[2] - first[0], tail[2] - tail[0]
        if (first_width < body_width * .6 or tail_width > body_width * .3
                or tail[1] <= first[1] or tail[1] - first[3] > 5):
            continue
        source = start.lstrip('•▪◦‣\u2022 ') + ' ' + end
        glyphs = {char: round(median(samples), 3)
                  for char, samples in advances.get(style, {}).items()}
        opportunities.append({
            'source_sha256': _line_identity(source),
            'first_width_pt': round(first_width, 2),
            'tail_width_pt': round(tail_width, 2),
            'available_width_pt': round(body_right - first[0], 2),
            'mean_advance_pt': round(first_width / len(start), 3),
            'glyph_advances_pt': glyphs,
        })
    return opportunities


def estimate_project_line_recovery(layout, source, replacement):
    """Return a measured-tail opportunity with a width estimate, never a fit verdict."""
    pages = (layout or {}).get('pages') or []
    if len(pages) != 1:
        return None
    matches = [record for record in pages[0].get('project_wrap_opportunities', [])
               if record.get('source_sha256') == _line_identity(source)]
    if len(matches) != 1:
        return None
    record = matches[0]
    if record['mean_advance_pt'] <= 0:
        return None
    estimated = sum(record['glyph_advances_pt'].get(char, record['mean_advance_pt'])
                    for char in replacement)
    if estimated > record['available_width_pt'] - 2.0:
        return None
    return {'source_sha256': record['source_sha256'],
            'measured_tail_width_pt': record['tail_width_pt'],
            'available_width_pt': record['available_width_pt'],
            'estimated_replacement_width_pt': round(estimated, 2),
            'estimated_recovered_lines': 1}


def measured_project_line_pitch(layout):
    """Estimate a vertical line cost from native physical row positions."""
    pages = (layout or {}).get('pages') or []
    if len(pages) != 1:
        return None
    lines = pages[0].get('project_line_measurements') or []
    try:
        heights = [float(line['height_pt']) for line in lines]
        if not heights or any(not isfinite(value) or value <= 0 for value in heights):
            return None
        tops = []
        for top in sorted(float(line['top_pt']) for line in lines):
            if not isfinite(top):
                return None
            if not tops or top - tops[-1] > 3:
                tops.append(top)
        height = median(heights)
        pitches = [b-a for a,b in zip(tops, tops[1:]) if 3 < b-a <= 2*height]
        return round(median(pitches), 2) if pitches else None
    except (KeyError, ValueError, TypeError):
        return None


def project_vertical_opportunities(layout, projects, header_audit, *, metadata_style='pipes'):
    """Observe physical project rows, gaps and compatible stacked header tails.

    Header comparisons require exact native title/date/metadata matches. A
    measured gap is consumption, not permission to change explicit spacing.
    """
    from resume_builder.project_header_format import build_project_title, format_project_metadata

    pages = (layout or {}).get('pages') or []
    if len(pages) != 1:
        return None
    page = pages[0]
    lines = page.get('project_line_measurements') or []
    if not lines or any('text_sha256' not in line for line in lines):
        return None
    # Date and title fragments on the same physical row consume one line.
    tops = []
    for line in sorted(lines, key=lambda r: r['top_pt']):
        if not tops or line['top_pt'] - tops[-1] > 3:
            tops.append(line['top_pt'])
    gaps = [gap['gap_pt'] for gap in (page.get('observed_internal_gaps') or {}).get('within_sections', [])
            if gap.get('section') in {'PROJECTS', 'TECHNICAL PROJECTS'}]
    observed = {'project_fragment_count': len(lines), 'project_row_count': len(tops),
                'observed_project_gaps_pt': round(sum(gaps), 2),
                'headers': [], 'estimated_inline_recovered_rows': None}
    if (header_audit or {}).get('status') != 'passed':
        return observed
    headers = {h['title']: h for h in header_audit.get('headers', []) if h.get('layout') == 'stacked'}
    def matches(text):
        return [line for line in lines if line['text_sha256'] == _line_identity(text)]

    for row in projects.get('recommended_projects', []):
        title = build_project_title(row)
        metadata = format_project_metadata(row, style=metadata_style)
        if not metadata:
            continue
        record = {'title': title, 'estimated_recovered_rows': None}
        observed['headers'].append(record)
        header = headers.get(title)
        title_lines = matches(title)
        if header is None or len(title_lines) != 1:
            continue
        title_line = title_lines[0]
        dates = [line for line in matches(header['period'])
                 if abs(line['top_pt'] - title_line['top_pt']) <= 5]
        metadata_lines = [line for line in matches(metadata)
                          if title_line['top_pt'] + 5 <= line['top_pt'] <= title_line['bottom_pt'] + 18]
        if len(dates) != 1 or len(metadata_lines) != 1:
            continue
        date, meta = dates[0], metadata_lines[0]
        gap = date['left_pt'] - title_line['right_pt']
        # Leave room for the inline separator and typography variation.
        record.update(available_header_gap_pt=round(gap, 2), metadata_width_pt=meta['width_pt'],
                      estimated_recovered_rows=int(gap >= meta['width_pt'] + 12))
    estimates = [row['estimated_recovered_rows'] for row in observed['headers']]
    if estimates and None not in estimates:
        observed['estimated_inline_recovered_rows'] = sum(estimates) if all(estimates) else 0
    return observed


def _line_identity(text):
    return sha256(" ".join(text.split()).casefold().encode("utf-8")).hexdigest()


def single_line_skill_categories(layout, skill_lines):
    observed = {identity for page in (layout or {}).get("pages", [])
                for identity in page.get("complete_skill_line_ids", [])}
    return {row["category"] for row in skill_lines
            if _line_identity(f"{row['category']}: " + ", ".join(row["items"])) in observed}


def estimate_skill_line_cost(layout, category, label):
    """Use measured tail width for ordering. Actual renders decide feasibility."""
    pages = (layout or {}).get("pages") or []
    if not pages:
        return None
    line = ((pages[0].get("skill_categories") or {}).get(category) or {}).get("last_line")
    if not line:
        return 1
    width = estimate_skill_addition_width(line, label)
    return int(width is None or width > max(0.0, float(line["right_slack_pt"]) - 2.0))


def estimate_skill_addition_width(line, label):
    """Estimate the actual appended text, including its comma and space."""
    try:
        mean_width = float(line["width_pt"]) / int(line["characters"])
        slack = float(line["right_slack_pt"])
        if not isfinite(mean_width) or not isfinite(slack) or mean_width <= 0:
            return None
    except (KeyError, ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None
    glyphs = line.get("glyph_advances_pt") or {}
    if not isinstance(glyphs, dict):
        glyphs = {}
    widths = []
    for char in ", " + label:
        advance = glyphs.get(char, mean_width)
        if not isinstance(advance, (int, float)) or not isfinite(advance) or advance <= 0:
            advance = mean_width
        widths.append(float(advance))
    return sum(widths)
