"""Step 1 of the crew: a neutral head and body from the engine's own MetaHuman Creator
(no download, no sign-in); build_crew_heads.py shapes the four faces from it.
Needs the full editor (not a commandlet) and a GPU; Tools/Editor/build_crew.ps1 runs all the steps.
  UnrealEditor-Cmd.exe AstroVerse.uproject -ExecutePythonScript=<this> -EnablePlugins=MetaHumanCharacter -RenderOffscreen
Writes Saved/Crew/Person_Head.fbx, Body.fbx and Person_landmarks.json.
MetaHuman geometry must not be published as source, so everything made from it is git-ignored.
See CLAUDE.md "Crew".
"""
import json
import os
import traceback

import unreal

OUT = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()), "Crew").replace("\\", "/") + "/"
os.makedirs(OUT, exist_ok=True)

def export_fbx(mesh, name):
    t = unreal.AssetExportTask()
    t.object, t.filename, t.automated, t.prompt, t.replace_identical = mesh, OUT + name + ".fbx", True, False, True
    t.exporter = unreal.SkeletalMeshExporterFBX()
    t.options = unreal.FbxExportOption()
    t.options.level_of_detail = t.options.collision = t.options.export_morph_targets = False
    unreal.log("CREW %s %s" % (name, unreal.Exporter.run_asset_export_task(t)))


def person(name):
    folder = "/Game/_Crew/" + name  # never saved
    who = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MetaHumanCharacter, unreal.new_object(type=unreal.MetaHumanCharacterFactoryNew))
    mh = unreal.get_editor_subsystem(unreal.MetaHumanCharacterEditorSubsystem)
    if not mh.try_add_object_to_edit(who):
        raise RuntimeError("MetaHuman refused to edit " + name)
    body = mh.get_body_constraints(who)
    for c in body:
        want = {"Height": 176.0, "Fat": -1.0, "Muscularity": .4, "Masculine/Feminine": 0.0}.get(str(c.name))
        if want is not None:
            c.is_active, c.target_measurement = True, want
    mh.set_body_constraints(who, body)
    mh.commit_body_state(who)
    json.dump([[v.x, v.y, v.z] for v in mh.get_face_landmarks(who)], open(OUT + name + "_landmarks.json", "w"))
    p = unreal.MetaHumanGeometryExportParams()
    p.project_path, p.head_skeletal_mesh, p.body_skeletal_mesh, p.full_body_skeletal_mesh, p.overwrite_existing_assets = folder, True, False, True, True
    unreal.MetaHumanCharacterExportBlueprintLibrary.export_geometry(who, p)
    export_fbx(unreal.load_asset("%s/%s_Head" % (folder, name)), name + "_Head")
    export_fbx(unreal.load_asset("%s/%s_FullBody" % (folder, name)), "Body")
    mh.remove_object_to_edit(who)


try:
    person("Person")
    unreal.log("CREW done")
except Exception:
    unreal.log_error("CREW " + traceback.format_exc())
unreal.SystemLibrary.quit_editor()
