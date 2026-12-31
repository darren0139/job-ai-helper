"""Streamlit controls for local Evidence Intelligence maintenance."""
from datetime import datetime, timezone
import json
from hashlib import sha256
import os
import sqlite3

from streamlit import fragment

from tailoring.phase9f_navigation_state import application_view, navigation_selectbox, view_expander, workspace_identity
from tailoring import evidence_cache_lifecycle as lifecycle
from tailoring.evidence_cache_management import CacheManagement, JD_LAYERS, LAYERS, NATIVE, Selection
from tailoring.ui_timing import timed_ui_call
from tailoring.b35_optimization_health import optimization_health


PAGE = "Cache & Evidence Intelligence"
SECTIONS = ("Overview", "Cache Entries", "Settings", "Activity")
VISIBLE = 20
UNAVAILABLE = (OSError, ValueError, sqlite3.Error)
RECEIPT_KEYS = {
    "relationships": "Achievement relationships",
    "requirement_screening": "Requirement screening",
    "candidate_keyword": "Candidate keyword evaluation",
}


def _bytes(value):
    return f"{value / lifecycle.MIB:.2f} MiB" if value >= 1024**2 else f"{value:,} B"


def _effective_configuration(settings, layer):
    flag = lifecycle.OPT_IN_FLAGS.get(layer)
    if not lifecycle.workspace_enabled():
        source = ("JOB_AI_HELPER_OFFLINE_REPLAY" if os.getenv("JOB_AI_HELPER_OFFLINE_REPLAY") == "1"
                  else "JOB_AI_HELPER_EVIDENCE_CACHE")
        return "Disabled", f"Workspace override · {source}"
    if not settings["persistent_enabled"]:
        return "Disabled", "Global local preference"
    enabled = lifecycle.enabled(settings, layer)
    if flag and flag in os.environ:
        return ("Enabled" if enabled else "Disabled"), f"Environment · {flag}"
    if layer in settings["enabled"]:
        return ("Enabled" if enabled else "Disabled"), "Local settings"
    return ("Enabled" if enabled else "Opt-in"), "Default"


def _status(settings, layer):
    return _effective_configuration(settings, layer)[0]


def _native_configuration(settings, layer):
    if os.getenv("JOB_AI_HELPER_NATIVE_RENDER_CACHE", "").strip().lower() in {"0", "off", "false", "no"}:
        return "Disabled", "Environment · JOB_AI_HELPER_NATIVE_RENDER_CACHE"
    if not settings["persistent_enabled"]:
        return "Disabled", "Global local preference"
    if layer in settings["enabled"]:
        return ("Available when eligible" if lifecycle.native_enabled(settings, layer) else "Disabled"), "Local settings"
    return "Available when eligible", "Default"


def _time(value):
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (OSError, OverflowError, TypeError, ValueError):
        return "Unavailable"


def _overview(st, manager):
    data = manager.overview()
    if data["status"] == "unavailable":
        st.warning("Cache storage is unavailable.")
        return
    settings = lifecycle.load_settings(manager.path)
    used, capacity = data["total_payload_bytes"], settings["total_payload_bytes"]
    storage, retention = st.columns(2)
    storage.metric("Evidence cache payload", f"{_bytes(used)} / {_bytes(capacity)}")
    storage.progress(min(used / capacity, 1.0))
    retention.metric("Evidence retention", "No fixed expiry")
    retention.caption("Exact dependencies determine reuse. Capacity eviction and manual deletion are separate.")
    files = data["file_bytes"]
    st.caption(f"Physical SQLite database {_bytes(files['database'])}. Sidecars {_bytes(sum(files.values()) - files['database'])}. "
               "The file is shared with native rendering, layout and optimizer checkpoints.")
    rows = []
    for layer, name in LAYERS.items():
        counts = data["layers"].get(layer, {})
        status, source = _effective_configuration(settings, layer)
        rows.append({"Cache layer": name, "Status": status, "Configuration source": source,
                     "Entries": counts.get("entries", 0), "Current profile": counts.get("profile_entries", 0),
                     "Obsolete policy in profile": data["policy_rows"].get(layer, {}).get("obsolete", 0),
                     "Payload": _bytes(counts.get("payload_bytes", 0)),
                     "Capacity": _bytes(settings["layers"][layer]["payload_bytes"])})
    from resume_builder import native_render_cache_b230 as native
    from tailoring.optimizer_search_checkpoint import MAX_CONTEXTS

    for table, (name, _) in NATIVE.items():
        counts = data["native"].get(table, {})
        status, source = _native_configuration(settings, table)
        cap = {"pdf_cache": f"{_bytes(native.MAX_BYTES)} / {native.MAX_ROWS:,} entries",
               "optimizer_search_checkpoints": f"{MAX_CONTEXTS} contexts"}.get(table, "Independent layout policy")
        rows.append({"Cache layer": name, "Status": status, "Configuration source": source,
                     "Entries": counts.get("entries", 0), "Payload": _bytes(counts.get("payload_bytes", 0)), "Capacity": cap})
    st.dataframe(rows, hide_index=True)
    st.caption("Execution-local memoization is held in memory. Checkpoints store bounded search state. "
               "Historical hit rates are unavailable. See Activity for recorded execution counters.")
    st.button("Inspect cached entries", on_click=lambda: st.session_state.update(cache_management_section="Cache Entries"))


def _confirm(st, manager, *, key, selection=None, label="", database_path=None, refresh_ids=(),
             application_id=None):
    pending_key = f"{key}_pending"
    if selection is not None and st.button(label, key=f"{key}_preview"):
        preview = manager.preview(selection)
        if not sum(preview[1].values()):
            st.info("No matching entries.")
        else:
            jd = selection.jd_sha256 or (selection.value if selection.operation == "jd" else None)
            sharing = (manager.shared_jd_applications(database_path, application_id, jd)
                       if jd and application_id is not None else None)
            st.session_state[pending_key] = (selection, preview, label, refresh_ids, sharing)
    pending = st.session_state.get(pending_key)
    if pending is None:
        return
    chosen, preview, action, ids, sharing = pending
    if chosen != selection or ids != refresh_ids:
        st.session_state.pop(pending_key, None)
        return
    st.warning(f"{action} affects {sum(preview[1].values()):,} entries.")
    st.write({LAYERS[layer]: count for layer, count in preview[1].items() if count})
    st.caption(f"Profile {chosen.profile or 'all profiles'}. Scope {chosen.operation}.")
    if chosen.operation == "jd" or chosen.jd_sha256:
        jd = chosen.jd_sha256 or chosen.value
        st.caption(f"Exact saved JD {jd}. Applications sharing this JD in the selected profile may reuse these entries.")
        if sharing:
            labels, more = sharing
            if labels:
                st.caption("Other applications with this exact saved JD · " + " · ".join(labels)
                           + (" · More matches" if more else ""))
    elif chosen.operation in {"source", "record"}:
        st.caption(f"Exact source identity {chosen.value}. Shared results may be recomputed on another application.")
    confirm, cancel = st.columns(2)
    if confirm.button("Confirm maintenance", key=f"{key}_apply"):
        try:
            if ids:
                receipt = manager.refresh_recognition(database_path, ids, chosen, preview)
                message = f"Rebuilt {receipt.get('stores', 0)} recognition entries."
            else:
                counts = manager.delete(chosen, preview)
                message = f"Deleted {sum(counts.values()):,} cache entries."
        except UNAVAILABLE:
            st.session_state[f"{key}_notice"] = "Maintenance could not be confirmed. Preview the current scope and retry."
        else:
            st.session_state[f"{key}_notice"] = message
        st.session_state.pop(pending_key, None)
        st.rerun()
    if cancel.button("Cancel", key=f"{key}_cancel"):
        st.session_state.pop(pending_key, None)
        st.rerun()


def _empty_inventory_diagnostics(st, manager, database_path, jd, inventory, prefix):
    layers = inventory["layers"]
    if inventory["storage"] == "available":
        total = sum(row["total"] for row in layers.values())
        profile_total = sum(row["profile"] for row in layers.values())
        historical = sum(row["unassociated"] for row in layers.values())
        if not layers:
            st.caption("Evidence Intelligence tables have not been created in this cache.")
        elif not total:
            st.caption("Evidence Intelligence storage exists and contains no entries.")
        elif not profile_total:
            st.caption(f"Other evidence profiles hold {total:,} entries. This profile contains none.")
        if historical:
            st.caption(f"{historical:,} JD-dependent entries lack an authenticated saved JD and are outside this scope.")
    if not lifecycle.workspace_enabled():
        st.caption("Evidence Intelligence is disabled by the workspace override.")
    st.caption("Future eligible executions can populate enabled layers.")
    show = st.toggle("Show read-only availability diagnostics", key=f"{prefix}_availability_details")
    if show:
        details = timed_ui_call("cache_availability_diagnostics", manager.availability, jd, diagnostic=True)
        settings = lifecycle.load_settings(manager.path)
        st.dataframe([{
            "Cache layer": label, "Configuration": _status(settings, layer),
            "Schema present": layer in details["layers"],
            "All profiles": row.get("total", 0), "This profile": row.get("profile", 0),
            "Exact JD": row.get("jd", 0) if layer in JD_LAYERS and jd else None,
            "Without saved JD": row.get("unassociated", 0),
            "Current policy match": row.get("policy_match", 0),
        } for layer, label in LAYERS.items() for row in (details["layers"].get(layer, {}),)], hide_index=True)
        with st.expander("Storage paths and configuration"):
            st.write("Workspace database", str(database_path))
            st.write("Cache database", str(manager.path))
            st.write("Stored local settings", settings)
            overrides = ("JOB_AI_HELPER_EVIDENCE_CACHE", "JOB_AI_HELPER_OFFLINE_REPLAY", *lifecycle.OPT_IN_FLAGS.values())
            st.write("Environment overrides", {flag: os.getenv(flag) for flag in overrides})
            st.caption("Policy match does not verify source eligibility. Schema presence is based on existing tables.")


def _source_label(kind):
    return {"base": "Base résumé", "library": "Evidence Library", "candidate_keyword": "Candidate document",
            "requirement_screening": "Requirement evidence",
            "achievement_relationship": "Achievement pair"}.get(kind, kind.replace("_", " ").capitalize() if kind else "Unspecified")


def _entry_browser(st, manager, rows, profile, prefix, fields):
    by_id = {(row["layer"], row["key"]): row for row in rows}
    identities = list(by_id)
    selector = f"{prefix}_entry"
    page_id = sha256(repr((profile, identities)).encode()).hexdigest()[:20]
    table_key = f"{prefix}_table_{page_id}"
    selected = fields.get("entry")
    if selected not in by_id:
        fields.pop("entry", None)
        selected = None

    def choose_from_table():
        positions = st.session_state[table_key]["selection"]["rows"]
        fields["entry"] = identities[positions[0]] if positions and 0 <= positions[0] < len(identities) else None

    def choose_from_selector():
        fields["entry"] = st.session_state[selector]

    selected_rows = [identities.index(selected)] if selected is not None else []
    current = st.session_state.get(table_key, {}).get("selection", {}).get("rows", [])
    if list(current) != selected_rows:
        st.session_state[table_key] = {"selection": {"rows": selected_rows}}
    st.dataframe([{"Entry": row["label"] or LAYERS[row["layer"]], "Layer": LAYERS[row["layer"]],
                   "Scope": "JD-dependent" if row.get("jd_sha256") else ("Shared evidence" if row["layer"] not in JD_LAYERS else "No saved JD association"),
                   "Policy": row["policy_status"], "Source": _source_label(row["source_kind"]),
                   "Last used": _time(row["used"]), "Payload": _bytes(row["size"])}
                  for row in rows], hide_index=True, key=table_key,
                 selection_mode="single-row", on_select=choose_from_table)
    if st.session_state.get(selector) != selected:
        st.session_state[selector] = selected

    def label(identity):
        if identity is None:
            return "Choose an entry"
        row = by_id[identity]
        record = f" #{row['record_id']}" if row.get("record_id") else ""
        return f"{row['label'] or LAYERS[row['layer']]} · {_source_label(row['source_kind'])}{record} · {row['key'][:8]}"

    selected = st.selectbox("Find an entry on this page", [None, *identities], key=selector,
                            format_func=label, on_change=choose_from_selector)
    fields["entry"] = selected
    if selected is not None:
        row = by_id[selected]
        with st.expander("Entry metadata and local result", expanded=True):
            st.json({**row, "written": _time(row["written"]), "used": _time(row["used"])})
            if st.checkbox("Show cached evidence locally", key=f"{prefix}_payload_{row['layer']}_{row['key']}"):
                st.json(manager.result(profile, row["layer"], row["key"]))


def _entry_controls(st, manager, database_path, *, application=None, prefix="cache_entries", preferences=None):
    if application is None and prefix == "cache_entries":
        catalog = manager.applications(database_path)
        selected = navigation_selectbox(st, "Saved application", [None, *catalog],
                                        format_func=lambda app: catalog.get(app, "All applications"),
                                        key="cache_management_application", scope=repr(workspace_identity(database_path)))
        if st.session_state.get("_cache_management_selected_application") != selected:
            for key in list(st.session_state):
                if key.startswith("cache_entries_"):
                    del st.session_state[key]
            st.session_state["_cache_management_selected_application"] = selected
        if selected is not None:
            application = (selected, catalog[selected])
    exact = {}
    app_id = None
    if application:
        app_id, label = application
        jd = timed_ui_call("cache_exact_jd_lookup", manager.application_jd, database_path, app_id)
        st.markdown(f"**{label}**")
        with st.expander("Technical scope details"):
            st.caption(f"Evidence profile {manager.profile}")
            if jd:
                st.caption(f"Exact saved JD {jd}")
        if jd:
            exact["jd_sha256"] = jd
            st.caption("JD-dependent entries can be shared by applications with this same exact saved JD.")
        else:
            st.info("No authenticated saved JD is available for this application. Showing shared profile evidence.")
    prefs = (preferences if preferences is not None else
             application_view(st.session_state, ("cache_management", app_id), workspace=workspace_identity(database_path)))
    if application and exact:
        scope_key = f"{prefix}_scope"
        scopes = ("Exact saved JD", "Shared profile evidence")
        st.session_state.setdefault(scope_key, prefs.get("scope", scopes[0]))
        scope = st.segmented_control("Cache scope", scopes, key=scope_key) or scopes[0]
        prefs["scope"] = scope
        shared = scope == scopes[1]
    else:
        shared = bool(application)
    mode_key = f"{prefix}_scope_mode"
    scope_changed = mode_key in st.session_state and st.session_state[mode_key] != shared
    st.session_state[mode_key] = shared
    if scope_changed:
        st.session_state.pop(f"{prefix}_layer", None)
        st.session_state[f"{prefix}_page"] = 0
    if shared:
        exact.clear()
        st.caption("These entries are shared profile evidence. Their presence does not establish use by this application.")
    if application:
        inventory = timed_ui_call("cache_availability_counts", manager.availability, jd)
        sizes = inventory["layers"]
        jd_total = sum(row["jd"] for row in sizes.values())
        shared_total = sum(row["profile"] for key, row in sizes.items() if key not in JD_LAYERS)
        exact_column, shared_column = st.columns(2)
        exact_column.metric("Exact saved JD entries", jd_total if jd else "Unavailable")
        shared_column.metric("Shared profile entries", shared_total)
        scoped = {key: sizes.get(key, {}).get("profile" if shared else "jd", 0)
                  for key in LAYERS if (key not in JD_LAYERS) == shared}
        st.caption(" · ".join(f"{LAYERS[key]}: {count:,}" for key, count in scoped.items()))
        if not sum(scoped.values()):
            for operation in ("delete", "refresh", "jd", "source", "record"):
                st.session_state.pop(f"{prefix}_{operation}_pending", None)
            if inventory["storage"] == "missing":
                st.info("Cache storage has not been created yet.")
            elif shared:
                st.info("No shared recognition or relationship entries are recorded for this evidence profile.")
            else:
                st.info("No entries recorded for this exact saved JD. Shared evidence may still be reusable.")
            if not shared and shared_total:
                st.button("Browse shared evidence", key=f"{prefix}_browse_shared",
                          on_click=st.session_state.__setitem__, args=(scope_key, scopes[1]))
            if not jd_total and not shared_total:
                _empty_inventory_diagnostics(st, manager, database_path, jd, inventory, prefix)
            return
    fields = prefs.setdefault("shared_filters" if shared else "jd_filters", {})
    suffix = "shared" if shared else "jd"
    search_key = f"{prefix}_{suffix}_search"
    st.session_state.setdefault(search_key, fields.get("search", ""))
    a, b = st.columns(2)
    layers = tuple(key for key in LAYERS if key not in JD_LAYERS) if shared else tuple(JD_LAYERS if application else LAYERS)
    previous = st.session_state.get(f"{prefix}_filters")
    layer_key = f"{prefix}_layer"
    if scope_changed or st.session_state.get(layer_key) not in (None, *layers):
        st.session_state.pop(layer_key, None)
    profile = manager.profile if application else b.selectbox(
        "Evidence profile", manager.profiles(), key=f"{prefix}_profile",
        format_func=lambda x: "Current profile" if x == manager.profile else x)
    totals, sources = {}, {}
    timed_ui_call("cache_view_facets", manager.entries, profile, layers=layers, exact=exact,
                  counts=totals, source_counts=sources, facets_only=True)
    layer = a.selectbox("Cache layer", [None, *layers],
                        format_func=lambda x: f"{LAYERS.get(x, 'All scoped layers')} ({totals.get(x, 0) if x else sum(totals.values()):,})",
                        index=([None, *layers].index(fields["layer"])
                               if not scope_changed and fields.get("layer") in layers else 0), key=layer_key)
    source_options = [None, *sources]
    source_key = f"{prefix}_{suffix}_source_kind"
    if st.session_state.get(source_key) not in source_options:
        st.session_state.pop(source_key, None)
    source_kind = b.selectbox("Evidence source", source_options, key=source_key,
                              format_func=lambda x: _source_label(x) if x else "All evidence sources",
                              index=source_options.index(fields["source_kind"]) if fields.get("source_kind") in sources else 0)
    statuses = [None, "current", "obsolete"]
    status_key = f"{prefix}_{suffix}_status"
    with st.expander("Advanced filters"):
        search = st.text_input("Filter entries across all pages", key=search_key)
        status = st.selectbox("Policy compatibility", statuses, key=status_key,
                              index=statuses.index(fields.get("status")), format_func=lambda x: x or "All statuses")
    with st.expander("Technical diagnostics"):
        labels = {"source": "Exact source fingerprint", "policy": "Exact policy fingerprint", "key": "Exact entry fingerprint"}
        if not application:
            labels.update(jd_sha256="Exact JD hash", record_id="Library record ID", base_sha256="Exact Base hash")
        options = [None, *labels]
        field = st.selectbox("Exact filter", options, format_func=lambda x: labels.get(x, "None"),
                             index=options.index(fields.get("field")), key=f"{prefix}_{suffix}_advanced")
        value = (st.text_input(labels[field], value=fields.get("value", "") if fields.get("field") == field else "",
                               key=f"{prefix}_{suffix}_{field}_value").strip() if field else "")
        if value:
            exact[field] = value
    criteria = (application, shared, search, layer, profile, status, tuple(exact.items()), source_kind)
    if st.session_state.get(f"{prefix}_filters") != criteria:
        for operation in ("delete", "refresh", "jd", "source", "record"):
            st.session_state.pop(f"{prefix}_{operation}_pending", None)
        st.session_state[f"{prefix}_filters"] = criteria
        st.session_state[f"{prefix}_page"] = (fields.get("page", 0)
                                              if previous is None and not scope_changed and fields.get("criteria") == criteria
                                              else 0)
    page = st.session_state.get(f"{prefix}_page", 0)
    counts = {}
    query_stage = "cache_shared_page" if shared else "cache_exact_jd_page" if application else "cache_global_page"
    rows, more = timed_ui_call(query_stage, manager.entries, profile, layer=layer, layers=layers, status=status,
                               search=search, exact=exact, offset=page * VISIBLE, limit=VISIBLE, counts=counts,
                               source_kind=source_kind)
    if page and not rows:
        page = st.session_state[f"{prefix}_page"] = 0
        rows, more = manager.entries(profile, layer=layer, layers=layers, status=status, search=search,
                                     exact=exact, limit=VISIBLE, source_kind=source_kind)
    fields.update(search=search, layer=layer, status=status, field=field, value=value, criteria=criteria, page=page,
                  source_kind=source_kind)
    def reset_filters():
        for key in (layer_key, source_key, status_key, f"{prefix}_{suffix}_advanced", f"{prefix}_entry"):
            st.session_state[key] = None
        st.session_state[search_key] = ""
        if field:
            st.session_state[f"{prefix}_{suffix}_{field}_value"] = ""
        fields.clear()

    if search or layer or status or value or source_kind:
        st.button("Reset filters", key=f"{prefix}_clear_filters", on_click=reset_filters)
    st.caption(f"{sum(counts.values()):,} matching entries" +
               (" · " + " · ".join(f"{LAYERS[key]}: {count:,}" for key, count in counts.items()) if counts else ""))
    st.caption("Policy match does not establish current source eligibility. Older entries may lack exact JD, Base, or record links.")
    if rows:
        _entry_browser(st, manager, rows, profile, prefix, fields)
        # Bulk controls are restricted to one layer so the confirmation has an exact scope.
        if layer and not shared:
            all_visible = st.checkbox("Select all visible entries", key=f"{prefix}_all_{rows[0]['key']}")
            by_key = {row["key"]: row for row in rows}
            keys = tuple(by_key) if all_visible else tuple(st.multiselect(
                "Select entries", list(by_key),
                format_func=lambda key: f"{by_key[key]['label'] or by_key[key]['source_kind']} · {key[:12]}",
                key=f"{prefix}_selected_{rows[0]['key']}"))
            selected = [i for i, row in enumerate(rows) if row["key"] in keys]
            selection = Selection(profile, "keys", keys, layer,
                                  jd_sha256=exact.get("jd_sha256")) if keys else None
            _confirm(st, manager, key=f"{prefix}_delete", selection=selection,
                     label=f"Delete selected ({len(keys)})", database_path=database_path, application_id=app_id)
            ids = tuple(sorted({rows[i]["record_id"] for i in selected if rows[i]["record_id"]}))
            if (selection and layer == next(iter(LAYERS)) and profile == manager.profile
                    and ids and all((rows[i]["record_id"] or "").isdecimal()
                                    and rows[i]["source_kind"] == "library" for i in selected)):
                _confirm(st, manager, key=f"{prefix}_refresh", selection=selection, label="Refresh selected Library records",
                         database_path=database_path, refresh_ids=tuple(map(int, ids)))
        elif not shared:
            st.caption("Select a layer to manage entries in bulk.")
    else:
        fields.pop("entry", None)
        if not manager.path.exists():
            st.info("Cache storage has not been created yet.")
        elif application and shared and not sum(totals.values()):
            st.info("No shared recognition or relationship entries are recorded for this evidence profile.")
        elif application and not sum(totals.values()):
            st.info("No entries recorded for this exact saved JD. Shared evidence may still be reusable.")
            if manager.entries(profile, layers=JD_LAYERS, unassociated_jd=True, limit=1)[0]:
                st.caption("This profile has older JD-dependent entries without an authenticated saved JD. "
                           "They are excluded from this view and its maintenance actions.")
        elif sum(totals.values()):
            st.info("No cached entries match these filters.")
        else:
            st.info("No cache entries are available in this profile.")
    if page or more:
        prev, position, following = st.columns(3)
        prev.button("Previous", disabled=page == 0, on_click=lambda: st.session_state.__setitem__(f"{prefix}_page", page - 1))
        position.caption(f"Page {page + 1}")
        following.button("Next", disabled=not more, on_click=lambda: st.session_state.__setitem__(f"{prefix}_page", page + 1))
    if not shared:
        st.markdown("**Cache maintenance**")
    if exact.get("jd_sha256"):
        _confirm(st, manager, key=f"{prefix}_jd", selection=Selection(profile, "jd", exact["jd_sha256"]),
                 label="Clear this exact JD’s dependent entries", database_path=database_path, application_id=app_id)
    if not application and exact.get("source") and layer:
        _confirm(st, manager, key=f"{prefix}_source", selection=Selection(profile, "source", exact["source"], layer),
                 label="Clear this exact source fingerprint")
    if exact.get("record_id"):
        _confirm(st, manager, key=f"{prefix}_record", selection=Selection(profile, "record", exact["record_id"]),
                 label="Clear entries with this exact Library record ID")
    for operation in ("delete", "refresh", "jd", "source", "record"):
        message = st.session_state.pop(f"{prefix}_{operation}_notice", None)
        if message:
            st.info(message)


def _optimization_capacity_inputs(st, settings, prefix, version):
    values = {}
    for name, label in (("entries", "Evidence relevance entries"),
                        ("payload_bytes", "Maximum individual evidence input (bytes)"),
                        ("registry_labels", "Technology registry labels")):
        _, low, high = lifecycle.OPTIMIZATION_CAPACITY[name]
        values[name] = st.number_input(label, min_value=low, max_value=high,
                                       value=settings["optimization_capacity"][name],
                                       key=f"{prefix}_{name}_{version}")
    return values


def _application_capacity_settings(st, database_path, prefix):
    st.subheader("Cache Capacity Settings")
    st.caption("Configured limits apply to the next campaign. Active campaigns retain their original snapshot. The individual input limit is not total cache memory.")
    if message := st.session_state.pop(f"{prefix}_capacity_notice", None):
        st.success(message)
    if error := st.session_state.pop(f"{prefix}_capacity_error", None):
        st.error(error)
    try:
        path = CacheManagement.cache_path_for_workspace(database_path)
        settings = lifecycle.load_settings(path)
    except UNAVAILABLE:
        st.warning("Cache settings are unavailable. Use the global Cache Settings page to repair them.")
        return
    source = "Workspace settings" if lifecycle.settings_path(path).exists() else "Built-in defaults"
    st.caption("Effective capacity for the next campaign · " + source)
    capacity = settings["optimization_capacity"]
    st.caption(f"{capacity['entries']:,} relevance entries · {capacity['payload_bytes']:,} bytes per input · {capacity['registry_labels']:,} registry labels")
    version_key = f"{prefix}_capacity_version"
    version = st.session_state.get(version_key, 0)
    def save_capacity(restore=False):
        try:
            # The form callback receives the submitted widget values before the
            # fragment redraws. Preserve unrelated persistent cache settings.
            values = {} if restore else {
                name: st.session_state[f"{prefix}_capacity_{name}_{version}"]
                for name in lifecycle.OPTIMIZATION_CAPACITY
            }
            current = lifecycle.load_settings(path)
            current["optimization_capacity"] = lifecycle.validate_optimization_capacity(values)
            lifecycle.save_settings(path, current)
        except UNAVAILABLE:
            st.session_state[f"{prefix}_capacity_error"] = "Cache capacity settings could not be saved."
            return
        st.session_state[version_key] = version + 1
        st.session_state[f"{prefix}_capacity_notice"] = ("Cache capacity defaults restored." if restore else "Cache capacity settings saved.") + " Applies to the next campaign."

    with st.form(f"{prefix}_capacity_form_{version}"):
        _optimization_capacity_inputs(st, settings, f"{prefix}_capacity", version)
        st.form_submit_button("Save capacity settings", on_click=save_capacity)
        st.form_submit_button("Restore capacity defaults", on_click=save_capacity, args=(True,))


def _settings(st, manager):
    if message := st.session_state.pop("cache_settings_save_notice", None):
        st.success(message)
    try:
        settings = lifecycle.load_settings(manager.path)
    except UNAVAILABLE:
        st.warning("The local cache settings could not be read. Restore defaults to replace them.")
        settings = lifecycle.default_settings()
    version = st.session_state.get("cache_budget_widget_version", 0)
    with st.form(f"cache_budget_form_{version}"):
        st.subheader("Capacity and enable settings")
        persistent = st.toggle("Enable persistent caching", value=settings["persistent_enabled"],
                               key=f"persistent_cache_enabled_{version}")
        combined = st.number_input("Combined payload limit in bytes", min_value=1, value=settings["total_payload_bytes"],
                                   key=f"cache_total_{version}")
        st.caption("The combined limit can be lower than the sum of layer limits.")
        st.markdown("**Execution-local optimization capacity**")
        st.caption("Applies to the next joint search. These limits are independent of persistent SQLite storage and are not a total RAM budget.")
        local = _optimization_capacity_inputs(st, settings, "optimization_capacity", version)
        limits, switches = {}, {}
        with st.expander("Advanced cache settings"):
            for layer, label in LAYERS.items():
                st.markdown(f"**{label}**")
                status, source = _effective_configuration(settings, layer)
                st.caption(f"Effective status · {status} · {source}")
                switches[layer] = st.checkbox(f"Enable {label.lower()} (local setting)",
                                              value=settings["enabled"].get(layer, layer != "requirement_screening_v1"),
                                              key=f"cache_enable_{layer}_{version}")
                cols = st.columns(4)
                limits[layer] = {
                    field: col.number_input(caption, min_value=1, value=settings["layers"][layer][field],
                                            key=f"{layer}_{field}_{version}")
                    for col, (field, caption) in zip(cols, (("payload_bytes", "Payload bytes"), ("entries", "Entry limit"),
                                                           ("item_bytes", "Bytes per result"), ("input_bytes", "Bytes per input")))
                }
            for layer in lifecycle.NATIVE_LAYER_DEFAULTS:
                label = NATIVE[layer][0]
                status, source = _native_configuration(settings, layer)
                st.caption(f"{label} · {status} · {source}")
                switches[layer] = st.checkbox(f"Enable {label.lower()} (local setting)",
                                              value=settings["enabled"].get(layer, True),
                                              key=f"cache_enable_{layer}_{version}")
        if st.form_submit_button("Save settings"):
            lifecycle.save_settings(manager.path, {"layers": limits, "enabled": switches, "total_payload_bytes": combined,
                                                  "persistent_enabled": persistent, "optimization_capacity": local})
            st.session_state["cache_settings_save_notice"] = "Saved. New executions read these settings."
            st.rerun()
        if st.form_submit_button("Restore recommended defaults"):
            lifecycle.save_settings(manager.path, lifecycle.default_settings())
            st.session_state["cache_budget_widget_version"] = version + 1
            st.rerun()
    st.caption("Compatible evidence entries have no fixed expiry. Exact dependencies control reuse and budgets control eviction. "
               "Deleting rows can free reusable pages while leaving the physical SQLite file size unchanged.")
    st.subheader("Maintenance")
    profile = st.selectbox("Maintenance profile", manager.profiles(),
                           format_func=lambda x: "Current profile" if x == manager.profile else x)
    layer = st.selectbox("Maintenance layer", list(LAYERS), format_func=LAYERS.get)
    all_profiles = st.checkbox("Apply selected layer clear to all profiles")
    _confirm(st, manager, key="cache_settings_layer", selection=Selection(None if all_profiles else profile, "layer", layer=layer),
             label=f"Clear {LAYERS[layer].lower()} for {'all profiles' if all_profiles else 'this profile'}")
    _confirm(st, manager, key="cache_settings_profile", selection=Selection(profile, "profile"), label="Clear this profile")
    _confirm(st, manager, key="cache_settings_obsolete", selection=Selection(profile, "obsolete", layer=layer),
             label="Prune obsolete policies in the selected layer and profile")
    if st.button("Preview capacity enforcement"):
        st.session_state["cache_capacity_preview"] = manager.capacity()
    preview = st.session_state.get("cache_capacity_preview")
    if preview is not None:
        count = sum(preview[1].values()) + preview[2]
        st.warning(f"Capacity enforcement affects all Evidence Intelligence profiles and would delete {count:,} entries.")
        st.write({LAYERS[layer]: amount for layer, amount in preview[3].items() if amount})
        confirm, cancel = st.columns(2)
        if confirm.button("Enforce capacity limits", disabled=count == 0):
            manager.capacity(preview=preview)
            st.session_state.pop("cache_capacity_preview", None)
            st.session_state["cache_capacity_notice"] = f"Deleted {count:,} entries."
            st.rerun()
        if cancel.button("Cancel capacity preview"):
            st.session_state.pop("cache_capacity_preview", None)
            st.rerun()
    for suffix in ("settings_layer_notice", "settings_profile_notice", "settings_obsolete_notice", "capacity_notice"):
        if message := st.session_state.pop(f"cache_{suffix}", None):
            st.info(message)
    st.caption("Refresh selected Library records from Cache Entries. Base evidence, JD screening and candidate results "
               "are recomputed during the next applicable run after deletion. Native cache and checkpoint settings are independent.")


def diagnostics(fit):
    if not isinstance(fit, dict):
        return {}
    joint = fit.get("b228_live_joint") or {}
    evidence = joint.get("evidence_intelligence_cache") or {}
    layers = {label: evidence[key] for key, label in RECEIPT_KEYS.items() if isinstance(evidence.get(key), dict)}
    if "schema_version" in evidence:
        layers["Project evidence recognition"] = {k: v for k, v in evidence.items() if k not in RECEIPT_KEYS}
    native = fit.get("b230_native_render_cache") or {}
    checkpoint = (joint.get("campaign") or {}).get("checkpoint_storage") or {}
    mode = joint.get("evidence_cache_mode") or fit.get("evidence_cache_mode")
    return {"layers": layers, "native": native, "checkpoint": checkpoint,
            "mode": mode, "optimization_health": optimization_health(fit)} if fit else {}


PRIMARY_COUNTERS = {"hits": "Persistent hits", "local_hits": "Local hits", "misses": "Misses",
                    "computations": "Computations", "stores": "Successful stores"}


def _counter(stats, key):
    value = stats.get(key)
    if type(value) is int:
        return str(value)
    status = stats.get("status")
    return {"disabled": "Disabled", "no_eligible_lookups": "No eligible lookups"}.get(status, "Unavailable")


def _recorded_layer_status(stats):
    status = stats.get("status")
    if status in ("disabled", "no_eligible_lookups", "bypassed"):
        return status.replace("_", " ").capitalize()
    counts = [stats[key] for key in (*PRIMARY_COUNTERS, "persistent_lookups")
              if type(stats.get(key)) is int]
    if type(stats.get("bypassed")) is int and stats["bypassed"]:
        return ("Used · bypasses recorded" if any(stats.get(key, 0) for key in ("hits", "misses", "stores"))
                else "Bypassed")
    if any(counts):
        return "Used"
    if all(type(stats.get(key)) is int for key in ("hits", "misses", "computations")):
        return "Not invoked"
    return "Unavailable"


def _health(st, health):
    from tailoring.b35_health_dashboard import render_health
    render_health(st, health)


def _activity(st, receipt):
    receipt = receipt or {}
    if mode := receipt.get("mode"):
        st.caption("Recorded evidence cache status · " + str(mode).replace("_", " "))
    layers = receipt.get("layers", {})
    if not layers:
        st.info("No recorded Evidence Intelligence statistics for this execution.")
        st.caption("Future eligible executions will record cache statistics.")
    elif not any(any(type(stats.get(k)) is int for k in PRIMARY_COUNTERS) for stats in layers.values()):
        statuses = [f"{name}: {status.replace('_', ' ')}" for name, stats in layers.items()
                    if isinstance(status := stats.get("status"), str)]
        st.caption(" · ".join(statuses) or "Primary Evidence Intelligence counters are unavailable.")
    else:
        st.markdown("**Selected execution activity**")
        columns = st.columns(len(PRIMARY_COUNTERS))
        for col, (key, label) in zip(columns, PRIMARY_COUNTERS.items()):
            values = [stats[key] for stats in layers.values() if type(stats.get(key)) is int]
            col.metric(label, f"{sum(values):,}" if values else "Unavailable")
        st.caption("Totals include recorded counters for this execution. Current inventory is shown during inspection.")
        st.dataframe([{"Layer": name, "Recorded use": _recorded_layer_status(layers.get(name, {})),
                       **{label: _counter(layers.get(name, {}), key)
                                        for key, label in PRIMARY_COUNTERS.items()}}
                      for name in LAYERS.values()], hide_index=True)
    _health(st, receipt.get("optimization_health"))
    native = receipt.get("native", {})
    if native:
        st.markdown("**Native rendering cache**")
        labels = {"hits": "PDF hits", "misses": "PDF misses", "layout_hits": "Layout hits",
                  "layout_misses": "Layout misses", "avoided_pdf_conversions": "PDF conversions avoided"}
        st.caption(" · ".join(f"{label}: {native[key]:,}" for key, label in labels.items()
                             if type(native.get(key)) is int) or "Primary native counters unavailable.")


def _diagnostic_download(st, receipt, *, key, application_id=None, generation_id=None, fit=None):
    if not receipt and not generation_id:
        return
    data_key = f"{key}_cache_diagnostic_export"
    if st.button("Prepare Cache Diagnostics", key=f"{key}_prepare"):
        data = {"application_id": application_id, "generation_id": generation_id, **(receipt or {})}
        if isinstance(fit, dict):
            joint = fit.get("b228_live_joint") or {}
            for source in (fit, joint, joint.get("campaign") or {}):
                for name, value in source.items():
                    if any(part in name for part in ("elapsed", "duration", "timing", "fingerprint")):
                        data.setdefault("recorded_context", {})[name] = value
        st.session_state[data_key] = timed_ui_call("cache_diagnostic_json", json.dumps, data,
                                                  ensure_ascii=False, indent=2, default=str)
    if data := st.session_state.get(data_key):
        st.download_button("Download Cache Diagnostics", data, "cache_diagnostics.json",
                           "application/json", key=f"{key}_download", on_click="ignore")


def render_cache_management(st, database_path):
    st.header(PAGE)
    st.session_state.setdefault("cache_management_section", "Overview")
    section = st.segmented_control("Section", SECTIONS, key="cache_management_section",
                                   label_visibility="collapsed")
    try:
        manager = CacheManagement.for_workspace(database_path)
        if section == "Cache Entries":
            _entry_controls(st, manager, database_path)
        elif section == "Settings":
            _settings(st, manager)
        elif section == "Activity":
            recent = st.session_state.get("cache_management_activity", {})
            execution = st.selectbox("Recorded execution", list(recent), index=len(recent) - 1 if recent else None)
            _activity(st, recent.get(execution))
            _diagnostic_download(st, recent.get(execution), key=f"cache_activity_{execution}")
        else:
            _overview(st, manager)
    except UNAVAILABLE:
        st.warning("Cache data or settings are unavailable. Check the local cache file and configuration.")


def reset_application_cache_state(st):
    """Forget contextual selections and prepared downloads when leaving a scope."""
    for key in list(st.session_state):
        if key.startswith("app_cache_"):
            del st.session_state[key]
    st.session_state.pop("_application_cache_scope", None)


@fragment
def render_application_cache(st, application_id, fit, database_path, *, job_title="", company=""):
    return timed_ui_call("application_cache_fragment", _render_application_cache, st, application_id, fit,
                         database_path, job_title=job_title, company=company)


def _render_application_cache(st, application_id, fit, database_path, *, job_title="", company=""):
    generation_id = fit.get("generation_id") if isinstance(fit, dict) else None
    document_id = (fit.get("docx_sha256") or fit.get("docx_path")) if isinstance(fit, dict) else None
    workspace = workspace_identity(database_path)
    scope = (workspace, application_id, generation_id, document_id)
    if st.session_state.get("_application_cache_scope") != scope:
        reset_application_cache_state(st)
        st.session_state["_application_cache_scope"] = scope
    prefix = f"app_cache_{application_id}_{generation_id}"
    receipt = timed_ui_call("cache_recorded_execution", diagnostics, fit)
    if receipt and generation_id:
        recent = st.session_state.setdefault("cache_management_activity", {})
        key = f"Application {application_id} · {generation_id}"
        if key not in recent and len(recent) >= 20:
            recent.pop(next(iter(recent)))
        recent[key] = {**receipt, "application_id": application_id, "generation_id": generation_id}

    view = application_view(st.session_state, application_id, workspace=workspace)
    panel = timed_ui_call("cache_restore_view", view_expander, st, application_id, PAGE,
                          key=f"{prefix}_summary", preference="cache_summary", workspace=workspace)
    if not panel.open:
        return
    with panel:
        st.caption("Recorded execution statistics and current reusable cache entries are separate.")
        st.caption(f"Selected saved generation: {generation_id or 'Unavailable'}. These measurements describe the execution that produced this document, not the latest Generate & Fit action. Restoring a cached document does not rerun optimization.")
        _application_capacity_settings(st, database_path, prefix)
        _activity(st, receipt)
        actions, exports = st.columns(2)
        inspect_key = f"{prefix}_inspect"
        st.session_state.setdefault(inspect_key, view.get("cache_inspect", False))
        inspect = actions.checkbox("Inspect cache for this application", key=inspect_key)
        view["cache_inspect"] = inspect
        with exports:
            _diagnostic_download(st, receipt, key=prefix, application_id=application_id,
                                 generation_id=generation_id, fit=fit)
        if inspect:
            try:
                with st.spinner("Reading current cache availability…"):
                    manager = timed_ui_call("cache_workspace_resolution", CacheManagement.for_workspace, database_path)
                    title = " — ".join(str(value) for value in (job_title, company, f"App {application_id}") if value)
                    with st.expander("Selected execution details"):
                        st.caption(f"Selected generation {generation_id or 'Unavailable'}")
                    _entry_controls(st, manager, database_path, application=(application_id, title), prefix=prefix,
                                    preferences=view.setdefault("cache_filters", {}))
            except UNAVAILABLE:
                st.warning("Cache data or settings are unavailable for this application.")
