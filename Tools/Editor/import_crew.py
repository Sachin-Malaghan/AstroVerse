"""Imports the crew (people and pressure suits) into /Game/Crew. Run by setup_content.py (ASTRO_SETUP=crew).

  Saved/Crew/Out/Suit_{Launch,Eva}.glb  -> /Game/Crew/Suit_*/   skeletal mesh + Idle, Walk, Wave, Drift
  Saved/Crew/Out/<Name>.glb, T_Crew_*   -> /Game/Crew/<Name>/   head, skin and eye materials

The people are shaped from the engine's MetaHuman geometry, so /Game/Crew is git-ignored: each machine
builds its own with Tools/Editor/build_crew.ps1. See CLAUDE.md "Crew".
"""
import os
import unreal

CREW_SRC = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir()), "Saved", "Crew", "Out")
CREW = "/Game/Crew"
_EAL = unreal.EditorAssetLibrary
_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
_MEL = unreal.MaterialEditingLibrary
SPECIAL = {"Window": "/Game/Rendering/Materials/M_StationLight", "Glass": "/Game/Rendering/Materials/M_CrewGlass", "Visor": "/Game/Rendering/Materials/M_CrewVisor"}


def crew_import(files, dest):
    tasks = []
    for f in files:
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", os.path.join(CREW_SRC, f))
        task.set_editor_property("destination_path", dest)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", True)
        tasks.append(task)
    _TOOLS.import_asset_tasks(tasks)


def crew_assets(dest):
    return [_EAL.load_asset(p) for p in _EAL.list_assets(dest, recursive=True)]


def crew_rename(asset, target):
    path = asset.get_path_name().split(".")[0]
    if path != target:
        _EAL.rename_asset(path, target)
    return _EAL.load_asset(target)


def crew_slot(name, own):
    if "CREW_" in name:
        return own[name.split("CREW_")[1].split()[0]]
    look = name.split("HW_")[1].split()[0]
    return _EAL.load_asset(SPECIAL.get(look, "/Game/Vehicles/Hardware/MI_HW_" + look))


def import_suit(name):
    dest = CREW + "/Suit_" + name
    crew_import(["Suit_%s.glb" % name], dest)
    for a in crew_assets(dest):
        if isinstance(a, unreal.SkeletalMesh):
            a = crew_rename(a, "%s/SK_Suit_%s" % (dest, name))
            mats = a.get_editor_property("materials")
            out = []
            for m in mats:
                n = str(m.get_editor_property("material_slot_name")) + " " + (m.material_interface.get_name() if m.material_interface else "")
                m.set_editor_property("material_interface", crew_slot(n, {}))
                m.set_editor_property("material_slot_name", n.split("HW_")[1].split()[0])
                out.append(m)
            a.set_editor_property("materials", out)
            sub = unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem)
            # No generated LODs: they lost the suit's materials and saved no frame time.
            _EAL.save_loaded_asset(a)
            print("CREWIMPORT %s verts %s slots %s bounds %s" % (a.get_name(), sub.get_num_verts(a, 0) if sub else "?", len(out), a.get_bounds().box_extent))
        elif isinstance(a, unreal.AnimSequence):
            for act in ("Idle", "Walk", "Wave", "Drift"):
                if act.lower() in a.get_name().lower():
                    a = crew_rename(a, "%s/A_%s_%s" % (dest, name, act))
                    _EAL.save_loaded_asset(a)
                    print("CREWIMPORT", a.get_name(), a.get_play_length())
                    break


def import_person(name):
    dest = CREW + "/" + name
    crew_import([name + ".glb"] + ["T_Crew_%s_%s.png" % (name, s) for s in ("D", "N", "M", "Eye")], dest)
    tex = {s: _EAL.load_asset("%s/T_Crew_%s_%s" % (dest, name, s)) for s in ("D", "N", "M", "Eye")}
    for s, t in tex.items():
        t.set_editor_property("srgb", s in ("D", "Eye"))
        if s == "N":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            t.set_editor_property("flip_green_channel", True)
        elif s == "M":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        _EAL.save_loaded_asset(t)
    own = {"Hair": _EAL.load_asset("/Game/Rendering/Materials/M_CrewHair")}
    for kind, params in (("Skin", {"AlbedoTex": "D", "NormalTex": "N", "MaskTex": "M"}), ("Eye", {"AlbedoTex": "Eye"})):
        path = "%s/MI_%s_%s" % (dest, name, kind)
        mi = _EAL.load_asset(path) if _EAL.does_asset_exist(path) else _TOOLS.create_asset("MI_%s_%s" % (name, kind), dest, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        _MEL.set_material_instance_parent(mi, _EAL.load_asset("/Game/Rendering/Materials/M_Crew" + kind))
        for p, s in params.items():
            _MEL.set_material_instance_texture_parameter_value(mi, p, tex[s])
        _EAL.save_loaded_asset(mi)
        own[kind] = mi
    for a in crew_assets(dest):
        if isinstance(a, unreal.StaticMesh):
            a = crew_rename(a, "%s/SM_Head_%s" % (dest, name))
            for i, slot in enumerate(a.get_editor_property("static_materials")):
                a.set_material(i, crew_slot(str(slot.get_editor_property("material_slot_name")) + " " + (slot.material_interface.get_name() if slot.material_interface else ""), own))
            ns = a.get_editor_property("nanite_settings")
            ns.set_editor_property("enabled", False)
            a.set_editor_property("nanite_settings", ns)
            _EAL.save_loaded_asset(a)
            b = a.get_bounding_box()
            print("CREWIMPORT %s %d triangles z %.0f..%.0f y %.0f..%.0f" % (a.get_name(), a.get_num_triangles(0), b.min.z, b.max.z, b.min.y, b.max.y))


if os.path.isdir(CREW_SRC) and os.path.exists(os.path.join(CREW_SRC, "Suit_Eva.glb")):
    if _EAL.does_directory_exist(CREW):
        _EAL.delete_directory(CREW)
        unreal.SystemLibrary.collect_garbage()
    for _n in ("Launch", "Eva"):
        import_suit(_n)
    for _n in ("Commander", "Pilot", "Engineer", "Scientist"):
        import_person(_n)
    print("CREWIMPORT done")
else:
    unreal.log_warning("[import_crew] No crew built on this machine - run Tools/Editor/build_crew.ps1 (the app runs without them)")
