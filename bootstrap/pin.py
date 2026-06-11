"""
PiN CLI — Primordial Information Nodes
File: bootstrap/pin.py

A PiN is any meaningful unit of knowledge anchored to this project's memory graph:
files, folders, documents, images, designs, decisions, URLs, code fragments.
"Primordial" connects to Mycelium — primordia are the first growth points of a
fungal network. PiNs are the attachment points memory crystallises around.

Usage:
    # Anchor knowledge nodes
    python3 bootstrap/pin.py --add "Decision: API framework = FastAPI" --type decision \
        --content "Chose FastAPI over Flask for type safety and auto-docs." \
        --tags api backend decision --permanent

    python3 bootstrap/pin.py --add "Arch: System diagram" --type image \
        --image-refs docs/arch.png --file-refs src/main.py

    python3 bootstrap/pin.py --add "Spec: Requirements" --type doc \
        --file-refs bootstrap/GOALS.md --permanent

    python3 bootstrap/pin.py --add "Ref: External API docs" --type url \
        --url-refs https://api.example.com/docs

    # Query
    python3 bootstrap/pin.py --search "api"
    python3 bootstrap/pin.py --list
    python3 bootstrap/pin.py --list --pin-type decision
    python3 bootstrap/pin.py --list --permanent

    # Graph edges between nodes
    python3 bootstrap/pin.py --link pin:PIN_ID landmark:lm_foo documents
    python3 bootstrap/pin.py --link pin:PIN_ID file:src/api/main.py implements

    # Cross-project landmark bridging
    python3 bootstrap/pin.py --bridge lm_feature_1 \
        --remote-name "feature_1" --remote-project "other-project" \
        --confidence 0.95
    python3 bootstrap/pin.py --bridges            # list all bridges
    python3 bootstrap/pin.py --bridges lm_foo     # bridges for one landmark

    # Projects
    python3 bootstrap/pin.py --projects
    python3 bootstrap/pin.py --ensure-project "my-project" --path /some/path
"""

import sys
import os
import argparse
import json
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from coordinates import CoordinateStore

_DB_PATH = os.path.join(
    os.path.dirname(__file__), "..", "data", "databases", "coordinates.db"
)

PIN_TYPES = ["note", "file", "folder", "image", "doc", "url", "decision", "fragment"]
CONTENT_FORMATS = ["brief", "rich"]


def cmd_json_stdin(store: CoordinateStore, data: dict) -> None:
    """Handle JSON payload from stdin. Used by MCP server to avoid shell escaping issues."""
    action = data.get("action", "add")
    if action == "add":
        pin_id = store.add_pin(
            title=data["title"],
            pin_type=data.get("pin_type", "note"),
            content=data.get("content", ""),
            content_format=data.get("content_format", "brief"),
            tags=data.get("tags", []),
            file_refs=data.get("file_refs", []),
            image_refs=data.get("image_refs", []),
            url_refs=data.get("url_refs", []),
            project_id=data.get("project_id"),
            is_permanent=data.get("permanent", False),
            thread_id=data.get("thread_id"),
            session_id=data.get("session_id"),
        )
        ptype = data.get("pin_type", "note")
        print(f"PiN CREATED: {pin_id}  [{ptype}]")
        print(f"  Title: {data['title']}")
        if data.get("tags"):
            print(f"  Tags:  {', '.join(data['tags'])}")
        if data.get("file_refs"):
            print(f"  Files: {', '.join(data['file_refs'])}")
        if data.get("image_refs"):
            print(f"  Images:{', '.join(data['image_refs'])}")
        if data.get("url_refs"):
            print(f"  URLs:  {', '.join(data['url_refs'])}")
        if data.get("permanent"):
            print("  ★ PERMANENT — will never decay")
        if data.get("content_format", "brief") == "rich":
            print("  📋 RICH — structured markdown content")
    elif action == "update":
        store.update_pin(
            pin_id=data["pin_id"],
            content=data.get("content"),
            content_format=data.get("content_format"),
            tags=data.get("tags"),
            file_refs=data.get("file_refs"),
            image_refs=data.get("image_refs"),
            url_refs=data.get("url_refs"),
            is_permanent=data.get("permanent") if "permanent" in data else None,
        )
        print(f"PiN UPDATED: {data['pin_id']}")
    else:
        print(f"ERROR: Unknown action '{action}'. Supported: add, update")
        sys.exit(1)


def cmd_add(store: CoordinateStore, args) -> None:
    pin_id = store.add_pin(
        title=args.add,
        pin_type=args.pin_type or "note",
        content=args.content or "",
        content_format=args.content_format or "brief",
        tags=args.tags or [],
        file_refs=args.file_refs or [],
        image_refs=args.image_refs or [],
        url_refs=args.url_refs or [],
        project_id=args.project or None,
        is_permanent=args.permanent,
        thread_id=getattr(args, 'thread_id', None),
        session_id=getattr(args, 'session_id', None),
    )
    ptype = args.pin_type or "note"
    print(f"PiN CREATED: {pin_id}  [{ptype}]")
    print(f"  Title: {args.add}")
    if args.tags:
        print(f"  Tags:  {', '.join(args.tags)}")
    if args.file_refs:
        print(f"  Files: {', '.join(args.file_refs)}")
    if args.image_refs:
        print(f"  Images:{', '.join(args.image_refs)}")
    if args.url_refs:
        print(f"  URLs:  {', '.join(args.url_refs)}")
    if args.permanent:
        print("  ★ PERMANENT — will never decay")
    if (args.content_format or "brief") == "rich":
        print("  📋 RICH — structured markdown content")


def cmd_update(store: CoordinateStore, args) -> None:
    perm = True if args.permanent else (False if args.no_permanent else None)
    store.update_pin(
        pin_id=args.update,
        content=args.content,
        content_format=args.content_format if args.content_format != "brief" else None,
        tags=args.tags,
        file_refs=args.file_refs,
        image_refs=args.image_refs,
        url_refs=args.url_refs,
        is_permanent=perm,
    )
    print(f"PiN UPDATED: {args.update}")


def _format_file_refs(pin: dict, store: CoordinateStore) -> str:
    """Format file refs for display, highlighting missing paths."""
    file_refs = pin.get("file_refs")
    if not file_refs:
        return ""
    missing = [
        ref
        for ref in file_refs
        if not os.path.exists(
            ref
            if os.path.isabs(ref)
            else os.path.join(os.path.dirname(store.db_path), "..", ref)
        )
    ]
    lines = f"  files: {', '.join(file_refs)}"
    if missing:
        lines += f"\n  ⚠ MISSING: {', '.join(missing)}"
    return lines


def _format_pin_header(pin: dict) -> str:
    """Format a PiN's header line with id, type, project, and status flags."""
    perm_flag = " ★" if pin["is_permanent"] else ""
    proj = f" [{pin['project_id'][:8]}]" if pin.get("project_id") else ""
    ref_status = pin.get("ref_status", "alive")
    status_flag = f" ⚠ {ref_status.upper()}" if ref_status != "alive" else ""
    return f"  {pin['pin_id']}{perm_flag}  [{pin['pin_type']}]{proj}{status_flag}  {pin['title']}"


def cmd_list(store: CoordinateStore, args) -> None:
    """List PiNs with formatted output."""
    pins = store.get_pins(
        project_id=args.project or None,
        pin_type=args.pin_type or None,
        permanent_only=args.permanent,
        limit=args.limit,
        validate=not args.no_validate,
    )
    if not pins:
        print("No PiNs found.")
        return

    print(f"PiNs ({len(pins)}):")
    print()
    for p in pins:
        print(_format_pin_header(p))
        if p.get("tags"):
            print(f"  tags: {', '.join(p['tags'])}")
        file_line = _format_file_refs(p, store)
        if file_line:
            print(file_line)
        if p.get("image_refs"):
            print(f"  images: {', '.join(p['image_refs'])}")
        if p.get("url_refs"):
            print(f"  urls: {', '.join(p['url_refs'])}")
        preview = (p.get("content") or "").strip()[:80].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_recent(store: CoordinateStore, args) -> None:
    """List PiNs sorted by creation date, most recent first."""
    from datetime import datetime, timedelta

    pins = store.get_pins(
        project_id=args.project or None,
        pin_type=args.pin_type or None,
        permanent_only=args.permanent,
        limit=10000,  # fetch all, then filter and sort
        validate=not args.no_validate,
    )
    if not pins:
        print("No PiNs found.")
        return

    # Filter by days if specified
    days = args.days or 0
    if days > 0:
        cutoff_ts = (datetime.now() - timedelta(days=days)).timestamp()
        filtered = []
        for p in pins:
            created = p.get("created_at", 0)
            try:
                created_val = float(created) if created else 0
            except (ValueError, TypeError):
                created_val = 0
            if created_val >= cutoff_ts:
                filtered.append(p)
        pins = filtered

    # Sort by created_at descending (most recent first)
    def _sort_key(p):
        try:
            return float(p.get("created_at", 0))
        except (ValueError, TypeError):
            return 0

    pins.sort(key=_sort_key, reverse=True)

    # Apply limit after sorting
    pins = pins[: args.limit]

    if not pins:
        print(
            f"No PiNs found in the last {days} days." if days > 0 else "No PiNs found."
        )
        return

    time_label = f" (last {days} days)" if days > 0 else ""
    print(f"Recent PiNs ({len(pins)}){time_label}:")
    print()
    for p in pins:
        perm_flag = " ★" if p["is_permanent"] else ""
        created_raw = p.get("created_at", 0)
        try:
            created_dt = datetime.fromtimestamp(float(created_raw))
            created = created_dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError, OSError):
            created = "unknown"
        print(f"  {created}  {p['pin_id']}{perm_flag}  [{p['pin_type']}]  {p['title']}")
        preview = (p.get("content") or "").strip()[:60].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_count(store: CoordinateStore, args) -> None:
    """Show PiN type distribution statistics."""
    pins = store.get_pins(
        project_id=args.project or None,
        limit=10000,
        validate=not args.no_validate,
    )
    if not pins:
        print("No PiNs found.")
        return

    # Count by type
    type_counts = {}
    permanent_counts = {}
    for p in pins:
        ptype = p.get("pin_type", "note")
        type_counts[ptype] = type_counts.get(ptype, 0) + 1
        if p.get("is_permanent"):
            permanent_counts[ptype] = permanent_counts.get(ptype, 0) + 1

    total = len(pins)
    total_permanent = sum(permanent_counts.values())

    print(f"PiN Distribution ({total} total, {total_permanent} permanent):")
    print()
    for ptype in sorted(type_counts.keys()):
        count = type_counts[ptype]
        perm = permanent_counts.get(ptype, 0)
        pct = (count / total * 100) if total > 0 else 0
        perm_str = f" ({perm} permanent)" if perm > 0 else ""
        print(f"  {ptype:12s}  {count:4d}  ({pct:5.1f}%){perm_str}")
    print()


def cmd_count_simple(store: CoordinateStore, args) -> None:
    """Print a simple type distribution (no validation, no percentages)."""
    pins = store.get_pins(project_id=args.project or None, limit=10000)
    type_counts = {}
    for p in pins:
        ptype = p.get("pin_type", "note")
        type_counts[ptype] = type_counts.get(ptype, 0) + 1
    for ptype in sorted(type_counts.keys()):
        print(f"  {ptype}: {type_counts[ptype]}")
    print(f"  Total: {len(pins)}")


def cmd_read(store: CoordinateStore, args) -> None:
    """Read a single PiN by ID with full content."""
    pin = store.get_pin(args.read)
    if not pin:
        print(f"ERROR: PiN not found: {args.read}")
        sys.exit(1)
    perm_flag = " ★ PERMANENT" if pin["is_permanent"] else ""
    print(f"# {pin['pin_id']}{perm_flag}")
    print(f"Type: {pin['pin_type']}")
    print(f"Title: {pin['title']}")
    print(f"Created: {datetime.fromtimestamp(pin['created_at']).isoformat()}")
    print(f"Updated: {datetime.fromtimestamp(pin['updated_at']).isoformat()}")
    if pin.get("tags"):
        print(f"Tags: {', '.join(pin['tags'])}")
    if pin.get("file_refs"):
        print(f"File refs: {', '.join(pin['file_refs'])}")
    if pin.get("image_refs"):
        print(f"Image refs: {', '.join(pin['image_refs'])}")
    if pin.get("url_refs"):
        print(f"URL refs: {', '.join(pin['url_refs'])}")
    print()
    print(pin.get("content") or "(no content)")


def cmd_search_thread(store: CoordinateStore, args) -> None:
    """Search PiNs filtered by thread_id."""
    query = args.search_thread[1] if len(args.search_thread) > 1 else ""
    thread_id = args.search_thread[0]
    results = store.search_pins_by_thread(
        thread_id=thread_id,
        query=query,
        limit=args.limit,
        validate=not args.no_validate,
    )
    if not results:
        print(f"No PiNs for thread '{thread_id}'" + (f" matching '{query}'." if query else "."))
        return
    print(f"PiN SEARCH by THREAD '{thread_id}'" + (f" query='{query}'" if query else "") + f" — {len(results)} result(s)")
    print()
    for p in results:
        print(_format_pin_header(p))
        preview = (p.get("content") or "").strip()[:100].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_search_session(store: CoordinateStore, args) -> None:
    """Search PiNs filtered by session_id."""
    query = args.search_session[1] if len(args.search_session) > 1 else ""
    session_id = args.search_session[0]
    results = store.search_pins_by_session(
        session_id=session_id,
        query=query,
        limit=args.limit,
        validate=not args.no_validate,
    )
    if not results:
        print(f"No PiNs for session '{session_id}'" + (f" matching '{query}'." if query else "."))
        return
    print(f"PiN SEARCH by SESSION '{session_id}'" + (f" query='{query}'" if query else "") + f" — {len(results)} result(s)")
    print()
    for p in results:
        print(_format_pin_header(p))
        preview = (p.get("content") or "").strip()[:100].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_thread_pins(store: CoordinateStore, args) -> None:
    """Get all pins for a thread including related file pins."""
    thread_id = args.thread_pins
    results = store.get_thread_pins(
        thread_id=thread_id,
        limit=args.limit,
        validate=not args.no_validate,
    )
    if not results:
        print(f"No PiNs found for thread '{thread_id}'.")
        return
    print(f"THREAD PINS for '{thread_id}' ({len(results)} result(s)):")
    print()
    for p in results:
        print(_format_pin_header(p))
        if p.get("tags"):
            print(f"  tags: {', '.join(p['tags'])}")
        preview = (p.get("content") or "").strip()[:100].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_session_pins(store: CoordinateStore, args) -> None:
    """Get all pins for a session including related file pins."""
    session_id = args.session_pins
    results = store.get_session_pins(
        session_id=session_id,
        limit=args.limit,
        validate=not args.no_validate,
    )
    if not results:
        print(f"No PiNs found for session '{session_id}'.")
        return
    print(f"SESSION PINS for '{session_id}' ({len(results)} result(s)):")
    print()
    for p in results:
        print(_format_pin_header(p))
        if p.get("tags"):
            print(f"  tags: {', '.join(p['tags'])}")
        preview = (p.get("content") or "").strip()[:100].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_search(store: CoordinateStore, args) -> None:
    """Search PiNs with optional date-range filtering."""
    results = store.search_pins(
        args.search, limit=args.limit, validate=not args.no_validate
    )
    if not results:
        print(f"No PiNs matching '{args.search}'.")
        return

    # Apply date-range filtering if specified
    if args.from_date or args.to_date:
        from datetime import datetime

        filtered = []
        for p in results:
            created_raw = p.get("created_at", 0)
            try:
                created_ts = float(created_raw) if created_raw else 0
                created_dt = datetime.fromtimestamp(created_ts)
            except (ValueError, TypeError, OSError):
                continue  # Skip PiNs with invalid timestamps

            if args.from_date:
                try:
                    from_dt = datetime.strptime(args.from_date, "%Y-%m-%d")
                except ValueError:
                    print(
                        f"ERROR: Invalid --from date format: {args.from_date}. Use YYYY-MM-DD."
                    )
                    return
                if created_dt < from_dt:
                    continue

            if args.to_date:
                try:
                    to_dt = datetime.strptime(args.to_date, "%Y-%m-%d")
                except ValueError:
                    print(
                        f"ERROR: Invalid --to date format: {args.to_date}. Use YYYY-MM-DD."
                    )
                    return
                if created_dt > to_dt:
                    continue

            filtered.append(p)
        results = filtered

    if not results:
        date_info = ""
        if args.from_date:
            date_info += f" from {args.from_date}"
        if args.to_date:
            date_info += f" to {args.to_date}"
        print(f"No PiNs matching '{args.search}'{date_info}.")
        return

    date_info = ""
    if args.from_date:
        date_info += f" from {args.from_date}"
    if args.to_date:
        date_info += f" to {args.to_date}"
    print(f"PiN SEARCH: '{args.search}'{date_info} — {len(results)} result(s)")
    print()
    for p in results:
        perm_flag = " ★" if p["is_permanent"] else ""
        ref_status = p.get("ref_status", "alive")
        status_flag = f" ⚠ {ref_status.upper()}" if ref_status != "alive" else ""
        print(
            f"  {p['pin_id']}{perm_flag}  [{p['pin_type']}]{status_flag}  {p['title']}"
        )
        preview = (p.get("content") or "").strip()[:100].replace("\n", " ")
        if preview:
            print(f"  {preview}...")
        print()


def cmd_link(store: CoordinateStore, args) -> None:
    """
    Link two nodes: "type:id type:id relationship"
    Examples:
      pin:pin_abc123 landmark:lm_foo documents
      pin:pin_abc123 file:src/main.py implements
    """
    try:
        src_type, src_id = args.link[0].split(":", 1)
        tgt_type, tgt_id = args.link[1].split(":", 1)
        relationship = args.link[2] if len(args.link) > 2 else "references"
    except ValueError:
        print("ERROR: --link expects: source_type:id target_type:id [relationship]")
        sys.exit(1)

    link_id = store.add_pin_link(
        source_type=src_type,
        source_id=src_id,
        target_type=tgt_type,
        target_id=tgt_id,
        relationship=relationship,
    )
    print(f"PiN LINK CREATED: link_id={link_id}")
    print(f"  {src_type}:{src_id} --[{relationship}]--> {tgt_type}:{tgt_id}")


def cmd_bridge(store: CoordinateStore, args) -> None:
    """Register a cross-project landmark bridge."""
    bridge_id = store.add_landmark_bridge(
        local_landmark_id=args.bridge,
        remote_landmark_name=args.remote_name,
        remote_project_id=args.remote_project or None,
        remote_instance_id=args.remote_instance or None,
        remote_landmark_id=args.remote_id or None,
        confidence=args.confidence,
        bridge_type=args.bridge_type,
        notes=args.notes,
    )
    print(f"LANDMARK BRIDGE CREATED: {bridge_id}")
    print(f"  Local:  {args.bridge}")
    print(
        f"  Remote: {args.remote_name}  (project={args.remote_project}  instance={args.remote_instance})"
    )
    print(f"  Type: {args.bridge_type}  Confidence: {args.confidence:.2f}")


def cmd_bridges(store: CoordinateStore, args) -> None:
    landmark_id = args.bridges if args.bridges not in (True, None, "") else None
    bridges = store.get_landmark_bridges(local_landmark_id=landmark_id or None)
    if not bridges:
        print("No landmark bridges registered.")
        return
    print(f"LANDMARK BRIDGES ({len(bridges)}):")
    print()
    for b in bridges:
        print(f"  {b['bridge_id']}  [{b['bridge_type']}]  conf:{b['confidence']:.2f}")
        print(f"    local:  {b['local_landmark_id']}")
        print(f"    remote: {b['remote_landmark_name']}")
        if b.get("remote_project_id"):
            print(f"    project:{b['remote_project_id']}")
        if b.get("remote_instance_id"):
            print(f"    instance:{b['remote_instance_id']}")
        if b.get("notes"):
            print(f"    notes: {b['notes']}")
        print()


def cmd_projects(store: CoordinateStore) -> None:
    projects = store.get_projects()
    if not projects:
        print("No projects registered.")
        return
    print(f"REGISTERED PROJECTS ({len(projects)}):")
    for p in projects:
        tags = json.loads(p.get("tags") or "[]")
        tags_str = f"  tags: {', '.join(tags)}" if tags else ""
        print(f"  {p['project_id'][:8]}  {p['name']}  {p.get('path', '')}")
        if tags_str:
            print(tags_str)
        if p.get("description"):
            print(f"  {p['description']}")
        print()


def cmd_ensure_project(store: CoordinateStore, args) -> None:
    project_id = store.ensure_project(
        name=args.ensure_project,
        path=args.path or "",
        description=args.description or "",
        tags=args.tags or [],
    )
    print(f"PROJECT: {args.ensure_project}  id={project_id}")


def cmd_validate(store: CoordinateStore, args) -> None:
    """Validate all PiN file_refs for liveness and update ref_status."""
    pins = store.get_pins(limit=10000, validate=True)
    alive = sum(1 for p in pins if p.get("ref_status") == "alive")
    degraded = sum(1 for p in pins if p.get("ref_status") == "degraded")
    dead = sum(1 for p in pins if p.get("ref_status") == "dead")

    print(f"PiN VALIDATION COMPLETE")
    print(f"  Total: {len(pins)}")
    print(f"  ✅ Alive: {alive}")
    print(f"  ⚠ Degraded (some refs missing): {degraded}")
    print(f"  ❌ Dead (all refs missing): {dead}")
    print()

    if degraded > 0 or dead > 0:
        print("PiNs with missing file references:")
        for p in pins:
            if p.get("ref_status") != "alive":
                perm = " ★" if p.get("is_permanent") else ""
                print(
                    f"  {p['pin_id']}{perm}  [{p.get('ref_status', '?')}]  {p['title']}"
                )
                if p.get("file_refs"):
                    for ref in p["file_refs"]:
                        ref_path = (
                            ref
                            if os.path.isabs(ref)
                            else os.path.join(os.path.dirname(store.db_path), "..", ref)
                        )
                        exists = "✓" if os.path.exists(ref_path) else "✗"
                        print(f"    {exists} {ref}")
                print()

    if args.purge_dead and dead > 0:
        # Remove dead PiNs that are NOT permanent
        removed = 0
        for p in pins:
            if p.get("ref_status") == "dead" and not p.get("is_permanent"):
                store.delete_pin(p["pin_id"])
                removed += 1
        print(f"\n🗑 Purged {removed} dead non-permanent PiNs.")
    elif dead > 0:
        print("\nTip: Use --validate --purge-dead to remove dead non-permanent PiNs.")


def main():
    parser = argparse.ArgumentParser(
        description="PiN CLI — Primordial Information Nodes in the coordinate graph"
    )

    # PiN operations
    parser.add_argument(
        "--add", metavar="TITLE", help="Anchor a new PiN with this title"
    )
    parser.add_argument("--update", metavar="PIN_ID", help="Update an existing PiN")
    parser.add_argument("--list", action="store_true", help="List PiNs")
    parser.add_argument(
        "--read", metavar="PIN_ID", help="Read a single PiN by ID (returns full content)"
    )
    parser.add_argument(
        "--search", metavar="QUERY", help="Search PiNs by title/content/tags/file_refs"
    )
    parser.add_argument(
        "--search-thread",
        nargs="+",
        metavar="THREAD_ID",
        help="Search PiNs by thread ID. Usage: --search-thread THREAD_ID [QUERY]",
    )
    parser.add_argument(
        "--search-session",
        nargs="+",
        metavar="SESSION_ID",
        help="Search PiNs by session ID. Usage: --search-session SESSION_ID [QUERY]",
    )
    parser.add_argument(
        "--thread-pins",
        metavar="THREAD_ID",
        help="Get all PiNs for a thread including related file pins",
    )
    parser.add_argument(
        "--session-pins",
        metavar="SESSION_ID",
        help="Get all PiNs for a session including related file pins",
    )
    parser.add_argument(
        "--from",
        dest="from_date",
        metavar="YYYY-MM-DD",
        help="With --search, only show PiNs created on or after this date",
    )
    parser.add_argument(
        "--to",
        dest="to_date",
        metavar="YYYY-MM-DD",
        help="With --search, only show PiNs created on or before this date",
    )
    parser.add_argument(
        "--recent",
        action="store_true",
        help="List PiNs sorted by creation date (most recent first)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=0,
        help="With --recent, only show PiNs from the last N days (default: all)",
    )
    parser.add_argument(
        "--link",
        nargs="+",
        metavar="TYPE:ID",
        help="Link two nodes: src_type:id tgt_type:id [relationship]",
    )

    # Landmark bridge operations
    parser.add_argument(
        "--bridge",
        metavar="LOCAL_LANDMARK_ID",
        help="Register a cross-project landmark bridge (provide local landmark ID)",
    )
    parser.add_argument(
        "--bridges",
        metavar="LANDMARK_ID",
        nargs="?",
        const=True,
        help="List all landmark bridges, or filter to one landmark ID",
    )
    parser.add_argument(
        "--remote-name",
        metavar="NAME",
        help="Remote landmark name/task_class for --bridge",
    )
    parser.add_argument(
        "--remote-project", metavar="PROJECT_ID", help="Remote project ID for --bridge"
    )
    parser.add_argument(
        "--remote-instance",
        metavar="INSTANCE_ID",
        help="Remote instance UUID for --bridge",
    )
    parser.add_argument(
        "--remote-id",
        metavar="LANDMARK_ID",
        help="Remote landmark direct ID for --bridge (optional)",
    )
    parser.add_argument(
        "--confidence",
        type=float,
        default=1.0,
        help="Bridge confidence 0.0-1.0 (default: 1.0)",
    )
    parser.add_argument(
        "--bridge-type",
        default="equivalent",
        choices=["equivalent", "similar", "inverse"],
        help="Bridge type (default: equivalent)",
    )
    parser.add_argument("--notes", metavar="TEXT", help="Notes for the bridge")

    # Project operations
    parser.add_argument(
        "--projects", action="store_true", help="List registered projects"
    )
    parser.add_argument(
        "--ensure-project",
        metavar="NAME",
        help="Register a project by name (idempotent)",
    )

    # PiN fields
    parser.add_argument(
        "--type", dest="pin_type", choices=PIN_TYPES, help="PiN type (default: note)"
    )
    parser.add_argument(
        "--content", metavar="MARKDOWN", help="Markdown body / description"
    )
    parser.add_argument("--tags", nargs="+", metavar="TAG")
    parser.add_argument(
        "--file-refs", nargs="+", metavar="PATH", help="File or folder paths"
    )
    parser.add_argument(
        "--image-refs", nargs="+", metavar="PATH", help="Image paths/URLs"
    )
    parser.add_argument("--url-refs", nargs="+", metavar="URL", help="External URLs")
    parser.add_argument(
        "--project",
        metavar="PROJECT_ID",
        help="Project to associate with this PiN/list",
    )
    parser.add_argument(
        "--permanent", action="store_true", help="Mark as permanent (never decays)"
    )
    parser.add_argument(
        "--no-permanent", action="store_true", help="Remove permanent flag from a PiN"
    )
    parser.add_argument(
        "--thread-id", metavar="THREAD_ID", help="Thread ID for chain continuity"
    )
    parser.add_argument(
        "--session-id", metavar="SESSION_ID", help="Session ID for chain continuity"
    )
    parser.add_argument(
        "--content-format",
        choices=CONTENT_FORMATS,
        default="brief",
        help="Content format: brief (one-liner, default) or rich (structured markdown)",
    )
    parser.add_argument(
        "--content-format",
        choices=CONTENT_FORMATS,
        default="brief",
        help="Content format: brief (one-liner, default) or rich (structured markdown)",
    )

    # Project fields
    parser.add_argument(
        "--path", metavar="PATH", help="Filesystem path for --ensure-project"
    )
    parser.add_argument(
        "--description", metavar="TEXT", help="Description for --ensure-project"
    )

    # Common
    parser.add_argument(
        "--limit", type=int, default=50, help="Max results (default: 50)"
    )
    parser.add_argument(
        "--count",
        action="store_true",
        help="Show PiN type distribution statistics",
    )
    parser.add_argument(
        "--no-validate",
        action="store_true",
        help="Skip auto-validation of file_refs when listing/searching PiNs",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate all PiN file_refs for liveness and show status",
    )
    parser.add_argument(
        "--purge-dead",
        action="store_true",
        help="With --validate, remove dead non-permanent PiNs (use with caution)",
    )
    parser.add_argument(
        "--json-stdin",
        action="store_true",
        help="Read JSON payload from stdin (used by MCP server to avoid shell escaping)",
    )

    args = parser.parse_args()
    store = CoordinateStore(_DB_PATH)

    # JSON stdin mode — used by MCP server to avoid shell escaping issues
    if args.json_stdin:
        try:
            data = json.load(sys.stdin)
        except json.JSONDecodeError as e:
            print(f"ERROR: Invalid JSON on stdin: {e}")
            sys.exit(1)
        cmd_json_stdin(store, data)
        return

    if args.add:
        cmd_add(store, args)
    elif args.update:
        cmd_update(store, args)
    elif args.list:
        cmd_list(store, args)
    elif args.read:
        cmd_read(store, args)
    elif args.recent:
        cmd_recent(store, args)
    elif args.search:
        cmd_search(store, args)
    elif args.search_thread:
        cmd_search_thread(store, args)
    elif args.search_session:
        cmd_search_session(store, args)
    elif args.thread_pins:
        cmd_thread_pins(store, args)
    elif args.session_pins:
        cmd_session_pins(store, args)
    elif args.count:
        cmd_count(store, args)
    elif args.link:
        cmd_link(store, args)
    elif args.bridge:
        if not args.remote_name:
            print("ERROR: --bridge requires --remote-name")
            sys.exit(1)
        cmd_bridge(store, args)
    elif args.bridges is not None:
        cmd_bridges(store, args)
    elif args.projects:
        cmd_projects(store)
    elif args.ensure_project:
        cmd_ensure_project(store, args)
    elif args.validate:
        cmd_validate(store, args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
