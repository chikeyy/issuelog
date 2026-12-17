# -*- coding: utf-8 -*-
"""IssueLog core: compare two model snapshots and write the change log.

Pure Python, runs on IronPython 2.7 (inside Revit via pyRevit) and CPython 3
(tests, command line). No Revit imports here.

Snapshot format (schema 1), all lengths in millimetres:
{
  "schema": 1, "model": "...", "taken": "2026-12-17T10:00:00", "label": "Issue 03",
  "ro_params": ["Area", "Volume", ...],          # read-only (derived) parameter names
  "elements": {uid: {"id": 123, "cat": "Doors", "fam": "...", "type": "...",
                     "level": "...", "view": owner_view_uid_or_null,
                     "loc": [x, y, z] | [[x, y, z], [x, y, z]] | null,
                     "bb": [minx, miny, minz, maxx, maxy, maxz] | null,
                     "p": {param: value}}},
  "views":  {view_uid: {"name": "...", "kind": "FloorPlan", "els": [uid, ...]}},
  "sheets": {sheet_uid: {"num": "A-101", "name": "...", "views": [view_uid, ...]}}
}
"""
from __future__ import print_function, division

import io
import json
import math
import re

SCHEMA = 2  # 2 = parameters keyed by language-independent ids (see pnames)

# Parameters that change without anyone editing the drawing.
NOISE_PARAMS = set([
    "Edited by", "Workset", "Design Option", "Moves With Grids", "Moves With Nearby Elements",
    "IFC GUID", "IfcGUID", "Type IfcGUID", "Image", "Type Image",
    # these repeat the family / type fields that are compared on their own
    "Family and Type", "Family", "Type", "Type Id", "Family Name", "Type Name",
])

# Never treat these as derived, even if an older snapshot listed them as read-only somewhere.
ALWAYS_EDITABLE = set(["Name", "Mark", "Comments", "Number", "Text", "Description", "Type Mark", "Keynote",
                       "b:ALL_MODEL_MARK", "b:ROOM_NAME", "b:ROOM_NUMBER", "b:ALL_MODEL_INSTANCE_COMMENTS",
                       "x:Text", "b:ALL_MODEL_DESCRIPTION", "b:ALL_MODEL_TYPE_MARK", "b:KEYNOTE_PARAM"])

# Schema 1.2 snapshots key parameters by a language-independent id, so a German and an English Revit
# compare cleanly: "b:<BuiltInParameter>", "s:<shared GUID>", "n:<project parameter name>", "x:Text".
# Display names travel in snapshot["pnames"]. Older snapshots (no "pnames") are keyed by display name.
NOISE_KEYS = set(["b:EDITED_BY", "b:ELEM_PARTITION_PARAM", "b:DESIGN_OPTION_ID", "b:IFC_GUID",
                  "b:IFC_TYPE_GUID", "b:ALL_MODEL_IMAGE", "b:ALL_MODEL_TYPE_IMAGE",
                  "b:ELEM_FAMILY_AND_TYPE_PARAM", "b:ELEM_FAMILY_PARAM", "b:ELEM_TYPE_PARAM", "b:SYMBOL_ID_PARAM",
                  "b:ALL_MODEL_FAMILY_NAME", "b:ALL_MODEL_TYPE_NAME", "b:SYMBOL_NAME_PARAM",
                  "b:SYMBOL_FAMILY_NAME_PARAM", "b:ELEM_CATEGORY_PARAM", "b:ELEM_CATEGORY_PARAM_MT"])
# Revit BuiltInCategory ids (language-independent) for the categories the code reasons about.
BIC = {"Doors": -2000023, "Windows": -2000014, "Generic Models": -2000151, "Casework": -2001000,
       "Curtain Panels": -2000170, "Furniture Systems": -2001100, "Rooms": -2000160, "Text Notes": -2000300,
       "Dimensions": -2000260}
_KEY_OF = {"Mark": "b:ALL_MODEL_MARK", "Number": "b:ROOM_NUMBER", "Name": "b:ROOM_NAME", "Text": "x:Text"}

# Tolerances in mm.
MOVE_TOL = 1.0
BBOX_TOL = 5.0
# Geometry shifts below this, with nothing else edited, are follow-on effects (joins re-cleaning after a
# wall type swap, etc.). They are still listed, under "Follow-on changes", but not clouded.
MINOR_MM = 25.0
# Deleting / adding these also deletes / adds what is nested in them (muntins, trims, frames).
HOST_CATS = set(["Doors", "Windows", "Curtain Panels", "Furniture Systems", "Casework", "Generic Models"])
HOST_BICS = set(BIC[c] for c in HOST_CATS)


# --------------------------------------------------------------------------- io

def load_snapshot(path):
    if path.lower().endswith(".gz"):
        import gzip
        with gzip.open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8"))
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(obj, path):
    """Write JSON with every non-ASCII character escaped. Our own writer: IronPython's json module
    fails on characters such as the degree sign whichever ensure_ascii setting is used."""
    parts = []
    _dump(obj, parts)
    with io.open(path, "w", encoding="ascii") as f:
        f.write(u"".join(parts))


_ESC = {u'"': u'\\"', u"\\": u"\\\\", u"\n": u"\\n", u"\r": u"\\r", u"\t": u"\\t"}


_PLAIN = re.compile(u'^[\\x20-\\x7e]*$')


def _str(v):
    if _PLAIN.match(v) and u'"' not in v and u"\\" not in v:
        return u'"' + v + u'"'
    out = []
    for ch in v:
        o = ord(ch)
        if ch in _ESC:
            out.append(_ESC[ch])
        elif o < 0x20 or o > 0x7e:
            if o > 0xFFFF:  # outside the BMP (CPython only): surrogate pair
                o -= 0x10000
                out.append(u"\\u%04x\\u%04x" % (0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)))
            else:
                out.append(u"\\u%04x" % o)
        else:
            out.append(ch)
    return u'"' + u"".join(out) + u'"'


def _dump(o, parts):
    if o is None:
        parts.append(u"null")
    elif o is True:
        parts.append(u"true")
    elif o is False:
        parts.append(u"false")
    elif isinstance(o, dict):
        parts.append(u"{")
        first = True
        for k in sorted(o.keys(), key=lambda x: u"%s" % x):
            if not first:
                parts.append(u",")
            first = False
            parts.append(_str(u"%s" % k))
            parts.append(u":")
            _dump(o[k], parts)
        parts.append(u"}")
    elif isinstance(o, (list, tuple, set)):
        parts.append(u"[")
        for i, x in enumerate(o):
            if i:
                parts.append(u",")
            _dump(x, parts)
        parts.append(u"]")
    elif isinstance(o, float):
        parts.append(repr(round(o, 4)) if o == o and o not in (float("inf"), float("-inf")) else u"null")
    elif isinstance(o, (int,)) or type(o).__name__ in ("long", "Int64", "Int32"):
        parts.append(u"%d" % int(o))
    else:
        parts.append(_str(o if isinstance(o, type(u"")) else (u"%s" % o)))


# ------------------------------------------------------------------ geometry

def _num(v):
    return isinstance(v, (int, float))


def _is_point(v):
    return isinstance(v, list) and len(v) == 3 and all(_num(x) for x in v)


def _dist(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def _loc_delta(old, new):
    """Return (moved, vector, size_mm): vector = translation in mm (None if reshaped), size = largest shift."""
    if old is None and new is None:
        return False, None, 0.0
    if old is None or new is None:
        return True, None, 1e9
    if _is_point(old) and _is_point(new):
        d = _dist(old, new)
        return d > MOVE_TOL, [new[i] - old[i] for i in range(3)], d
    if isinstance(old, list) and isinstance(new, list) and len(old) == 2 and len(new) == 2 \
            and _is_point(old[0]) and _is_point(new[0]):
        d0 = _dist(old[0], new[0])
        d1 = _dist(old[1], new[1])
        if d0 <= MOVE_TOL and d1 <= MOVE_TOL:
            return False, None, 0.0
        v0 = [new[0][i] - old[0][i] for i in range(3)]
        v1 = [new[1][i] - old[1][i] for i in range(3)]
        if _dist(v0, v1) <= MOVE_TOL:  # pure translation
            return True, v0, d0
        return True, None, max(d0, d1)  # reshaped (length or end changed)
    return old != new, None, 1e9


def _bb_changed(old, new):
    if old is None or new is None:
        return old != new
    return any(abs(old[i] - new[i]) > BBOX_TOL for i in range(6))


def _curve_len(loc):
    if isinstance(loc, list) and len(loc) == 2 and _is_point(loc[0]):
        return _dist(loc[0], loc[1])
    return None


def describe_move(vec):
    """'moved 600 mm east' / 'moved 450 mm north-west' / 'moved 300 mm up'."""
    if vec is None:
        return None
    dx, dy, dz = vec
    h = math.sqrt(dx * dx + dy * dy)
    parts = []
    if h > MOVE_TOL:
        ang = math.degrees(math.atan2(dy, dx)) % 360
        names = ["east", "north-east", "north", "north-west", "west", "south-west", "south", "south-east"]
        parts.append("%s %s" % (fmt_mm(h), names[int(((ang + 22.5) % 360) // 45)]))
    if abs(dz) > MOVE_TOL:
        parts.append("%s %s" % (fmt_mm(abs(dz)), "up" if dz > 0 else "down"))
    if not parts:
        return None
    return "moved " + " and ".join(parts)


def fmt_mm(v):
    return "%d mm" % int(round(abs(v)))


# ------------------------------------------------------------------ diff

def _is_cat(el, name):
    b = el.get("bic")
    return (b == BIC.get(name)) if b is not None else (el.get("cat") == name)


def _pv(p, name):
    return p.get(_KEY_OF.get(name, name)) or p.get(name)


def _label(el):
    """Short human name: 'Door D-104 (Single-Flush: 900 x 2100mm)'."""
    cat = el.get("cat") or "Element"
    singular = SINGULAR.get(cat, cat)
    p = el.get("p") or {}
    mark = _pv(p, "Mark") or _pv(p, "Number") or ""
    name = _pv(p, "Name") if _is_cat(el, "Rooms") else None
    ft = el.get("type") or ""
    fam = el.get("fam") or ""
    kind = ("%s: %s" % (fam, ft)) if fam and ft and fam != ft else (ft or fam)
    bits = [singular]
    if mark:
        bits.append(mark)
    if name:
        bits.append(u'"%s"' % name)
    s = u" ".join(bits)
    if kind and not (_is_cat(el, "Text Notes") or _is_cat(el, "Dimensions") or _is_cat(el, "Rooms")):
        s += u" (%s)" % kind
    return s


SINGULAR = {
    "Doors": "Door", "Windows": "Window", "Walls": "Wall", "Floors": "Floor", "Roofs": "Roof",
    "Ceilings": "Ceiling", "Rooms": "Room", "Stairs": "Stair", "Railings": "Railing",
    "Columns": "Column", "Structural Columns": "Structural column", "Structural Framing": "Beam",
    "Furniture": "Furniture", "Casework": "Casework", "Plumbing Fixtures": "Plumbing fixture",
    "Text Notes": "Text note", "Dimensions": "Dimension", "Curtain Panels": "Curtain panel",
    "Curtain Wall Mullions": "Mullion", "Generic Models": "Generic model", "Grids": "Grid",
    "Levels": "Level", "Specialty Equipment": "Equipment", "Lighting Fixtures": "Light fitting",
    "Areas": "Area", "Topography": "Topography", "Parking": "Parking", "Planting": "Planting",
    "Site": "Site element", "Ramps": "Ramp", "Shaft Openings": "Shaft opening",
}


def diff_snapshots(old, new, ignore_params=None):
    """Return a list of change dicts, sorted by category then label.

    change = {
      "uid", "kind": "added"|"removed"|"modified", "cat", "label",
      "level": "primary"|"secondary",        # secondary = only derived values moved
      "fields": [[name, old, new], ...],      # what changed
      "move": "moved 600 mm east" | None,
      "sentence": "Door D-104 (...) moved 600 mm east.",
      "views": [view_uid, ...],               # where it shows (new for added/modified, old for removed)
      "sheets": [sheet_uid, ...]
    }
    """
    ignore = set(NOISE_PARAMS) | NOISE_KEYS
    if ignore_params:
        ignore.update(ignore_params)
    old, new = _align(old, new)
    names = {}
    names.update(old.get("pnames") or {})
    names.update(new.get("pnames") or {})
    ro = set(old.get("ro_params") or []) | set(new.get("ro_params") or [])
    oe = old.get("elements") or {}
    ne = new.get("elements") or {}

    vis_old = _visibility(old)
    vis_new = _visibility(new)

    changes = []
    for uid in ne:
        if uid not in oe:
            el = ne[uid]
            ch = _mk(uid, "added", el, "primary")
            ch["sentence"] = u"%s added." % _label(el)
            _place(ch, uid, vis_new, new)
            changes.append(ch)
    for uid in oe:
        if uid not in ne:
            el = oe[uid]
            ch = _mk(uid, "removed", el, "primary")
            ch["sentence"] = u"%s removed." % _label(el)
            _place(ch, uid, vis_old, old)
            changes.append(ch)
    for uid in ne:
        if uid not in oe:
            continue
        a, b = oe[uid], ne[uid]
        fields = []
        primary = False
        for key, title in (("fam", "Family"), ("type", "Type"), ("level", "Level")):
            if (a.get(key) or "") != (b.get(key) or ""):
                fields.append([title, a.get(key), b.get(key)])
                primary = True
        moved, vec, size = _loc_delta(a.get("loc"), b.get("loc"))
        minor = moved and size < MINOR_MM
        move_txt = None
        if moved and not minor:
            move_txt = describe_move(vec)
            if move_txt is None:
                la, lb = _curve_len(a.get("loc")), _curve_len(b.get("loc"))
                if la is not None and lb is not None and abs(la - lb) > MOVE_TOL:
                    move_txt = "length %s -> %s" % (fmt_mm(la), fmt_mm(lb))
                else:
                    move_txt = "reshaped"
            primary = True
        elif minor:
            move_txt = None
        pa, pb = a.get("p") or {}, b.get("p") or {}
        derived = []
        for name in sorted(set(pa) | set(pb)):
            if name in ignore:
                continue
            va, vb = pa.get(name), pb.get(name)
            if (va or "") == (vb or ""):
                continue
            shown = names.get(name, name)
            if _is_ro(ro, a, name):
                derived.append([shown, va, vb])
            else:
                fields.append([shown, va, vb])
                primary = True
        shape = _bb_changed(a.get("bb"), b.get("bb"))
        if not fields and not moved and not derived and not shape:
            continue
        level = "primary" if primary else "secondary"
        ch = _mk(uid, "modified", b, level)
        ch["fields"] = fields + derived
        ch["move"] = move_txt
        if moved or shape:
            ch["bb_old"] = a.get("bb")
        if minor and not primary:
            derived = [["Position", "", "shifted %s" % fmt_mm(size)]] + derived
        ch["sentence"] = _sentence(b, fields, derived, move_txt, shape and not moved)
        _place(ch, uid, vis_new, new)
        if not ch["views"]:
            _place(ch, uid, vis_old, old)
        changes.append(ch)

    _demote_nested(changes, oe, ne)
    changes.extend(_type_changes(old, new, ignore, vis_new, names))
    changes.extend(_sheet_changes(old, new))
    changes.extend(_schedule_changes(old, new))
    changes.sort(key=lambda c: (c["level"] != "primary", c["cat"], c["label"]))
    for i, c in enumerate(changes):
        c["n"] = i + 1
    return changes


def _is_ro(ro, el, name):
    """ro holds '<category id>|<key>' (1.2), 'Category|Param' (1.1) or bare names (1.0)."""
    if name in ALWAYS_EDITABLE:
        return False
    return (u"%s|%s" % (el.get("bic"), name)) in ro or (u"%s|%s" % (el.get("cat"), name)) in ro or name in ro


class FormatMismatch(ValueError):
    """The two snapshots were written by IssueLog versions that key parameters differently."""


def _align(old, new):
    """Both snapshots must key parameters the same way. Matching an old name-keyed snapshot to a new
    id-keyed one by display name is ambiguous (types often carry two parameters with the same name),
    so it is refused rather than guessed."""
    if ("pnames" in old) != ("pnames" in new):
        raise FormatMismatch("snapshot formats differ (schema %s vs %s)" % (old.get("schema"), new.get("schema")))
    return old, new


def _mk(uid, kind, el, level):
    return {"uid": uid, "kind": kind, "cat": el.get("cat") or "Element", "bic": el.get("bic"), "label": _label(el),
            "level": level, "fields": [], "move": None, "views": [], "sheets": [],
            "bb": el.get("bb"), "owner_view": el.get("view")}


def _sentence(el, fields, derived, move_txt, reshaped):
    bits = []
    if move_txt:
        bits.append(move_txt)
    for name, va, vb in fields:
        if name in ("Text", "x:Text"):
            bits.append(u'text changed from "%s" to "%s"' % (_short(va), _short(vb)))
        else:
            bits.append(u"%s %s -> %s" % (name.lower() if name in ("Type", "Family", "Level") else name,
                                         _show(va), _show(vb)))
    if not bits and reshaped:
        bits.append("shape changed")
    if not bits and derived:
        name, va, vb = derived[0]
        bits.append(u"%s %s -> %s (follows another change)" % (name, _show(va), _show(vb)))
    return u"%s: %s." % (_label(el), u"; ".join(bits))


def _show(v):
    if v is None or v == "":
        return u"(empty)"
    return _short(v)


def _short(v, n=60):
    v = u"%s" % v
    v = v.replace(u"\r", u" ").replace(u"\n", u" ")
    return v if len(v) <= n else v[:n - 1] + u"…"


def _visibility(snap):
    """uid -> list of view uids that show it (owner view first for view-specific elements)."""
    vis = {}
    for vuid, v in (snap.get("views") or {}).items():
        for uid in v.get("els") or []:
            vis.setdefault(uid, []).append(vuid)
    for uid, el in (snap.get("elements") or {}).items():
        ov = el.get("view")
        if ov:
            lst = vis.setdefault(uid, [])
            if ov not in lst:
                lst.insert(0, ov)
    return vis


def _view_sheets(snap):
    m = {}
    for suid, s in (snap.get("sheets") or {}).items():
        for v in s.get("views") or []:
            m.setdefault(v, []).append(suid)
    return m


def _place(ch, uid, vis, snap):
    vs = vis.get(uid) or []
    vsheets = _view_sheets(snap)
    ch["views"] = [v for v in vs if v in vsheets]
    sh = []
    for v in ch["views"]:
        for s in vsheets.get(v, []):
            if s not in sh:
                sh.append(s)
    ch["sheets"] = sh


def _demote_nested(changes, oe, ne):
    """A muntin removed together with its window is part of the window's removal, not a change of its own."""
    for kind, els in (("removed", oe), ("added", ne)):
        group = dict((c["uid"], c) for c in changes if c["kind"] == kind)
        legacy = not any("host" in e for e in els.values())
        hosts = [c for c in group.values() if (c.get("bic") in HOST_BICS) or c["cat"] in HOST_CATS]
        for c in group.values():
            el = els.get(c["uid"]) or {}
            parent = None
            h = el.get("host")
            if h and h in group:
                parent = group[h]
            elif legacy:  # snapshot without host data: "sits inside a removed door/window and is smaller"
                for hc in hosts:
                    if hc is not c and _inside(el.get("bb"), hc.get("bb"), 100.0) \
                            and _vol(el.get("bb")) < _vol(hc.get("bb")):
                        parent = hc
                        break
            if parent is not None and parent is not c:
                c["level"] = "secondary"
                c["sentence"] = u"%s %s with %s." % (c["label"], kind, parent["label"])


def _vol(bb):
    if not bb:
        return 0.0
    return max(bb[3] - bb[0], 0) * max(bb[4] - bb[1], 0) * max(bb[5] - bb[2], 0)


def _inside(bb, outer, pad):
    if not bb or not outer:
        return False
    return all(bb[i] >= outer[i] - pad for i in range(3)) and all(bb[i] <= outer[i] + pad for i in range(3, 6))


def _type_changes(old, new, ignore, vis_new, names=None):
    """Edits to a type (e.g. door type width) change every instance: one change, clouded on each instance."""
    out = []
    to, tn = old.get("types") or {}, new.get("types") or {}
    inst = {}
    for uid, el in (new.get("elements") or {}).items():
        if el.get("tid"):
            inst.setdefault(el["tid"], []).append(uid)
    vsheets = _view_sheets(new)
    for tuid, t in tn.items():
        if tuid not in to:
            continue
        pa, pb = to[tuid].get("p") or {}, t.get("p") or {}
        fields = []
        for name in sorted(set(pa) | set(pb)):
            if name in ignore or name in ("Type Name", "Family Name"):
                continue
            if (pa.get(name) or "") != (pb.get(name) or ""):
                fields.append([(names or {}).get(name, name), pa.get(name), pb.get(name)])
        if not fields:
            continue
        users = inst.get(tuid, [])
        cat = t.get("cat") or "Element"
        lab = u"%s type %s" % (SINGULAR.get(cat, cat), (u"%s: %s" % (t.get("fam"), t.get("name"))) if t.get("fam") else t.get("name"))
        ch = {"uid": tuid, "kind": "modified", "cat": cat, "label": lab, "level": "primary",
              "fields": fields, "move": None, "views": [], "sheets": [], "bb": None, "owner_view": None,
              "instances": users}
        ch["sentence"] = u"%s: %s (%d placed)." % (lab, u"; ".join(
            u"%s %s -> %s" % (n, _show(a), _show(b)) for n, a, b in fields), len(users))
        views = []
        view_bbs = {}
        ne = new.get("elements") or {}
        for u in users:
            for v in vis_new.get(u, []):
                if v in vsheets:
                    if v not in views:
                        views.append(v)
                    if ne.get(u, {}).get("bb"):
                        view_bbs.setdefault(v, []).append(ne[u]["bb"])
        ch["views"] = views
        ch["view_bbs"] = view_bbs
        sh = []
        for v in views:
            for s_ in vsheets.get(v, []):
                if s_ not in sh:
                    sh.append(s_)
        ch["sheets"] = sh
        out.append(ch)
    return out


def _schedule_changes(old, new):
    """Schedules placed on sheets (sheet index, door schedule...): rows that appeared or went away."""
    out = []
    so, sn = old.get("schedules") or {}, new.get("schedules") or {}
    where = {}
    for suid, s in (new.get("sheets") or {}).items():
        for sc, bb in (s.get("schedules") or {}).items():
            where.setdefault(sc, []).append((suid, bb))
    for uid, sc in sn.items():
        if uid not in so:
            continue
        ra, rb = list(so[uid].get("rows") or []), list(sn[uid].get("rows") or [])
        gone = _multiset_minus(ra, rb)
        came = _multiset_minus(rb, ra)
        if not gone and not came:
            continue
        bits = []
        for i in range(max(len(gone), len(came))):
            if i < len(gone) and i < len(came):
                bits.append(u'"%s" -> "%s"' % (_short(gone[i], 70), _short(came[i], 70)))
            elif i < len(came):
                bits.append(u'row added "%s"' % _short(came[i], 70))
            else:
                bits.append(u'row removed "%s"' % _short(gone[i], 70))
        more = u"" if len(bits) <= 3 else u" (+%d more)" % (len(bits) - 3)
        places = where.get(uid, [])
        out.append({"uid": uid, "kind": "modified", "cat": "Schedules", "label": u'Schedule "%s"' % sc.get("name"),
                    "level": "primary", "fields": [], "move": None, "bb": None, "owner_view": None,
                    "views": [p[0] for p in places], "sheets": [p[0] for p in places],
                    "view_bbs": dict((p[0], [p[1]]) for p in places if p[1]),
                    "sentence": u'Schedule "%s": %s%s.' % (sc.get("name"), u"; ".join(bits[:3]), more)})
    return out


def _multiset_minus(a, b):
    """Items of a not matched by an equal item of b (order kept, duplicates counted)."""
    left = {}
    for x in b:
        left[x] = left.get(x, 0) + 1
    out = []
    for x in a:
        if left.get(x, 0) > 0:
            left[x] -= 1
        else:
            out.append(x)
    return out


def _sheet_changes(old, new):
    out = []
    so, sn = old.get("sheets") or {}, new.get("sheets") or {}
    vo, vn = old.get("views") or {}, new.get("views") or {}
    for suid, s in sn.items():
        if suid not in so:
            out.append(_sheet_ch(suid, s, "added", u"Sheet %s %s added." % (s.get("num"), s.get("name"))))
            continue
        a = so[suid]
        bits = []
        if a.get("num") != s.get("num"):
            bits.append(u"number %s -> %s" % (a.get("num"), s.get("num")))
        if a.get("name") != s.get("name"):
            bits.append(u'name "%s" -> "%s"' % (a.get("name"), s.get("name")))
        added = [vn.get(v, {}).get("name", v) for v in s.get("views", []) if v not in a.get("views", [])]
        gone = [vo.get(v, {}).get("name", v) for v in a.get("views", []) if v not in s.get("views", [])]
        if added:
            bits.append(u"view placed: %s" % u", ".join(added))
        if gone:
            bits.append(u"view taken off: %s" % u", ".join(gone))
        if bits:
            out.append(_sheet_ch(suid, s, "modified", u"Sheet %s: %s." % (s.get("num"), u"; ".join(bits))))
    for suid, s in so.items():
        if suid not in sn:
            out.append(_sheet_ch(suid, s, "removed", u"Sheet %s %s removed." % (s.get("num"), s.get("name"))))
    return out


def _sheet_ch(suid, s, kind, sentence):
    return {"uid": suid, "kind": kind, "cat": "Sheets", "label": u"Sheet %s" % s.get("num"),
            "level": "primary", "fields": [], "move": None, "views": [], "sheets": [suid],
            "bb": None, "owner_view": None, "sentence": sentence}


# ------------------------------------------------------------------ grouping and reports

def by_sheet(changes, old, new, include_secondary=False):
    """[(sheet_num, sheet_name, [changes])...] sorted by sheet number; last group = not on any sheet."""
    sheets = {}
    sheets.update(old.get("sheets") or {})
    sheets.update(new.get("sheets") or {})
    groups = {}
    loose = []
    for c in changes:
        if c["level"] != "primary" and not include_secondary:
            continue
        if not c["sheets"]:
            loose.append(c)
        for s in c["sheets"]:
            groups.setdefault(s, []).append(c)
    out = []
    for suid, lst in groups.items():
        s = sheets.get(suid, {})
        out.append((s.get("num") or "?", s.get("name") or "", lst))
    out.sort(key=lambda g: _natural(g[0]))
    if loose:
        out.append(("-", "Not shown on any sheet", loose))
    return out


def _natural(s):
    import re
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s or "")]


def summary(changes):
    prim = [c for c in changes if c["level"] == "primary"]
    sec = [c for c in changes if c["level"] != "primary"]
    on_sheets = [c for c in prim if c["sheets"]]
    return {"primary": len(prim), "secondary": len(sec), "on_sheets": len(on_sheets),
            "added": len([c for c in prim if c["kind"] == "added"]),
            "removed": len([c for c in prim if c["kind"] == "removed"]),
            "modified": len([c for c in prim if c["kind"] == "modified"])}


def write_markdown(changes, old, new, path, title=None):
    lines = []
    lines.append(u"# %s" % (title or u"Change log"))
    lines.append(u"")
    lines.append(u"%s: %s  →  %s" % (new.get("model", ""), old.get("label") or old.get("taken"),
                                          new.get("label") or new.get("taken")))
    sm = summary(changes)
    lines.append(u"")
    lines.append(u"%d changes (%d added, %d removed, %d modified); %d follow-on value changes listed at the end."
                 % (sm["primary"], sm["added"], sm["removed"], sm["modified"], sm["secondary"]))
    for num, name, lst in by_sheet(changes, old, new):
        lines.append(u"")
        lines.append(u"## %s  %s" % (num, name))
        for c in lst:
            lines.append(u"- [%d] %s" % (c["n"], c["sentence"]))
    sec = [c for c in changes if c["level"] != "primary"]
    if sec:
        lines.append(u"")
        lines.append(u"## Follow-on changes (values that moved because of the changes above)")
        for c in sec:
            lines.append(u"- [%d] %s" % (c["n"], c["sentence"]))
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"\n".join(lines) + u"\n")
    return path


def write_csv(changes, old, new, path):
    import csv
    sheets = {}
    sheets.update(old.get("sheets") or {})
    sheets.update(new.get("sheets") or {})
    rows = [["No", "Sheet", "Sheet name", "Change", "Category", "Element", "Description", "Level", "Element UniqueId"]]
    for c in changes:
        tgt = c["sheets"] or [None]
        for s in tgt:
            sh = sheets.get(s, {}) if s else {}
            rows.append([c["n"], sh.get("num", ""), sh.get("name", ""), c["kind"], c["cat"], c["label"],
                         c["sentence"], c["level"], c["uid"]])
    try:  # py3
        f = io.open(path, "w", encoding="utf-8-sig", newline="")
        w = csv.writer(f)
        for r in rows:
            w.writerow([u"%s" % x for x in r])
        f.close()
    except TypeError:  # py2 csv wants bytes
        with open(path, "wb") as f:
            f.write(b"\xef\xbb\xbf")
            w = csv.writer(f)
            for r in rows:
                w.writerow([(u"%s" % x).encode("utf-8") for x in r])
    return path


_HTML_HEAD = u"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>%s</title>
<style>
body{font-family:Segoe UI,Arial,sans-serif;margin:32px;color:#222;max-width:1000px}
h1{font-size:22px;margin:0 0 4px} .sub{color:#666;margin-bottom:18px}
h2{font-size:16px;margin:26px 0 6px;border-bottom:1px solid #ccc;padding-bottom:3px}
table{border-collapse:collapse;width:100%%} td{padding:4px 6px;border-bottom:1px solid #eee;vertical-align:top}
td.n{width:38px;color:#c0392b;font-weight:600} td.k{width:80px;color:#666}
.kpi{display:inline-block;margin-right:18px;font-size:14px} .kpi b{font-size:20px;display:block}
</style></head><body>"""


def write_html(changes, old, new, path, title=None):
    def esc(s):
        return (u"%s" % s).replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;")
    sm = summary(changes)
    out = [_HTML_HEAD % esc(title or u"Change log")]
    out.append(u"<h1>%s</h1>" % esc(title or u"Change log"))
    out.append(u'<div class="sub">%s &middot; %s &rarr; %s</div>' % (
        esc(new.get("model", "")), esc(old.get("label") or old.get("taken")), esc(new.get("label") or new.get("taken"))))
    for k, lab in (("primary", "changes"), ("on_sheets", "on sheets"), ("added", "added"),
                   ("removed", "removed"), ("modified", "modified")):
        out.append(u'<span class="kpi"><b>%d</b>%s</span>' % (sm[k], lab))
    for num, name, lst in by_sheet(changes, old, new):
        out.append(u"<h2>%s &nbsp; %s</h2><table>" % (esc(num), esc(name)))
        for c in lst:
            out.append(u'<tr><td class="n">%d</td><td class="k">%s</td><td>%s</td></tr>'
                       % (c["n"], esc(c["kind"]), esc(c["sentence"])))
        out.append(u"</table>")
    sec = [c for c in changes if c["level"] != "primary"]
    if sec:
        out.append(u"<h2>Follow-on changes</h2><table>")
        for c in sec:
            out.append(u'<tr><td class="n">%d</td><td class="k">%s</td><td>%s</td></tr>'
                       % (c["n"], esc(c["kind"]), esc(c["sentence"])))
        out.append(u"</table>")
    out.append(u"</body></html>")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(u"\n".join(out))
    return path


# ------------------------------------------------------------------ clouds (pure maths)

def rect_union(rects, gap):
    """Merge 2D rectangles [x0,y0,x1,y1] that overlap or sit within `gap` of each other."""
    rs = [list(r) for r in rects]
    changed = True
    while changed:
        changed = False
        out = []
        while rs:
            a = rs.pop()
            i = 0
            while i < len(rs):
                b = rs[i]
                if a[0] - gap <= b[2] and b[0] - gap <= a[2] and a[1] - gap <= b[3] and b[1] - gap <= a[3]:
                    a = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    rs.pop(i)
                    changed = True
                else:
                    i += 1
            out.append(a)
        rs = out
    return rs


def shared_share(old, new):
    """Share of the old snapshot's elements that still exist in the new one (0..1)."""
    oe = old.get("elements") or {}
    if not oe:
        return 1.0
    ne = new.get("elements") or {}
    return sum(1 for u in oe if u in ne) / float(len(oe))


def evaluate(changes, truth_uids, primary_only=True):
    """Recall / precision of the change list against the uids edited on purpose."""
    found = set(c["uid"] for c in changes if (c["level"] == "primary" or not primary_only))
    truth = set(truth_uids)
    hit = found & truth
    recall = len(hit) / float(len(truth)) if truth else 1.0
    precision = len(hit) / float(len(found)) if found else 1.0
    return {"truth": len(truth), "found": len(found), "hit": len(hit), "missed": sorted(truth - found),
            "extra": len(found - truth), "recall": recall, "precision": precision}
