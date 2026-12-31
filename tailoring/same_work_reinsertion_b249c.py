"""Reject newly introduced exact or reviewed same-work pairs; never mutate evidence."""
from collections import Counter
from itertools import combinations
from tailoring.phase9f_bullet_redundancy import VERSION, same_achievement
from tailoring.project_title_resolution_v1 import full_title

def conflicts(projects):
    result = Counter()
    for row in (projects or {}).get("recommended_projects", []):
        title = full_title(row)
        texts = row.get("draft_bullets", [])
        for x, y in combinations(texts, 2):
            if not isinstance(x, str) or not isinstance(y, str) or not x.strip() or not y.strip():
                continue
            if same_achievement(x, y):
                result[(title, *sorted((x,y)))] += 1
    return result

def introduced(before, after):
    return conflicts(after) - conflicts(before)
