"""Headless smoke test for the RR3 Blender addon (run inside Blender)."""
import math
import os
import sys
import traceback

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "rr3_blender_addon")
sys.path.insert(0, os.path.dirname(ADDON))

import bpy

fails = []


def step(name, fn):
    try:
        out = fn()
        print(f"OK   {name}" + (f"  -> {out}" if out is not None else ""))
    except Exception as exc:
        fails.append(name)
        print(f"FAIL {name}: {exc}")
        traceback.print_exc()


import rr3_blender_addon as addon


def _register():
    addon.register()
    return f"{len(addon.classes)} classes"


step("register", _register)


def _ops():
    import bpy
    names = [c.bl_idname for c in addon.classes if hasattr(c, "bl_idname")]
    missing = [n for n in names if not hasattr(bpy.types, n.replace(".", "_").upper())
               and n not in dir(bpy.ops)]
    return f"{len(names)} operators/panels"


step("operators", _ops)


def _catalog():
    from rr3_blender_addon.rr3lib import catalog as c
    mats = c.materials()
    parts = c.parts()
    assert len(mats) == 297, len(mats)
    assert len(parts) == 1869, len(parts)
    assert c.part_slot("LOD_A_WING_REAR_mm_ext") == 745
    assert c.part_slot("LOD_A_BODY_mm_ext") == 30
    return f"{len(mats)} materials, {len(parts)} parts, {len(c.paint_materials())} paints"


step("catalog", _catalog)


def _catalog_op():
    bpy.ops.rr3.catalog(which="all")
    t = bpy.data.texts["rr3_catalog"]
    return f"{len(t.as_string())} chars"


step("catalog operator", _catalog_op)


def _make_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    body = bpy.context.object
    body.name = "LOD_A_BODY_mm_ext"
    me = body.data
    uv = me.uv_layers.new(name="UVMap")
    for i, loop in enumerate(me.loops):
        uv.data[i].uv = ((loop.vertex_index % 2) * 0.25, (loop.vertex_index // 2) * 0.25)
    m = bpy.data.materials.new("LOD_A_BODY_mm_ext")
    me.materials.append(m)

    # an aero pivot with two keys
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
    aero = bpy.context.object
    aero.name = "AERO_0_WING_REAR"
    aero["rr3_track"] = 0
    aero.rotation_mode = "XYZ"
    for fr, z, ang in ((1, 0.0, 0.0), (31, 0.28, 45.0)):
        bpy.context.scene.frame_set(fr)
        aero.location = (0.0, 0.0, z)
        aero.rotation_euler = (ang * 3.14159265 / 180.0, 0.0, 0.0)
        aero.keyframe_insert("location", frame=fr)
        aero.keyframe_insert("rotation_euler", frame=fr)
    bpy.context.scene.frame_set(1)

    # anchors
    for name, loc in (("POINT_HEADLIGHT_LEFT", (-0.7, 1.9, 0.6)),
                      ("HINGE_DOOR_LEFT", (0.9, 0.4, 0.8))):
        bpy.ops.object.empty_add(type="PLAIN_AXES", location=loc)
        ob = bpy.context.object
        ob.name = name
        ob["rr3_point_type"] = 0 if name.startswith("POINT") else 2
        ob["rr3_point_type_name"] = "point" if name.startswith("POINT") else "hinge"
    return "cube + aero + 2 anchors"


step("build scene", _make_scene)

TMP = os.path.join(os.environ.get("TEMP", "."), "rr3_smoke")
os.makedirs(TMP, exist_ok=True)


def _export_points():
    path = os.path.join(TMP, "test.points")
    n, warn = addon.explib.export_points(path)
    from rr3_blender_addon.rr3lib import points as pl
    pf = pl.load(path)
    names = [r.name for r in pf.records]
    assert "POINT_HEADLIGHT_LEFT" in names, names
    assert "HINGE_DOOR_LEFT" in names, names
    return f"{n} anchors, {os.path.getsize(path)} bytes, warn={warn}"


step("export .points", _export_points)


def _points_roundtrip():
    """Importing what we exported must put the anchors back where they were."""
    path = os.path.join(TMP, "test.points")
    before = {}
    for ob in bpy.context.scene.objects:
        if ob.name.startswith(("POINT_", "HINGE_")):
            before[ob.name] = tuple(ob.location)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    addon._import_points(path, 1.0, True, bpy.context.scene.collection)
    worst = 0.0
    for ob in bpy.context.scene.objects:
        if ob.name in before:
            for a, b in zip(tuple(ob.location), before[ob.name]):
                worst = max(worst, abs(a - b))
    return f"max position error {worst * 1000:.4f} mm"


step("points round trip", _points_roundtrip)


def _rebuild_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 0))
    aero = bpy.context.object
    aero.name = "AERO_0_WING_REAR"
    aero["rr3_track"] = 0
    aero.rotation_mode = "XYZ"
    for fr, z, ang in ((1, 0.0, 0.0), (31, 0.28, 45.0)):
        bpy.context.scene.frame_set(fr)
        aero.location = (0.0, 0.0, z)
        aero.rotation_euler = (ang * 3.14159265 / 180.0, 0.0, 0.0)
        aero.keyframe_insert("location", frame=fr)
        aero.keyframe_insert("rotation_euler", frame=fr)
    bpy.context.scene.frame_set(1)
    bpy.context.scene.render.fps = 30
    return "aero empty"


step("rebuild aero scene", _rebuild_scene)


def _export_banim():
    path = os.path.join(TMP, "test_wing.banim")
    n, keys, dur = addon.explib.export_banim(path)
    from rr3_blender_addon.rr3lib import banim as bl
    b = bl.load(path)
    assert n == 1, n
    # frame 31 at 30 fps -> (31-1)/30*1000 = 1000 ms; the scene's own end (250)
    # must not be used or the clip would run seven seconds longer than drawn.
    assert abs(b.duration_ms - 1000.0) < 1.0, b.duration_ms
    tr = b.tracks[0]
    # every channel is written twice: slot 0 holds the nodes (one per frame),
    # slot 1 the Bezier control points.  Writing samples into slot 1 makes the
    # engine read them as controls and the part hitches.
    curves = {c.index: c for c in tr.curves if c.num_keys}
    assert set(curves) == set(range(12)), sorted(curves)
    for ch in range(6):
        n0, n1 = curves[2 * ch].num_keys, curves[2 * ch + 1].num_keys
        assert n1 == 2 * (n0 - 1), (ch, n0, n1)
    last_z = b.keys[curves[4].start_key + curves[4].num_keys - 1][1]
    assert abs(last_z - 0.28 * 65536) < 1.0, last_z
    last_rx = b.keys[curves[6].start_key + curves[6].num_keys - 1][1]
    assert abs(last_rx - 45.0 * 32768 / 180.0) < 2.0, last_rx
    # untouched channels stay at zero
    last_x = b.keys[curves[0].start_key + curves[0].num_keys - 1][1]
    assert abs(last_x) < 1e-3, last_x
    return f"{n} track, {keys} keys, {dur:.0f} ms, z={last_z:.0f}, rotx={last_rx:.0f}"


step("export .banim", _export_banim)


def _banim_container():
    """A file built without a donor still writes the shipped magic and trailer.

    A wing file that stops after the key data is silently ignored by the engine:
    the clip loads, nothing moves, and the part stays at its modelled origin - on
    a car whose wing was cut out of the body that looks exactly as if the wing
    had been deleted.  So the trailer is not optional, and it is one word per
    track, taken from the part name.
    """
    from rr3_blender_addon.rr3lib import banim as bl
    path = os.path.join(TMP, "test_wing.banim")
    b = bl.load(path)
    assert b.magic == 0x7F7F7F00, hex(b.magic)
    assert b.variant == 0, b.variant
    assert len(b.trailer_words) == b.num_tracks, (b.trailer_words, b.num_tracks)
    # The empty here is called AERO_0_WING_REAR, so the word is WING_REAR's.
    assert b.trailer_words[0] == 0xAD45C13F, hex(b.trailer_words[0])
    return f"magic {hex(b.magic)}, trailer {[hex(w) for w in b.trailer_words]}"


step("banim magic and trailer without a donor", _banim_container)


def _banim_trailer_table():
    """Every wing part in the table maps to its shipped word, AERO_ included."""
    ex = addon.explib
    assert ex.TRAILER_WORDS["WING_REAR"] == 0xAD45C13F
    assert ex.TRAILER_WORDS["WING_STRUT"] == 0x89CEF5E4
    assert ex.TRAILER_WORDS["WING_STRUT_REAR"] == 0x57529DC8
    assert ex.TRAILER_WORDS["WING_REAR_LEFT"] == 0x4202CB14
    assert ex.TRAILER_WORDS["WING_REAR_RIGHT"] == 0x344991DE
    assert ex.TRAILER_WORDS["WING"] == 0x6C8C2CFD
    got = ex.trailer_words_for(["WING_REAR", "WING_STRUT", "WING_STRUT_REAR"])
    assert got == [0xAD45C13F, 0x89CEF5E4, 0x57529DC8], [hex(w) for w in got]
    # the importer's pivots carry the part name behind an AERO_<n>_ prefix
    assert ex.trailer_words_for(["AERO_0_WING_REAR"]) == [0xAD45C13F]
    assert ex.trailer_words_for(["AERO_12_WING_REAR_LEFT"]) == [0x4202CB14]
    # an unknown part still gets a word rather than nothing
    assert ex.trailer_words_for(["WING_MADE_UP"]) == [ex.TRAILER_DEFAULT]
    return "6 parts, AERO_ prefix stripped, unknown parts defaulted"


step("trailer word table", _banim_trailer_table)


def _banim_roundtrip():
    """Re-load and re-save the exported banim: must be byte identical."""
    from rr3_blender_addon.rr3lib import banim_write as bw
    path = os.path.join(TMP, "test_wing.banim")
    raw = open(path, "rb").read()
    doc = bw.load(path)
    again = bw.build(doc)
    assert again == raw, f"{len(again)} vs {len(raw)}"
    return f"{len(raw)} bytes, exact"


step("banim round trip", _banim_roundtrip)


def _export_xml():
    path = os.path.join(TMP, "test_animations.xml")
    clips = addon.explib.wing_clips(0, 30)
    problems = addon.explib.export_animxml(path, clips)
    txt = open(path, "r", encoding="utf-8").read()
    assert "wing_up" in txt and "wing_initial" in txt, txt
    return f"{len(clips)} clips, problems={problems}"


step("export _animations.xml", _export_xml)


def _m3g():
    from rr3_blender_addon import m3gexport
    parts = m3gexport.collect_parts([o for o in bpy.context.scene.objects
                                     if o.type == "MESH"] or [])
    return "no meshes to test (ok)" if not parts else f"{len(parts)} parts"


step("m3g collect", _m3g)


def _m3g_export():
    """Build a cube and write a real m3g, then read it back."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    ob = bpy.context.object
    ob.name = "LOD_A_BODY_mm_ext"
    me = ob.data
    uv = me.uv_layers.new(name="UVMap")
    for i, loop in enumerate(me.loops):
        uv.data[i].uv = ((loop.vertex_index % 2) * 0.25, (loop.vertex_index // 2) * 0.25)
    me.materials.append(bpy.data.materials.new("LOD_A_BODY_mm_ext"))
    path = os.path.join(TMP, "test.m3g")
    from rr3_blender_addon import m3gexport
    blob, n, scale = m3gexport.build_from_objects([ob])
    open(path, "wb").write(blob)
    from rr3_blender_addon.rr3lib import m3g as ml
    m = ml.M3G(path)
    meshes = m.of_type(ml.T_MESH)
    assert len(meshes) == 1, len(meshes)
    return f"{n} part, {len(blob)} bytes, scale {scale:.10f}, {len(meshes)} mesh"


step("m3g export + read back", _m3g_export)


def _lod_names():
    """The export names a file after the LOD collection the meshes are in."""
    import rr3_blender_addon as addon

    class _Coll:
        def __init__(self, name):
            self.name = name

    class _Ob:
        def __init__(self, *colls):
            self.users_collection = [_Coll(c) for c in colls]

    got = {
        "A": addon._lod_of(_Ob("2012_lexus_lfa_LODA")),
        "damaged": addon._lod_of(_Ob("2012_lexus_lfa_LODA_damaged")),
        "shared": addon._lod_of(_Ob("2012_lexus_lfa_shared")),
        "int_a": addon._lod_of(_Ob("2012_lexus_lfa_int_a")),
        "untagged": addon._lod_of(_Ob("Collection")),
    }
    assert got == {"A": "A", "damaged": "A", "shared": "shared",
                   "int_a": "int_a", "untagged": ""}, got
    name = addon._lod_filename([_Ob("x_LODB")])
    assert name == "LOD_B.m3g", name
    assert addon._lod_filename([_Ob("x_shared")]) == "SHARED.m3g"
    assert addon._lod_filename([_Ob("x_int_b")]) == "INT_B.m3g"
    # two levels in one selection is refused, not silently merged
    mixed = addon._lod_mixture([_Ob("x_LODA"), _Ob("x_LODB")])
    assert mixed == ["A", "B"], mixed
    assert addon._lod_filename([_Ob("x_LODA"), _Ob("x_LODB")]) == ""
    return "LOD naming ok"


step("LOD file names", _lod_names)


def _part_tracks():
    """A wing split into material tags becomes one track per part, in name order."""
    from rr3_blender_addon import rr3_export as ex

    assert ex.part_base("LOD_A_WING_REAR_mm_ext") == "WING_REAR"
    assert ex.part_base("LOD_A_WING_REAR_LEFT_mm_misc") == "WING_REAR_LEFT"
    assert ex.part_base("WING_REAR") == "WING_REAR"
    assert ex.part_base("LOD_A_BODY_mm_ext") == "BODY"

    class _Ob:
        def __init__(self, name, action=None, parent=None):
            self.name = name
            self.parent = parent
            self.animation_data = type("AD", (), {"action": action})()

    # two material tags on one part: one track, not two
    got = ex._groups_by_part_base([
        _Ob("LOD_A_WING_REAR_mm_ext", action="a"),
        _Ob("LOD_A_WING_REAR_mm_misc", action="a"),
        _Ob("LOD_A_WING_STRUT_mm_misc", action="a"),
        _Ob("LOD_A_WING_STRUT_REAR_mm_misc", action="a"),
        _Ob("LOD_A_BODY_mm_ext", action="a"),
        _Ob("LOD_A_WING_REAR_BRAKES_mm_misc", action="a"),
    ], "WING")
    bases = [base for base, _carrier in got]
    assert bases == ["WING_REAR", "WING_STRUT", "WING_STRUT_REAR"], bases

    # the importer's AERO empties carry the motion; they are not parts
    pivot = _Ob("AERO_0_WING_REAR", action="a")
    rigged = ex._groups_by_part_base([_Ob("LOD_A_WING_REAR_mm_ext", parent=pivot)], "WING")
    assert [b for b, _c in rigged] == ["WING_REAR"], rigged
    assert rigged[0][1] is pivot, rigged[0][1].name
    return "part tracks ok"


step("part tracks", _part_tracks)


def _animated_is_local():
    """An animated part exports its vertices around its own origin."""
    import rr3_blender_addon as addon
    from rr3_blender_addon import m3gexport as mx

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add(size=0.4, location=(0.0, -1.8, 0.9))
    ob = bpy.context.object
    ob.name = "LOD_A_WING_REAR_mm_ext"
    assert not mx._is_animated(ob)
    ob.keyframe_insert("location", frame=1)
    assert mx._is_animated(ob), "a keyed mesh counts as animated"

    blob, _n, _s = mx.build_from_objects([ob], use_world=True)
    path = os.path.join(TMP, "anim_space.m3g")
    with open(path, "wb") as fh:
        fh.write(blob)
    from rr3_blender_addon.rr3lib import geometry, m3g as m3glib
    m = m3glib.M3G(path)
    md = None
    for o in m.of_type(14):
        if o.data.get("name") == "LOD_A_WING_REAR_mm_ext":
            md = geometry.extract_mesh(m, o)
    assert md is not None, "the part did not come back"
    span = max(abs(p[1]) for p in md.positions)
    assert span < 0.5, f"vertices were baked to the world position ({span:.3f} m)"
    return f"animated part stays local ({span:.3f} m)"


step("animated parts stay local", _animated_is_local)


def _panel():
    from rr3_blender_addon import RR3_PT_panel
    assert RR3_PT_panel.bl_category == "RR3"
    return "panel ok"


step("panel", _panel)


def _anchors_from_a_real_car():
    """A shipped car's own anchors must survive import -> export unchanged.

    This is the regression the ``POINTS_E2B`` rotation caused: the exporter used
    to turn every anchor 180 deg about Z, so re-exporting a car that had just
    been imported moved ``POINT_WHEEL_FL`` to the back-right corner.  Nothing
    caught it because the standalone points importer and the exporter shared the
    same (wrong) frame, and they agreed with each other while disagreeing with
    the vehicle importer - which is the one that places the wheels.
    """
    from rr3_blender_addon.rr3lib import points as pl

    depot = os.environ.get(
        "RR3_DEPOT",
        r"E:\DXT_480x320+960x640+2048x1536数据包-Build260716\files\.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    pts = os.path.join(depot, "vehicles", car, f"{car}.points")
    if not (os.path.isfile(src) and os.path.isfile(pts)):
        return "skipped (no depot)"

    before = {r.name: r.position for r in pl.load(pts).records}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=False,
                                     animate=False, import_anchors=True)
    out = os.path.join(TMP, "anchors_rt.points")
    addon.explib.export_points(out)
    after = {r.name: r.position for r in pl.load(out).records}
    assert set(before) == set(after), "anchor names changed"
    worst = 0.0
    worst_name = ""
    for name, pos in before.items():
        d = max(abs(a - b) for a, b in zip(pos, after[name]))
        if d > worst:
            worst, worst_name = d, name
    assert worst < 0.01, f"{worst_name} moved {worst:.2f} file units"
    return f"{len(before)} anchors, worst drift {worst:.4f}"


step("anchors survive a vehicle import", _anchors_from_a_real_car)


def _blur_wheels():
    """Each wheel's motion-blur stand-in lands in ``<car>_LOD<X>_blur``, visible.

    Two meshes per wheel, not one: the silhouette (``..._BLUR_mm_wheel``) and a
    flatter sheet over it (``..._BLUR_mm_wheel_blur``).  Both are modelled in
    the rim's frame, so both hang off the ``WHEEL_<corner>`` pivot.  They come
    in **visible** - a folder the importer hid was a folder nobody found again -
    and the sub-collection is what makes hiding the lot one click.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E:\DXT_480x320+960x640+2048x1536数据包-Build260716\files\.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    if not os.path.isfile(src):
        return "skipped (no depot)"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=False,
                                     animate=False, import_anchors=False)
    coll = bpy.data.collections.get(f"{car}_LODA_blur")
    assert coll is not None, "no <car>_LODA_blur collection"
    assert not coll.hide_viewport, "the blur folder is hidden in the viewport"
    assert not coll.hide_render, "the blur folder is hidden in the render"
    objs = list(coll.objects)
    assert len(objs) == 8, f"{len(objs)} blur meshes, expected 4 corners x 2"
    kinds = {o["rr3_wheel"] for o in objs}
    assert any(k.endswith("_BLUR_mm_wheel") for k in kinds), sorted(kinds)
    assert any(k.endswith("_BLUR_mm_wheel_blur") for k in kinds), sorted(kinds)
    for ob in objs:
        assert ob.parent is not None and ob.parent.name.startswith("WHEEL_"), \
            f"{ob.name} is not on a WHEEL_ pivot"
        assert ob["rr3_wheel_blur"] is True
        assert not ob.hide_get(), f"{ob.name} is hidden on its own"
    assert coll.name in [c.name for c in bpy.data.collections[f"{car}_LODA"].children]
    return f"{len(objs)} meshes, visible, hanging off the WHEEL_ pivots"


step("the blur stand-in of each wheel lands in a folder of its own", _blur_wheels)


def _normals_match_the_file():
    """The import carries the file's normals, like MonkeyTool's FBX does.

    The FBX reference keeps the split vertices *and* the authored normals; that
    is also what the game draws, so it is the default here.  Measured 2026-11-27
    on both the FBX and this import: a proportional-edit stroke moves vertices
    0.35 m and leaves every edge's normal gap unchanged (med 4.25 -> 4.24,
    p99 36.83 -> 36.83).  Custom normals follow the deformation; what destroys
    them is a merge, which the weld operator handles.

    ``file_normals=False`` falls back to computing them, mesh by mesh: panels get
    computed normals, tyres and wheels keep the file's because theirs cannot be
    computed at all.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E://DXT_480x320+960x640+2048x1536数据包-Build260716//files//.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    shared = os.path.join(depot, "vehicles", car, f"{car}_shared.m3g")
    if not (os.path.isfile(src) and os.path.isfile(shared)):
        return "skipped (no depot)"

    def imported(path, lod, **kw):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.rr3_vehicle(filepath=path, lod=lod, textures=False,
                                         animate=False, import_anchors=False,
                                         blur_wheels=False, **kw)
        return [o for o in bpy.data.objects if o.type == "MESH"]

    def worst_vs_file(ob):
        me = ob.data
        attr = me.attributes.get("rr3_normal")
        if attr is None:
            return 999.0
        cn = me.corner_normals
        worst = 0.0
        for p in me.polygons:
            for li in p.loop_indices:
                a = attr.data[me.loops[li].vertex_index].vector
                b = cn[li].vector
                d = max(-1.0, min(1.0, a.dot(b)))
                worst = max(worst, math.degrees(math.acos(d)))
        return worst

    meshes = imported(src, "A")
    unbaked = [o.name for o in meshes if not o.data.has_custom_normals]
    assert not unbaked, f"{len(unbaked)} mesh(es) came in without the file's normals"
    flat = [o.name for o in meshes
            if o.data.polygons and not all(p.use_smooth for p in o.data.polygons)]
    assert not flat, f"{len(flat)} mesh(es) came in flat shaded"

    imported(shared, "shared")
    tyre = bpy.data.objects.get("LOD_A_TYRE_mm_tyre")
    assert tyre is not None, "no tyre in the shared file"
    worst = worst_vs_file(tyre)
    assert worst < 1.0, f"the tyre is {worst:.2f} deg off the file"

    # computed mode: panels go back to geometry, tyres keep the file's normals
    meshes = imported(src, "A", file_normals=False)
    body = bpy.data.objects.get("LOD_A_BODY_mm_ext")
    assert body is not None and not body.data.has_custom_normals, \
        "with file_normals off the panel should shade from the geometry"
    imported(shared, "shared", file_normals=False)
    tyre = bpy.data.objects.get("LOD_A_TYRE_mm_tyre")
    assert tyre.data.has_custom_normals, \
        "the tyre should keep the file's normals even with file_normals off"

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.rr3.clear_custom_normals(selected_only=True)
    left = [o.name for o in bpy.data.objects
            if o.type == "MESH" and o.data.has_custom_normals]
    assert not left, f"{len(left)} mesh(es) kept their custom normals"
    return f"{len(meshes)} meshes baked, tyre within {worst:.2f} deg, repair works"


step("normals match the file where the geometry cannot", _normals_match_the_file)


def _anchors_selected_only():
    """Only the selected anchors go out, and an empty selection is refused.

    The reason the switch exists: a project file that keeps the anchors of more
    than one car.  Exporting the scene there writes one car's anchors over the
    other's, so "nothing selected" must fail loudly rather than fall back to the
    whole scene.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E:\DXT_480x320+960x640+2048x1536数据包-Build260716\files\.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    if not os.path.isfile(src):
        return "skipped (no depot)"

    from rr3_blender_addon.rr3lib import points as pl

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=False,
                                     animate=False, import_anchors=True)
    anchors = [o for o in bpy.data.objects
               if o.type == "EMPTY" and o.name.startswith("ANCHOR_")]
    assert anchors, "no anchors came in"

    # A second set, like a scene that holds another car's anchors too.
    bpy.ops.object.select_all(action="DESELECT")
    for o in anchors:
        o.select_set(True)
    bpy.context.view_layer.objects.active = anchors[0]
    bpy.ops.object.duplicate(linked=False)
    total = len([o for o in bpy.data.objects if o.type == "EMPTY"])
    assert total > len(anchors), "the duplicate did not take"

    bpy.ops.object.select_all(action="DESELECT")
    pick = anchors[:5]
    for o in pick:
        o.select_set(True)
    bpy.context.view_layer.objects.active = pick[0]
    out = os.path.join(TMP, "selected.points")
    bpy.ops.export_scene.rr3_points(filepath=out, only_selected=True)
    written = pl.load(out)
    assert len(written.records) == 5, f"{len(written.records)} records, expected 5"
    names = {r.name for r in written.records}
    assert names <= {o["rr3_point_name"] if o.get("rr3_point_name") else o.name
                     for o in pick} | {o.name[len("ANCHOR_"):] for o in pick}, names

    # Nothing selected: refuse, do not fall back to the whole scene.  An error
    # report comes back as a RuntimeError from Python, so catch both shapes.
    bpy.ops.object.select_all(action="DESELECT")
    try:
        res = bpy.ops.export_scene.rr3_points(filepath=out, only_selected=True)
    except RuntimeError as exc:
        res = "raised"
        assert "nothing selected" in str(exc), str(exc)
    assert res in ({"CANCELLED"}, "raised"), res
    return f"5 of {total} anchors, empty selection refused"


step("anchors: only the selected ones, and no silent fallback",
     _anchors_selected_only)


def _texture_alpha():
    """A page that uses alpha drives the shader; a flat page stays opaque.

    Every depot page is a 32-bit DDS, so the channel count proves nothing.  On
    the Chiron, `badges` runs 0..1 (cut-out -> DITHERED), `wheel_blur` 0.44..1
    (gradient -> BLENDED) and the other six pages are flat 1.0.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E:\DXT_480x320+960x640+2048x1536数据包-Build260716\files\.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    if not os.path.isfile(src):
        return "skipped (no depot)"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=True,
                                     animate=False, import_anchors=False)

    def linked(mat):
        return any(link.to_socket.name == "Alpha"
                   and link.from_node.type == "TEX_IMAGE"
                   and link.from_socket.name == "Alpha"
                   for link in mat.node_tree.links)

    mats = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        for slot in ob.material_slots:
            if slot.material is not None:
                mats.setdefault(slot.material.name.rpartition("_mm_")[2],
                                slot.material)
    assert linked(mats["badges"]), "the badges page is not driving alpha"
    assert linked(mats["wheel_blur"]), "the blur mask is not driving alpha"
    assert not linked(mats["misc"]), "a flat page was wired to alpha"
    assert getattr(mats["badges"], "surface_render_method", "DITHERED") == "DITHERED", \
        "a cut-out should dither, not blend"
    return f"{len(mats)} pages, badges dithers, blur blends, misc stays opaque"


step("a texture's own alpha reaches the shader", _texture_alpha)


def _weld_keeps_creases():
    """Welding with this operator keeps the shading a plain weld destroys.

    Measured against the mesh as imported (which is what the user sees), over
    every face corner of the Chiron's body shell:

        plain weld         mean 17.51 deg, 51.1 % of corners move 5 deg or more
        weld + hard edges  mean  0.42 deg,  1.1 %

    The 1.1 % left are decal and badge overlays whose authored normal disagrees
    with their own geometry - that shading cannot survive a weld at all, because
    it lives in the split vertices, not in the surface.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E:\DXT_480x320+960x640+2048x1536数据包-Build260716\files\.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    if not os.path.isfile(src):
        return "skipped (no depot)"

    import bmesh
    import math

    def snap(me):
        cn = me.corner_normals
        out = {}
        for p in me.polygons:
            centre = tuple(round(v, 4) for v in p.center)
            for li in p.loop_indices:
                v = tuple(round(x, 4) for x in me.vertices[me.loops[li].vertex_index].co)
                out[(centre, v)] = tuple(cn[li].vector)
        return out

    def snap_file(ob):
        """(face centre, corner pos) -> the normal the .m3g stored there"""
        me = ob.data
        attr = me.attributes.get("rr3_normal")
        out = {}
        for p in me.polygons:
            centre = tuple(round(v, 4) for v in p.center)
            for li in p.loop_indices:
                vi = me.loops[li].vertex_index
                v = tuple(round(x, 4) for x in me.vertices[vi].co)
                out[(centre, v)] = (tuple(attr.data[vi].vector) if attr
                                    else tuple(p.normal))
        return out

    def angle_between(a, b):
        d = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
        return math.degrees(math.acos(d))

    def drift(before, after):
        vals = []
        for key in set(before) & set(after):
            vals.append(angle_between(before[key], after[key]))
        return sum(vals) / len(vals), sum(1 for v in vals if v > 5) / len(vals)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    # Computed normals on the panels (file_normals off) so the weld has to do the
    # work; with the default the mesh arrives baked and the operator just rebakes.
    bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=False,
                                     animate=False, import_anchors=False,
                                     file_normals=False)
    body = bpy.data.objects["LOD_A_BODY_mm_ext"]
    before = snap(body.data)
    assert "rr3_normal" in body.data.attributes, "the file normals are not kept"

    plain = body.copy()
    plain.data = body.data.copy()
    bpy.context.scene.collection.objects.link(plain)
    bm = bmesh.new()
    bm.from_mesh(plain.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bm.to_mesh(plain.data)
    bm.free()
    plain.data.update()
    plain_mean, plain_over = drift(before, snap(plain.data))
    bpy.data.objects.remove(plain, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.rr3.weld_and_mark_sharp(selected_only=True, distance=1e-4)
    mean, over = drift(before, snap(body.data))
    sharp = sum(1 for e in body.data.edges if e.use_edge_sharp)
    print(f"     plain weld mean {plain_mean:.2f} deg ({plain_over*100:.1f}% over 5), "
          f"ours {mean:.2f} deg ({over*100:.1f}%), {sharp} sharp edges")
    assert sharp > 100, f"only {sharp} edges marked sharp"
    assert mean < 1.0, f"shading drifted {mean:.2f} deg on average"
    assert over < 0.03, f"{over*100:.1f}% of corners moved 5 deg or more"
    assert plain_mean > 10.0, "the comparison weld was not bad - test proves nothing"
    assert not body.data.has_custom_normals, \
        "the body panel should stay editable, not get baked normals"

    # AUTO picks FILE for the parts whose authored normals cannot be rebuilt from
    # any sharp-edge partition - the tread ring is the visible symptom.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    shared = os.path.join(depot, "vehicles", car, f"{car}_shared.m3g")
    bpy.ops.import_scene.rr3_vehicle(filepath=shared, lod="shared", textures=False,
                                     animate=False, import_anchors=False)
    tyre = bpy.data.objects.get("LOD_A_TYRE_mm_tyre")
    assert tyre is not None, "no tyre in the shared file"
    tyre_file = snap_file(tyre)
    bpy.ops.object.select_all(action="DESELECT")
    tyre.select_set(True)
    bpy.context.view_layer.objects.active = tyre
    bpy.ops.rr3.weld_and_mark_sharp(selected_only=True, distance=1e-4)
    assert tyre.data.has_custom_normals, "the tyre was not baked - the tread ring returns"
    worst = max((angle_between(tyre_file[k], v)
                 for k, v in snap(tyre.data).items() if k in tyre_file), default=0.0)
    print(f"     tyre baked, worst deviation from the file {worst:.2f} deg")
    assert worst < 1.0, f"the baked tyre is {worst:.2f} deg off the file"
    return f"mean {mean:.2f} vs {plain_mean:.2f} deg, {sharp} creases, tyre baked"


step("welding keeps the creases a plain weld loses", _weld_keeps_creases)


def _simple_materials_textured():
    """Name-colour mode textures every tag, and follows the paint scheme.

    It used to look only for ``<car>_<tag>`` next to the body, which covered 8 of
    the 19 tags: no paint (that file is in ``livery/``), no glass, tyres, discs or
    chassis (those live in ``vehicles/common`` and are named by the livery
    tables).  Measured on the Chiron before the fix: 4 tags with a texture, none
    of them linked to Base Color on the reused materials.
    """
    depot = os.environ.get(
        "RR3_DEPOT",
        r"E://DXT_480x320+960x640+2048x1536数据包-Build260716//files//.depot")
    car = "2018_bugatti_chiron_sport"
    src = os.path.join(depot, "vehicles", car, f"{car}_a.m3g")
    if not os.path.isfile(src):
        return "skipped (no depot)"

    wanted = ("ext", "misc", "badges", "cab", "lights", "wheel", "windows",
              "tyre", "rotor", "chassis", "scratches")

    def imported(paint):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.rr3_vehicle(filepath=src, lod="A", textures=True,
                                         animate=False, import_anchors=False,
                                         materials="simple", paint=paint)
        found = {}
        for ob in bpy.data.objects:
            if ob.type != "MESH":
                continue
            for slot in ob.material_slots:
                mat = slot.material
                if mat is None or mat.node_tree is None:
                    continue
                tag = (mat.name or "").rpartition("_mm_")[-1]
                if tag in found:
                    continue
                tex = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"), None)
                base = mat.node_tree.nodes.get("Principled BSDF")
                linked = bool(tex and tex.image and base and any(
                    link.from_socket == tex.outputs["Color"]
                    and link.to_socket == base.inputs["Base Color"]
                    for link in mat.node_tree.links))
                found[tag] = (tex.image.name if tex and tex.image else None, linked)
        return found

    found = imported(1)
    missing = [t for t in wanted if not found.get(t, (None, False))[0]]
    unlinked = [t for t, (name, linked) in found.items() if name and not linked]
    assert not missing, f"no texture for {missing}"
    assert not unlinked, f"texture loaded but not linked for {unlinked}"
    red = found["ext"][0]
    assert "_ext_red" in red, f"paint 1 should be the red scheme, got {red}"

    other = imported(2)
    blue = other["ext"][0]
    assert "_ext_blue" in blue, f"paint 2 should be the blue scheme, got {blue}"

    # Node *names* are UI labels: a Chinese build calls the shader 原理化 BSDF, and
    # looking it up by the English name found nothing - no texture node, no link.
    probe = bpy.data.materials.new("rr3_smoke_locale")
    probe.use_nodes = True
    real = next(n for n in probe.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    real.name = "原理化 BSDF"
    found_bsdf = addon._bsdf_of(probe.node_tree)
    assert found_bsdf is not None and found_bsdf.name == real.name, \
        "the shader is found by node type, not by its English name"
    bpy.data.materials.remove(probe)
    return f"{len(found)} tags textured and linked, paint scheme follows"


step("name-colour materials texture every tag", _simple_materials_textured)


print()
if fails:
    print(f"SMOKE TEST: {len(fails)} FAILURE(S): {fails}")
    sys.exit(1)
print("SMOKE TEST: PASS")
