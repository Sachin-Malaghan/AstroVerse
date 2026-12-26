"""Builds AstroVerse's generated editor content. Idempotent: safe to re-run.

Run headless from the repo root:
  "<Engine>\\Engine\\Binaries\\Win64\\UnrealEditor-Cmd.exe" "<repo>\\AstroVerse.uproject" ^
      -run=pythonscript -script="<repo>\\Tools\\Editor\\setup_content.py" -unattended -nosplash

Creates:
  /Game/Bodies/DataTables/DT_Planets, DT_Moons       (from the CSVs beside them; editor Reimport works)
  /Game/Rendering/DataTables/DT_Appearance
  /Game/Bodies/Textures/T_*                          (from SourceArt/Textures/SolarSystemScope)
  /Game/Meshes/SM_BodySphere                         (256x128 lat-long sphere, radius 50, LODs)
  /Game/Rendering/Materials/M_*                      (masters; HLSL lives in Tools/Editor/shaders)
  /Game/Rendering/Materials/Bodies/MI_*              (one per body)
  /Game/Maps/L_SolarSystem
  /Game/Vehicles/...                                 (import_vehicles.py: launch vehicles and their data tables)
See CLAUDE.md Phase 4 and Phase 6.
"""
import os
import unreal

PROJECT_DIR = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
PROJECT_CONTENT = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
SHADER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shaders")
TEXTURE_SOURCE = os.path.join(PROJECT_DIR, "SourceArt", "Textures", "SolarSystemScope")

ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary

MATERIALS = "/Game/Rendering/Materials"
BODY_MATERIALS = MATERIALS + "/Bodies"
TEXTURES = "/Game/Bodies/Textures"
WHITE = "/Engine/EngineResources/WhiteSquareTexture.WhiteSquareTexture"
BLACK = "/Engine/EngineResources/Black.Black"


def log(msg):
    unreal.log("[setup_content] " + msg)


# ----------------------------------------------------------------------------- data tables

def import_csv_table(csv_path, destination, name, struct_path):
    row_struct = unreal.load_object(None, struct_path)
    if row_struct is None:
        raise RuntimeError(struct_path + " not found - build the AstroVerseEditor target first.")
    factory = unreal.CSVImportFactory()
    settings = factory.get_editor_property("automated_import_settings")
    settings.set_editor_property("import_type", unreal.CSVImportType.ECSV_DATA_TABLE)
    settings.set_editor_property("import_row_struct", row_struct)
    factory.set_editor_property("automated_import_settings", settings)

    task = unreal.AssetImportTask()
    task.set_editor_property("filename", csv_path)
    task.set_editor_property("destination_path", destination)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("automated", True)
    task.set_editor_property("save", True)
    task.set_editor_property("factory", factory)
    ASSET_TOOLS.import_asset_tasks([task])
    log("Imported " + ", ".join(task.get_editor_property("imported_object_paths")))


def import_data_tables():
    for name in ("DT_Planets", "DT_Moons"):
        import_csv_table(os.path.join(PROJECT_CONTENT, "Bodies", "DataTables", name + ".csv"),
                         "/Game/Bodies/DataTables", name, "/Script/AstroBodies.AstroBodyDataRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "Bodies", "DataTables", "DT_Terrain.csv"),
                     "/Game/Bodies/DataTables", "DT_Terrain", "/Script/AstroBodies.AstroTerrainRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "Bodies", "DataTables", "DT_StarSystems.csv"),
                     "/Game/Bodies/DataTables", "DT_StarSystems", "/Script/AstroBodies.AstroStarSystemRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "Bodies", "DataTables", "DT_Exoplanets.csv"),
                     "/Game/Bodies/DataTables", "DT_Exoplanets", "/Script/AstroBodies.AstroExoplanetRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "Rendering", "DataTables", "DT_Appearance.csv"),
                     "/Game/Rendering/DataTables", "DT_Appearance", "/Script/AstroRendering.AstroBodyAppearanceRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "UI", "DataTables", "DT_Facts.csv"),
                     "/Game/UI/DataTables", "DT_Facts", "/Script/AstroUI.AstroBodyFactsRow")
    import_csv_table(os.path.join(PROJECT_CONTENT, "UI", "DataTables", "DT_Tour.csv"),
                     "/Game/UI/DataTables", "DT_Tour", "/Script/AstroUI.AstroTourStopRow")


# ----------------------------------------------------------------------------- textures

# file -> (asset name, sRGB, clamp)
TEXTURE_SET = {
    "8k_sun.jpg": ("T_Sun", True, False),
    "8k_mercury.jpg": ("T_Mercury", True, False),
    "4k_venus_atmosphere.jpg": ("T_VenusClouds", True, False),
    "8k_venus_surface.jpg": ("T_VenusSurface", True, False),
    "8k_earth_daymap.jpg": ("T_EarthDay", True, False),
    "8k_earth_nightmap.jpg": ("T_EarthNight", True, False),
    "8k_earth_clouds.jpg": ("T_EarthClouds", False, False),
    "8k_earth_normal_map.tif": ("T_EarthNormal", False, False),
    "8k_earth_specular_map.tif": ("T_EarthSpecular", False, False),
    "8k_moon.jpg": ("T_Moon", True, False),
    "8k_mars.jpg": ("T_Mars", True, False),
    "8k_jupiter.jpg": ("T_Jupiter", True, False),
    "8k_saturn.jpg": ("T_Saturn", True, False),
    "8k_saturn_ring_alpha.png": ("T_SaturnRings", True, True),
    "2k_uranus.jpg": ("T_Uranus", True, False),
    "2k_neptune.jpg": ("T_Neptune", True, False),
    "8k_stars_milky_way.jpg": ("T_MilkyWay", True, False),
}
# Exoplanet classes (Tools/Editor/build_exo_textures.py).
EXO_SOURCE = os.path.join("..", "Exo")
for _name, _srgb in (("Temperate_Day", True), ("Temperate_Ocean", False), ("Temperate_Clouds", False), ("Desert_Day", True),
                     ("Lava_Day", True), ("Lava_Night", True), ("Ice_Day", True), ("SubNeptune_Day", True),
                     ("ColdGiant_Day", True), ("WarmGiant_Day", True), ("HotGiant_Day", True)):
    TEXTURE_SET[os.path.join(EXO_SOURCE, "Exo_%s.png" % _name)] = ("T_Exo_" + _name, _srgb, False)


def import_textures():
    tasks = []
    for file_name, (asset_name, _, _) in TEXTURE_SET.items():
        source = os.path.join(TEXTURE_SOURCE, file_name)
        if not os.path.exists(source):
            unreal.log_warning("[setup_content] Missing texture source " + source)
            continue
        if EAL.does_asset_exist(TEXTURES + "/" + asset_name):
            continue  # import once; delete the asset to force a re-import
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", source)
        task.set_editor_property("destination_path", TEXTURES)
        task.set_editor_property("destination_name", asset_name)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        task.set_editor_property("save", False)
        tasks.append(task)
    if tasks:
        ASSET_TOOLS.import_asset_tasks(tasks)

    for file_name, (asset_name, srgb, clamp) in TEXTURE_SET.items():
        texture = unreal.load_asset(TEXTURES + "/" + asset_name)
        if texture is None:
            continue
        texture.set_editor_property("srgb", srgb)
        texture.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT)
        texture.set_editor_property("lod_group", unreal.TextureGroup.TEXTUREGROUP_WORLD)
        if clamp:
            texture.set_editor_property("address_x", unreal.TextureAddress.TA_CLAMP)
            texture.set_editor_property("address_y", unreal.TextureAddress.TA_CLAMP)
        EAL.save_loaded_asset(texture)
    log("Textures ready in " + TEXTURES)


def tex(name):
    return unreal.load_asset(TEXTURES + "/" + name)


# ----------------------------------------------------------------------------- mesh

def build_sphere_mesh():
    path = "/Game/Meshes/SM_BodySphere"
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    mesh = unreal.DynamicMesh()
    unreal.GeometryScript_Primitives.append_sphere_lat_long(
        mesh, unreal.GeometryScriptPrimitiveOptions(), unreal.Transform(), 50.0, 128, 256,
        unreal.GeometryScriptPrimitiveOriginMode.CENTER)
    options = unreal.GeometryScriptCreateNewStaticMeshAssetOptions()
    asset, outcome = unreal.GeometryScript_NewAssetUtils.create_new_static_mesh_asset_from_mesh(mesh, path, options)
    if asset is None:
        raise RuntimeError("Failed to create " + path)

    # Far bodies are a few pixels; drop to coarse LODs fast.
    sms = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem) or getattr(unreal, "EditorStaticMeshLibrary", None)
    reduction = unreal.EditorScriptingMeshReductionOptions()
    levels = []
    for percent, screen_size in ((1.0, 1.0), (0.25, 0.25), (0.06, 0.05)):
        level = unreal.EditorScriptingMeshReductionSettings()
        level.set_editor_property("percent_triangles", percent)
        level.set_editor_property("screen_size", screen_size)
        levels.append(level)
    reduction.set_editor_property("reduction_settings", levels)
    if sms is not None:
        sms.set_lods(asset, reduction)
    else:
        unreal.log_warning("[setup_content] No static mesh LOD API in this mode; SM_BodySphere has LOD0 only.")
    EAL.save_loaded_asset(asset)
    log("Built " + path)


# ----------------------------------------------------------------------------- material helpers

def fresh_asset(name, folder, asset_class, factory):
    path = folder + "/" + name
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    return ASSET_TOOLS.create_asset(name, folder, asset_class, factory)


def fresh_material(name):
    return fresh_asset(name, MATERIALS, unreal.Material, unreal.MaterialFactoryNew())


class Graph:
    """Small helper for building material graphs left-to-right."""

    def __init__(self, material):
        self.m = material
        self.y = 0

    def node(self, cls, x=-1200, **props):
        n = MEL.create_material_expression(self.m, cls, x, self.y)
        self.y += 110
        for key, value in props.items():
            n.set_editor_property(key, value)
        return n

    def scalar(self, name, value):
        return self.node(unreal.MaterialExpressionScalarParameter, parameter_name=name, default_value=value)

    def vector(self, name, rgba):
        return self.node(unreal.MaterialExpressionVectorParameter, parameter_name=name,
                         default_value=unreal.LinearColor(*rgba))

    def texture(self, name, default_path):
        return self.node(unreal.MaterialExpressionTextureObjectParameter, parameter_name=name,
                         texture=unreal.load_asset(default_path))

    def local_pos(self):
        return self.node(unreal.MaterialExpressionLocalPosition)

    def world_to_local_vector(self, source):
        t = self.node(unreal.MaterialExpressionTransform, x=-900,
                      transform_source_type=unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_WORLD,
                      transform_type=unreal.MaterialVectorCoordTransform.TRANSFORM_LOCAL)
        MEL.connect_material_expressions(source, "", t, "")
        return t

    def camera_local(self):
        cam = self.node(unreal.MaterialExpressionCameraPositionWS)
        t = self.node(unreal.MaterialExpressionTransformPosition, x=-900,
                      transform_source_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD,
                      transform_type=unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_LOCAL)
        MEL.connect_material_expressions(cam, "", t, "")
        return t

    def binary(self, cls, a, b=None, const_b=None):
        n = self.node(cls, x=-700)
        MEL.connect_material_expressions(a, "", n, "A")
        if b is not None:
            MEL.connect_material_expressions(b, "", n, "B")
        elif const_b is not None:
            n.set_editor_property("const_b", const_b)
        return n

    def mask(self, source, r, g, b, a):
        n = self.node(unreal.MaterialExpressionComponentMask, x=-150, r=r, g=g, b=b, a=a)
        MEL.connect_material_expressions(source, "", n, "")
        return n

    def custom(self, hlsl_file, inputs, output_type):
        with open(os.path.join(SHADER_DIR, hlsl_file), "r", encoding="utf-8") as f:
            code = f.read()
        n = self.node(unreal.MaterialExpressionCustom, x=-400)
        n.set_editor_property("code", code)
        n.set_editor_property("output_type", output_type)
        n.set_editor_property("description", hlsl_file)
        custom_inputs = []
        for name in inputs:
            ci = unreal.CustomInput()
            ci.set_editor_property("input_name", name)
            custom_inputs.append(ci)
        n.set_editor_property("inputs", custom_inputs)
        return n

    def wire(self, custom_node, mapping):
        for name, source in mapping.items():
            MEL.connect_material_expressions(source, "", custom_node, name)


def finish(material):
    MEL.recompile_material(material)
    EAL.save_loaded_asset(material)


# ----------------------------------------------------------------------------- master materials

def build_planet_surface():
    m = fresh_material("M_PlanetSurface")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    g = Graph(m)
    local = g.local_pos()
    sun_ws = g.vector("SunDirectionWS", (1, 0, 0, 0))
    view = g.binary(unreal.MaterialExpressionSubtract, g.camera_local(), local)
    inputs = {
        "LocalPos": local,
        "SunDirLocal": g.world_to_local_vector(sun_ws),
        "ViewDirLocal": view,
        "SunLux": g.scalar("SunLux", 128000.0),
        "StarColour": g.vector("StarColour", (1, 1, 1, 1)),
        "DayTex": g.texture("DayTex", WHITE),
        "NightTex": g.texture("NightTex", BLACK),
        "CloudTex": g.texture("CloudTex", BLACK),
        "SpecTex": g.texture("SpecTex", BLACK),
        "NormalTex": g.texture("NormalTex", WHITE),
        "Tint": g.vector("Tint", (1, 1, 1, 1)),
        "NightNits": g.scalar("NightNits", 0.0),
        "CloudAmount": g.scalar("CloudAmount", 0.0),
        "CloudOffsetU": g.scalar("CloudOffsetU", 0.0),
        "SpecAmount": g.scalar("SpecAmount", 0.0),
        "NormalAmount": g.scalar("NormalAmount", 0.0),
        "LunarMix": g.scalar("LunarMix", 0.0),
        "Terminator": g.scalar("Terminator", 0.0),
        "Procedural": g.scalar("Procedural", 0.0),
        "RingInner": g.scalar("RingInner", 0.0),
        "RingOuter": g.scalar("RingOuter", 0.0),
        "RingTex": g.texture("RingTex", BLACK),
        "LatScale": g.scalar("LatScale", 1.0),
    }
    c = g.custom("PlanetSurface.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    return m


def build_terrain_surface():
    """Lit close-range terrain: engine lighting + shadows near the camera (Phase 8)."""
    m = fresh_material("M_TerrainSurface")
    g = Graph(m)
    uv0 = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0)
    uv1 = g.mask(g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=1), True, False, False, False)
    direction = g.node(unreal.MaterialExpressionAppendVector, x=-900)
    MEL.connect_material_expressions(uv0, "", direction, "A")
    MEL.connect_material_expressions(uv1, "", direction, "B")
    inputs = {
        "Dir": direction,
        "LocalPos": g.local_pos(),
        "DayTex": g.texture("DayTex", WHITE),
        "SpecTex": g.texture("SpecTex", BLACK),
        "Tint": g.vector("Tint", (1, 1, 1, 1)),
        "Procedural": g.scalar("Procedural", 0.0),
        "SpecAmount": g.scalar("SpecAmount", 0.0),
        "LatScale": g.scalar("LatScale", 1.0),
    }
    c = g.custom("TerrainSurface.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    g.wire(c, inputs)
    MEL.connect_material_property(g.mask(c, True, True, True, False), "", unreal.MaterialProperty.MP_BASE_COLOR)
    ocean = g.mask(c, False, False, False, True)
    rough = g.node(unreal.MaterialExpressionLinearInterpolate, x=-150, const_a=0.9, const_b=0.12)
    MEL.connect_material_expressions(ocean, "", rough, "Alpha")
    MEL.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    spec = g.node(unreal.MaterialExpressionLinearInterpolate, x=-150, const_a=0.35, const_b=0.6)
    MEL.connect_material_expressions(ocean, "", spec, "Alpha")
    MEL.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    finish(m)
    return m


def build_atmosphere():
    m = fresh_material("M_AtmosphereShell")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ALPHA_COMPOSITE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    inputs = {
        "CamLocal": g.binary(unreal.MaterialExpressionDivide, g.camera_local(), const_b=50.0),
        "PixLocal": g.binary(unreal.MaterialExpressionDivide, g.local_pos(), const_b=50.0),
        "SunDirLocal": g.world_to_local_vector(g.vector("SunDirectionWS", (1, 0, 0, 0))),
        "SunLux": g.scalar("SunLux", 128000.0),
        "StarColour": g.vector("StarColour", (1, 1, 1, 1)),
        "GroundRadius": g.scalar("GroundRadius", 0.985),
        "RayleighBeta": g.vector("RayleighBeta", (37.5, 87.7, 214.0, 0)),
        "RayleighH": g.scalar("RayleighH", 0.00124),
        "MieBeta": g.scalar("MieBeta", 25.9),
        "MieH": g.scalar("MieH", 0.000185),
        "MieG": g.scalar("MieG", 0.8),
        "MieTint": g.vector("MieTint", (1, 1, 1, 1)),
        "CameraInside": g.scalar("CameraInside", 0.0),
        "FaceSign": g.node(unreal.MaterialExpressionTwoSidedSign),
    }
    c = g.custom("AtmosphereShell.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    g.wire(c, inputs)
    MEL.connect_material_property(g.mask(c, True, True, True, False), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(g.mask(c, False, False, False, True), "", unreal.MaterialProperty.MP_OPACITY)
    finish(m)
    return m


def build_rings():
    m = fresh_material("M_PlanetRings")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ALPHA_COMPOSITE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    local = g.local_pos()
    inputs = {
        "LocalPos": local,
        "SunDirLocal": g.world_to_local_vector(g.vector("SunDirectionWS", (1, 0, 0, 0))),
        "ViewDirLocal": g.binary(unreal.MaterialExpressionSubtract, g.camera_local(), local),
        "SunLux": g.scalar("SunLux", 1400.0),
        "RingInner": g.scalar("RingInner", 0.546),
        "PlanetRadius": g.scalar("PlanetRadius", 0.44),
        "PlanetPolar": g.scalar("PlanetPolar", 0.40),
        "RingTex": g.texture("RingTex", WHITE),
        "Brightness": g.scalar("Brightness", 1.0),
    }
    c = g.custom("PlanetRings.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    g.wire(c, inputs)
    rgb = g.mask(c, True, True, True, False)
    alpha = g.mask(c, False, False, False, True)
    # AlphaComposite expects premultiplied color.
    premultiplied = g.binary(unreal.MaterialExpressionMultiply, rgb, alpha)
    MEL.connect_material_property(premultiplied, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(alpha, "", unreal.MaterialProperty.MP_OPACITY)
    finish(m)
    return m


def build_sun_surface():
    m = fresh_material("M_SunSurface")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    g = Graph(m)
    local = g.local_pos()
    inputs = {
        "LocalPos": local,
        "ViewDirLocal": g.binary(unreal.MaterialExpressionSubtract, g.camera_local(), local),
        "SunTex": g.texture("SunTex", WHITE),
        "Luminance": g.scalar("Luminance", 2.0e8),
        "StarColour": g.vector("StarColour", (1, 1, 1, 1)),
        "Time": g.scalar("Time", 0.0),
        "ColorMix": g.scalar("ColorMix", 0.15),
        "Detail": g.scalar("Detail", 1.0),
    }
    c = g.custom("SunSurface.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    return m


def build_corona():
    m = fresh_material("M_SunCorona")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    inputs = {
        "LocalPos": g.local_pos(),
        "CoronaExtent": g.scalar("CoronaExtent", 6.0),
        "Luminance": g.scalar("Luminance", 4.0e4),
        "StarColour": g.vector("StarColour", (1, 1, 1, 1)),
        "Time": g.node(unreal.MaterialExpressionTime),
        "PointSigma": g.scalar("PointSigma", 0.0),
        "PointLuminance": g.scalar("PointLuminance", 0.0),
        "HaloLuminance": g.scalar("HaloLuminance", 0.0),
        "HaloWarmth": g.scalar("HaloWarmth", 0.0),
    }
    c = g.custom("SunCorona.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    return m


def build_star_field():
    m = fresh_material("M_StarField")
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_POST_PROCESS)
    location = getattr(unreal.BlendableLocation, "BL_SCENE_COLOR_BEFORE_BLOOM", None) \
        or getattr(unreal.BlendableLocation, "BL_BEFORE_BLOOM", None)
    if location is not None:
        m.set_editor_property("blendable_location", location)
    g = Graph(m)
    scene = g.node(unreal.MaterialExpressionSceneTexture,
                   scene_texture_id=unreal.SceneTextureId.PPI_POST_PROCESS_INPUT0)
    scene_rgb = g.node(unreal.MaterialExpressionComponentMask, x=-900, r=True, g=True, b=True, a=False)
    MEL.connect_material_expressions(scene, "Color", scene_rgb, "")
    view = g.binary(unreal.MaterialExpressionMultiply, g.node(unreal.MaterialExpressionCameraVectorWS), const_b=-1.0)
    inputs = {
        "ViewDirWS": view,
        "SceneColor": scene_rgb,
        "ScreenUV": g.mask(g.node(unreal.MaterialExpressionScreenPosition), True, True, False, False),
        "GalX": g.vector("GalX", (1, 0, 0, 0)),
        "GalY": g.vector("GalY", (0, 1, 0, 0)),
        "GalZ": g.vector("GalZ", (0, 0, 1, 0)),
        "StarTex": g.texture("StarTex", BLACK),
        "StarNits": g.scalar("StarNits", 1.0),
        "BandStrength": g.scalar("BandStrength", 0.0),
        "StarGain": g.scalar("StarGain", 1.0),
        "Beta": g.vector("Beta", (0, 0, 0, 0)),
    }
    c = g.custom("StarField.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    return m


def build_stars():
    """Catalogue stars (AAstroStarSkyActor): placed, aberrated and coloured per vertex."""
    m = fresh_material("M_Stars")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("use_translucency_vertex_fog", False)
    # After temporal AA: it treats moving 2 px points as noise and erases them.
    m.set_editor_property("translucency_pass", unreal.MaterialTranslucencyPass.MTP_AFTER_MOTION_BLUR)
    g = Graph(m)
    corner = g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0)
    shared = {
        "StarPc": g.local_pos(),
        "CamRelPos": g.node(unreal.MaterialExpressionWorldPosition,
                            world_position_shader_offset=unreal.WorldPositionIncludedOffsets.WPT_CAMERA_RELATIVE_NO_OFFSETS),
        "Corner": corner,
        "Props": g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=1),
        "ObserverPc": g.vector("ObserverPc", (0, 0, 0, 0)),
        "EclX": g.vector("EclX", (1, 0, 0, 0)),
        "EclY": g.vector("EclY", (0, 1, 0, 0)),
        "EclZ": g.vector("EclZ", (0, 0, 1, 0)),
        "Beta": g.vector("Beta", (0, 0, 0, 0)),
        "LimitMag": g.scalar("LimitMag", 6.5),
        "PixelAngle": g.scalar("PixelAngle", 0.0009),
        "HidePc": g.vector("HidePc", (0, 0, 0, 0)),
        "HideRadius": g.scalar("HideRadius", 0.0),
    }
    outputs = []
    for mode in (0.0, 1.0):
        inputs = dict(shared, Mode=g.node(unreal.MaterialExpressionConstant, r=mode))
        c = g.custom("StarPoint.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
        g.wire(c, inputs)
        outputs.append(c)
    MEL.connect_material_property(outputs[0], "", unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    # Brightness, temperature and size are per star: evaluate in the vertex shader and interpolate.
    star = g.node(unreal.MaterialExpressionVertexInterpolator, x=-300)
    MEL.connect_material_expressions(outputs[1], "", star, "")
    inputs = {
        "Corner": corner,
        "Star": star,
        "ScreenUV": g.mask(g.node(unreal.MaterialExpressionScreenPosition), True, True, False, False),
        "Depth": g.node(unreal.MaterialExpressionSceneDepth),
        "White": g.scalar("White", 1.0),
        "Saturation": g.scalar("Saturation", 1.6),
    }
    c = g.custom("StarGlow.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    log("Built star material")


def build_warp_materials():
    """Travel effects (Phase 9): warp streak post-process, tunnel, placeholder ship hull."""
    # Radial blur toward the view center from plain SceneTexture taps (no custom lookup):
    # sum over i of Scene(uv - (uv - 0.5) * t_i), t_i = i / (N - 1) * Intensity * 0.18.
    m = fresh_material("M_WarpPost")
    m.set_editor_property("material_domain", unreal.MaterialDomain.MD_POST_PROCESS)
    location = getattr(unreal.BlendableLocation, "BL_SCENE_COLOR_BEFORE_BLOOM", None)         or getattr(unreal.BlendableLocation, "BL_BEFORE_BLOOM", None)
    if location is not None:
        m.set_editor_property("blendable_location", location)
    g = Graph(m)
    intensity = g.scalar("Intensity", 0.0)
    uv = g.mask(g.node(unreal.MaterialExpressionScreenPosition), True, True, False, False)
    from_center = g.node(unreal.MaterialExpressionSubtract, x=-1000)
    MEL.connect_material_expressions(uv, "", from_center, "A")
    from_center.set_editor_property("const_b", 0.5)
    taps = 10
    total = None
    for i in range(taps):
        t = g.binary(unreal.MaterialExpressionMultiply, intensity, const_b=0.18 * i / (taps - 1))
        offset = g.binary(unreal.MaterialExpressionMultiply, from_center, t)
        tap_uv = g.binary(unreal.MaterialExpressionSubtract, uv, offset)
        tap = g.node(unreal.MaterialExpressionSceneTexture, x=-500, scene_texture_id=unreal.SceneTextureId.PPI_POST_PROCESS_INPUT0)
        MEL.connect_material_expressions(tap_uv, "", tap, "UVs")
        rgb = g.node(unreal.MaterialExpressionComponentMask, x=-350, r=True, g=True, b=True, a=False)
        MEL.connect_material_expressions(tap, "Color", rgb, "")
        total = rgb if total is None else g.binary(unreal.MaterialExpressionAdd, total, rgb)
    average = g.binary(unreal.MaterialExpressionMultiply, total, const_b=1.0 / taps)
    # A slight blue shift as the warp builds.
    tint = g.node(unreal.MaterialExpressionLinearInterpolate, x=-200)
    MEL.connect_material_expressions(g.vector("Neutral", (1, 1, 1, 1)), "", tint, "A")
    MEL.connect_material_expressions(g.vector("WarpTint", (0.8, 0.9, 1.25, 1)), "", tint, "B")
    MEL.connect_material_expressions(g.binary(unreal.MaterialExpressionMultiply, intensity, const_b=0.35), "", tint, "Alpha")
    MEL.connect_material_property(g.binary(unreal.MaterialExpressionMultiply, average, tint), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)

    m = fresh_material("M_WarpTunnel")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    inputs = {
        "UV": g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0),
        "Time": g.node(unreal.MaterialExpressionTime),
        "Intensity": g.scalar("Intensity", 0.0),
    }
    c = g.custom("WarpTunnel.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    # Display-referred: undo the current exposure so the streaks read the same everywhere.
    exposure = g.node(unreal.MaterialExpressionEyeAdaptationInverse)
    lit = g.binary(unreal.MaterialExpressionMultiply, c, exposure)
    MEL.connect_material_property(lit, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)

    m = fresh_material("M_ShipHull")
    g = Graph(m)
    MEL.connect_material_property(g.vector("Color", (0.06, 0.065, 0.075, 1)), "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(g.scalar("Metallic", 0.8), "", unreal.MaterialProperty.MP_METALLIC)
    MEL.connect_material_property(g.scalar("Roughness", 0.35), "", unreal.MaterialProperty.MP_ROUGHNESS)
    finish(m)
    log("Built warp materials")


def build_mission_materials():
    """Missions: additive engine plume."""
    m = fresh_material("M_Exhaust")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    inputs = {
        "N": g.node(unreal.MaterialExpressionVertexNormalWS),
        "V": g.node(unreal.MaterialExpressionCameraVectorWS),
        "Z": g.mask(g.local_pos(), False, False, True, False),
        "Glow": g.vector("Glow", (8.0, 4.0, 1.5, 1)),
    }
    c = g.custom("Exhaust.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)

    # Launch smoke: camera-facing puffs, look per instance (opacity, seed, heat, whiteness).
    m = fresh_material("M_LaunchSmoke")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    g = Graph(m)
    data = [g.node(unreal.MaterialExpressionPerInstanceCustomData, data_index=i) for i in range(4)]
    ab = g.binary(unreal.MaterialExpressionAppendVector, data[0], data[1])
    cd = g.binary(unreal.MaterialExpressionAppendVector, data[2], data[3])
    inputs = {
        "Corner": g.node(unreal.MaterialExpressionTextureCoordinate, coordinate_index=0),
        "Puff": g.binary(unreal.MaterialExpressionAppendVector, ab, cd),
        "SunView": g.vector("SunView", (0, 1, 0, 0)),
        "SunLux": g.scalar("SunLux", 100000.0),
        "SkyNits": g.scalar("SkyNits", 5000.0),
        "White": g.scalar("White", 50000.0),
    }
    c = g.custom("Smoke.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    g.wire(c, inputs)
    MEL.connect_material_property(g.mask(c, True, True, True, False), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    soft = g.node(unreal.MaterialExpressionDepthFade, x=-150, fade_distance_default=900.0)
    alpha = g.mask(c, False, False, False, True)
    if not MEL.connect_material_expressions(alpha, "", soft, "Opacity"):
        raise RuntimeError("DepthFade opacity input not found: %s" % MEL.get_material_expression_input_names(soft))
    MEL.connect_material_property(soft, "", unreal.MaterialProperty.MP_OPACITY)
    finish(m)

    # Station window panes: unlit, lit from inside (the actor sets Glow from the exposure).
    m = fresh_material("M_StationLight")
    m.set_editor_property("used_with_skeletal_mesh", True)
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    pane = g.node(unreal.MaterialExpressionVertexColor)  # blue: how brightly this cabin is lit
    lit = g.node(unreal.MaterialExpressionMultiply, x=-300)
    MEL.connect_material_expressions(g.vector("Glow", (1.0, 0.78, 0.5, 1)), "", lit, "A")
    MEL.connect_material_expressions(pane, "B", lit, "B")
    MEL.connect_material_property(lit, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)

    # Navigation lights / strobes: additive halo on a sphere.
    m = fresh_material("M_StationGlow")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    g = Graph(m)
    inputs = {
        "N": g.node(unreal.MaterialExpressionVertexNormalWS),
        "V": g.node(unreal.MaterialExpressionCameraVectorWS),
        "Glow": g.vector("Glow", (8.0, 1.0, 1.0, 1)),
    }
    c = g.custom("Glow.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    log("Built mission materials")


HARDWARE = "/Game/Vehicles/Hardware"
# Looks of the vehicles' hull materials: texture set and tint (previews in Blender: hardsurface.py LOOKS).
HARDWARE_LOOKS = {
    "White": ("Paint", (0.80, 0.80, 0.79)), "Grey": ("Paint", (0.36, 0.37, 0.39)), "Orange": ("Paint", (0.80, 0.24, 0.04)),
    "Black": ("Paint", (0.035, 0.036, 0.04)), "Shell": ("Clean", (0.82, 0.82, 0.81)), "ShellGrey": ("Clean", (0.42, 0.43, 0.45)),
    "ShellBlack": ("Clean", (0.03, 0.031, 0.034)), "ShellOrange": ("Clean", (0.80, 0.22, 0.03)), "Concrete": ("Clean", (0.40, 0.385, 0.355)), "Red": ("Paint", (0.42, 0.07, 0.04)), "Leaf": ("Ground", (0.62, 0.72, 0.5)),
    "Ground": ("Ground", (0.9, 0.9, 0.9)), "Sand": ("Clean", (0.62, 0.53, 0.38)),
    "Dark": ("Metal", (0.13, 0.135, 0.145)), "Metal": ("Metal", (0.55, 0.55, 0.56)), "Copper": ("Metal", (0.62, 0.36, 0.22)),
    "Hot": ("Metal", (0.25, 0.24, 0.24)), "Foil": ("Foil", (0.95, 0.66, 0.26)), "Radiator": ("Radiator", (0.10, 0.10, 0.11)),
    "FabricWhite": ("Fabric", (0.80, 0.79, 0.76)), "FabricGrey": ("Fabric", (0.24, 0.25, 0.275)), "FabricDark": ("Fabric", (0.055, 0.056, 0.062)),
    "FabricAccent": ("Fabric", (0.80, 0.22, 0.03)), "Rubber": ("Fabric", (0.035, 0.035, 0.038)),
}


def import_hardware_textures():
    folder = os.path.join(PROJECT_DIR, "SourceArt", "Textures", "Hardware")
    tasks = []
    for f in sorted(os.listdir(folder)):
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", os.path.join(folder, f))
        task.set_editor_property("destination_path", HARDWARE)
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        tasks.append(task)
    ASSET_TOOLS.import_asset_tasks(tasks)
    for f in sorted(os.listdir(folder)):
        t = EAL.load_asset("%s/%s" % (HARDWARE, f[:-4]))
        kind = f[:-4].rsplit("_", 1)[1]
        t.set_editor_property("srgb", kind == "D")
        if kind == "N":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
            t.set_editor_property("flip_green_channel", True)  # generated with green up
        elif kind == "M":
            t.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        EAL.save_loaded_asset(t)


def build_hardware_materials():
    """Vehicle hulls (hardsurface.py): weathered textures, baked occlusion and per-plate tint in the vertex colour."""
    import_hardware_textures()
    m = fresh_material("M_Hardware")
    m.set_editor_property("used_with_skeletal_mesh", True)   # the crew's suits
    g = Graph(m)

    def sample(name, suffix, kind):
        return g.node(unreal.MaterialExpressionTextureSampleParameter2D, parameter_name=name,
                      texture=EAL.load_asset("%s/T_HW_Paint_%s" % (HARDWARE, suffix)), sampler_type=kind)
    d = sample("AlbedoTex", "D", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    n = sample("NormalTex", "N", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    r = sample("MaskTex", "M", unreal.MaterialSamplerType.SAMPLERTYPE_MASKS)
    vc = g.node(unreal.MaterialExpressionVertexColor)

    def mul(a, ap, b, bp):
        e = g.node(unreal.MaterialExpressionMultiply, x=-400)
        MEL.connect_material_expressions(a, ap, e, "A")
        MEL.connect_material_expressions(b, bp, e, "B")
        return e
    # plate-to-plate variation 0.80 .. 1.08, and grime gathers where the light does not reach
    vary = g.node(unreal.MaterialExpressionLinearInterpolate, x=-600, const_a=0.80, const_b=1.08)
    MEL.connect_material_expressions(vc, "B", vary, "Alpha")
    shade = g.node(unreal.MaterialExpressionLinearInterpolate, x=-600, const_a=0.45, const_b=1.0)
    MEL.connect_material_expressions(vc, "R", shade, "Alpha")
    base = mul(mul(d, "RGB", g.vector("Tint", (0.8, 0.8, 0.8, 1)), ""), "", mul(vary, "", shade, ""), "")
    MEL.connect_material_property(base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(n, "RGB", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(r, "R", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(r, "G", unreal.MaterialProperty.MP_METALLIC)
    MEL.connect_material_property(mul(vc, "R", r, "B"), "", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    MEL.connect_material_property(mul(g.vector("Glow", (0, 0, 0, 0)), "", d, "RGB"), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    for look, (tex_set, tint) in HARDWARE_LOOKS.items():
        mi = fresh_asset("MI_HW_" + look, HARDWARE, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, m)
        MEL.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*tint, 1.0))
        for param, suffix in (("AlbedoTex", "D"), ("NormalTex", "N"), ("MaskTex", "M")):
            MEL.set_material_instance_texture_parameter_value(mi, param, EAL.load_asset("%s/T_HW_%s_%s" % (HARDWARE, tex_set, suffix)))
        EAL.save_loaded_asset(mi)

    m = fresh_material("M_Plume")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("disable_depth_test", True)
    g = Graph(m)
    behind = g.node(unreal.MaterialExpressionDivide, x=-700)
    MEL.connect_material_expressions(g.node(unreal.MaterialExpressionSceneDepth), "", behind, "A")
    MEL.connect_material_expressions(g.node(unreal.MaterialExpressionPixelDepth), "", behind, "B")
    inputs = {
        "Cam": g.camera_local(), "Pix": g.local_pos(), "Face": g.node(unreal.MaterialExpressionTwoSidedSign), "Behind": behind,
        "Size": g.vector("Size", (6, 6, 40, 0)), "Spread": g.scalar("Spread", 0.05), "Diamonds": g.scalar("Diamonds", 0.0),
        "Core": g.vector("Core", (1, 1, 1, 0)), "Outer": g.vector("Outer", (1, 0.5, 0.2, 0)),
        "T": g.scalar("Seconds", 0.0), "Rough": g.scalar("Rough", 1.0),
    }
    c = g.custom("Plume.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    g.wire(c, inputs)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    log("Built hardware materials")


def build_crew_materials():
    """The crew's skin, eyes, hair and helmet glass (see build_crew_heads.py, build_crew_suits.py)."""
    def textured(name, suffixes):
        m = fresh_material(name)
        g = Graph(m)
        out = []
        for param, kind, default in suffixes:
            out.append(g.node(unreal.MaterialExpressionTextureSampleParameter2D, parameter_name=param, sampler_type=kind,
                              texture=EAL.load_asset("%s/T_HW_Paint_%s" % (HARDWARE, default))))
        return m, g, out
    colour, normal, masks = unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, unreal.MaterialSamplerType.SAMPLERTYPE_MASKS
    m, g, (d, n, r) = textured("M_CrewSkin", (("AlbedoTex", colour, "D"), ("NormalTex", normal, "N"), ("MaskTex", masks, "M")))
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_SUBSURFACE_PROFILE)
    MEL.connect_material_property(d, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(n, "RGB", unreal.MaterialProperty.MP_NORMAL)
    MEL.connect_material_property(r, "R", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(r, "B", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    MEL.connect_material_property(g.node(unreal.MaterialExpressionConstant, r=0.9), "", unreal.MaterialProperty.MP_OPACITY)
    MEL.connect_material_property(g.node(unreal.MaterialExpressionConstant, r=0.40), "", unreal.MaterialProperty.MP_SPECULAR)
    finish(m)
    m, g, (d,) = textured("M_CrewEye", (("AlbedoTex", colour, "D"),))
    MEL.connect_material_property(d, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(g.node(unreal.MaterialExpressionConstant, r=0.06), "", unreal.MaterialProperty.MP_ROUGHNESS)
    finish(m)
    m = fresh_material("M_CrewHair")
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    MEL.connect_material_property(g.vector("Tint", (0.02, 0.013, 0.009, 1)), "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(g.node(unreal.MaterialExpressionConstant, r=0.5), "", unreal.MaterialProperty.MP_ROUGHNESS)
    finish(m)
    # Helmet glass and gold visor: what they mirror (ground, sky, Sun) is computed, since space has no reflection capture.
    for name, blend, gold in (("M_CrewGlass", unreal.BlendMode.BLEND_ALPHA_COMPOSITE, 0.0), ("M_CrewVisor", unreal.BlendMode.BLEND_OPAQUE, 1.0)):
        m = fresh_material(name)
        m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        m.set_editor_property("blend_mode", blend)
        m.set_editor_property("used_with_skeletal_mesh", True)
        g = Graph(m)
        inputs = {
            "N": g.node(unreal.MaterialExpressionVertexNormalWS), "V": g.node(unreal.MaterialExpressionCameraVectorWS),
            "Up": g.vector("Up", (0, 0, 1, 0)), "Sun": g.vector("Sun", (0, 0, 1, 0)), "SunGlint": g.scalar("SunGlint", 0.0),
            "Ground": g.vector("Ground", (0, 0, 0, 0)), "Sky": g.vector("Sky", (0, 0, 0, 0)), "Gold": g.scalar("Gold", gold),
        }
        c = g.custom("Visor.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
        g.wire(c, inputs)
        MEL.connect_material_property(g.mask(c, True, True, True, False), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        if not gold:
            MEL.connect_material_property(g.mask(c, False, False, False, True), "", unreal.MaterialProperty.MP_OPACITY)
        finish(m)
    log("Built crew materials")


def build_galaxy_materials():
    """Galaxy scale-domain (Phase 10): raymarched Milky Way volume and marker glow."""
    m = fresh_material("M_GalaxyVolume")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_ALPHA_COMPOSITE)
    m.set_editor_property("two_sided", True)
    g = Graph(m)
    to_kpc = g.vector("LocalToKpc", (0.5, -0.5, 0.06, 0))
    inputs = {
        "CamKpc": g.binary(unreal.MaterialExpressionMultiply, g.camera_local(), to_kpc),
        "PixKpc": g.binary(unreal.MaterialExpressionMultiply, g.local_pos(), to_kpc),
        "FaceSign": g.node(unreal.MaterialExpressionTwoSidedSign),
        "CameraInside": g.scalar("CameraInside", 0.0),
        "Brightness": g.scalar("Brightness", 0.8),
        "HalfSize": g.vector("HalfSize", (25, 25, 3, 0)),
        "Steps": g.scalar("Steps", 96.0),
    }
    c = g.custom("GalaxyVolume.hlsl", list(inputs.keys()), unreal.CustomMaterialOutputType.CMOT_FLOAT4)
    g.wire(c, inputs)
    MEL.connect_material_property(g.mask(c, True, True, True, False), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(g.mask(c, False, False, False, True), "", unreal.MaterialProperty.MP_OPACITY)
    finish(m)

    m = fresh_material("M_GalaxyMarker")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    # Also the site overlay's dots and compass spokes (instanced meshes need the usage flag,
    # or the engine silently substitutes its default material).
    m.set_editor_property("used_with_instanced_static_meshes", True)
    g = Graph(m)
    MEL.connect_material_property(g.vector("Glow", (6.0, 4.6, 2.4, 1)), "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    finish(m)
    log("Built galaxy materials")


# ----------------------------------------------------------------------------- instances

def instance(name, parent, scalars=None, vectors=None, textures=None):
    mi = fresh_asset(name, BODY_MATERIALS, unreal.MaterialInstanceConstant,
                     unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, parent)
    for key, value in (scalars or {}).items():
        MEL.set_material_instance_scalar_parameter_value(mi, key, value)
    for key, value in (vectors or {}).items():
        MEL.set_material_instance_vector_parameter_value(mi, key, unreal.LinearColor(*value))
    for key, value in (textures or {}).items():
        texture = tex(value)
        if texture is not None:
            MEL.set_material_instance_texture_parameter_value(mi, key, texture)
    EAL.save_loaded_asset(mi)
    return mi


def build_instances(surface, sun, rings, star_field):
    # Tint scales the (artistically bright) maps toward each body's real albedo.
    instance("MI_Sun", sun, textures={"SunTex": "T_Sun"})
    instance("MI_Mercury", surface, {"LunarMix": 1.0}, {"Tint": (0.55, 0.55, 0.55, 1)}, {"DayTex": "T_Mercury"})
    instance("MI_Venus", surface, {"Terminator": 0.12}, {"Tint": (1.0, 0.97, 0.9, 1)}, {"DayTex": "T_VenusClouds"})
    instance("MI_Earth", surface,
             {"NightNits": 50000.0, "CloudAmount": 1.0, "SpecAmount": 1.2, "NormalAmount": 0.5, "Terminator": 0.03},
             {"Tint": (1, 1, 1, 1)},
             {"DayTex": "T_EarthDay", "NightTex": "T_EarthNight", "CloudTex": "T_EarthClouds",
              "SpecTex": "T_EarthSpecular", "NormalTex": "T_EarthNormal"})
    instance("MI_Moon", surface, {"LunarMix": 1.0}, {"Tint": (0.65, 0.65, 0.65, 1)}, {"DayTex": "T_Moon"})
    instance("MI_Mars", surface, {"LunarMix": 0.4, "Terminator": 0.02}, {"Tint": (1.25, 1.2, 1.15, 1)}, {"DayTex": "T_Mars"})
    instance("MI_Jupiter", surface, {"Terminator": 0.03}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Jupiter"})
    instance("MI_Saturn", surface, {"Terminator": 0.03}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Saturn", "RingTex": "T_SaturnRings"})
    instance("MI_Uranus", surface, {"Terminator": 0.03}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Uranus"})
    instance("MI_Neptune", surface, {"Terminator": 0.03}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Neptune"})
    # Exoplanets by class (artist's impressions; see build_exo_textures.py).
    instance("MI_ExoTemperate", surface, {"CloudAmount": 0.9, "SpecAmount": 1.0, "Terminator": 0.05}, {"Tint": (1, 1, 1, 1)},
             {"DayTex": "T_Exo_Temperate_Day", "SpecTex": "T_Exo_Temperate_Ocean", "CloudTex": "T_Exo_Temperate_Clouds"})
    instance("MI_ExoDesert", surface, {"LunarMix": 0.4, "Terminator": 0.02}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Exo_Desert_Day"})
    instance("MI_ExoLava", surface, {"NightNits": 30000.0}, {"Tint": (1, 1, 1, 1)},
             {"DayTex": "T_Exo_Lava_Day", "NightTex": "T_Exo_Lava_Night"})
    instance("MI_ExoIce", surface, {"LunarMix": 0.5, "Terminator": 0.02}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Exo_Ice_Day"})
    for name in ("SubNeptune", "ColdGiant", "WarmGiant", "HotGiant"):
        instance("MI_Exo" + name, surface, {"Terminator": 0.04}, {"Tint": (1, 1, 1, 1)}, {"DayTex": "T_Exo_%s_Day" % name})
    # Moons with no map in the texture set: fractal noise over their albedo color.
    for name, rgb, noise in (("Phobos", (0.075, 0.068, 0.062), 0.7), ("Deimos", (0.08, 0.074, 0.068), 0.6),
                             ("Io", (0.85, 0.72, 0.32), 0.8), ("Europa", (0.8, 0.76, 0.7), 0.5),
                             ("Ganymede", (0.46, 0.43, 0.39), 0.7), ("Callisto", (0.24, 0.21, 0.19), 0.7),
                             ("Titan", (0.55, 0.37, 0.14), 0.2),
                             ("Ceres", (0.1, 0.098, 0.095), 0.6),
                             ("Pluto", (0.62, 0.5, 0.4), 0.6),
                             ("Eris", (0.95, 0.95, 0.95), 0.6),
                             ("Haumea", (0.85, 0.85, 0.85), 0.6),
                             ("Makemake", (0.85, 0.72, 0.6), 0.6),
                             ("Charon", (0.38, 0.37, 0.36), 0.6),
                             ("Mimas", (0.9, 0.9, 0.9), 0.6),
                             ("Enceladus", (1.0, 1.0, 1.0), 0.6),
                             ("Tethys", (0.85, 0.85, 0.85), 0.6),
                             ("Dione", (0.75, 0.75, 0.75), 0.6),
                             ("Rhea", (0.72, 0.72, 0.72), 0.6),
                             ("Iapetus", (0.35, 0.3, 0.25), 0.6),
                             ("Miranda", (0.36, 0.36, 0.36), 0.6),
                             ("Ariel", (0.55, 0.55, 0.55), 0.6),
                             ("Umbriel", (0.26, 0.26, 0.26), 0.6),
                             ("Titania", (0.38, 0.37, 0.36), 0.6),
                             ("Oberon", (0.33, 0.31, 0.3), 0.6),
                             ("Triton", (0.8, 0.75, 0.72), 0.6)):
        scalars = {"LunarMix": 0.0 if name == "Titan" else 1.0, "Procedural": noise}
        if name == "Titan":
            scalars["Terminator"] = 0.1
        instance("MI_" + name, surface, scalars, {"Tint": rgb + (1,)})
    instance("MI_SaturnRings", rings, {"Brightness": 2.5}, textures={"RingTex": "T_SaturnRings"})
    instance("MI_UranusRings", rings, {"Brightness": 0.08}, textures={"RingTex": "T_SaturnRings"})
    instance("MI_StarField", star_field, textures={"StarTex": "T_MilkyWay"})
    log("Built material instances")


# ----------------------------------------------------------------------------- level

def build_level():
    level_path = "/Game/Maps/L_SolarSystem"
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if EAL.does_asset_exist(level_path):
        les.load_level(level_path)
        # Start from an empty level: everything in it is generated here.
        for actor in eas.get_all_level_actors():
            if not isinstance(actor, (unreal.WorldSettings, unreal.Brush)):
                eas.destroy_actor(actor)
    else:
        les.new_level(level_path)

    # Empty on purpose: AAstroGameMode spawns the flycam / VR pawn, the simulation spawns
    # the bodies, and AstroRendering spawns the environment and terrain at runtime.

    les.save_current_level()
    log("Built " + level_path)


def import_audio():
    """Synthesised sounds (Tools/Audio/build_audio.py) -> /Game/Audio."""
    source = os.path.join(PROJECT_DIR, "SourceArt", "Audio")
    tasks = []
    for file_name in sorted(os.listdir(source)) if os.path.isdir(source) else []:
        task = unreal.AssetImportTask()
        task.set_editor_property("filename", os.path.join(source, file_name))
        task.set_editor_property("destination_path", "/Game/Audio")
        task.set_editor_property("replace_existing", True)
        task.set_editor_property("automated", True)
        tasks.append(task)
    ASSET_TOOLS.import_asset_tasks(tasks)
    for path in EAL.list_assets("/Game/Audio"):
        sound = EAL.load_asset(path)
        if isinstance(sound, unreal.SoundWave):
            sound.set_editor_property("looping", sound.get_name().endswith("_Loop"))
            sound.set_editor_property("virtualization_mode", unreal.VirtualizationMode.PLAY_WHEN_SILENT)
            EAL.save_loaded_asset(sound)
    log("Imported audio")


# ASTRO_SETUP=tables,textures,materials,hardware,crew,audio,level,vehicles runs only those parts (default: all).
_ONLY = {p.strip() for p in os.environ.get("ASTRO_SETUP", "").split(",") if p.strip()}


def wanted(part):
    return not _ONLY or part in _ONLY


if wanted("tables"):
    import_data_tables()
if wanted("textures"):
    import_textures()
if wanted("materials"):
    build_sphere_mesh()
    surface = build_planet_surface()
    atmosphere = build_atmosphere()
    terrain_surface = build_terrain_surface()
    rings = build_rings()
    sun = build_sun_surface()
    corona = build_corona()
    star_field = build_star_field()
    build_stars()
    build_warp_materials()
    build_galaxy_materials()
    build_mission_materials()
    build_instances(surface, sun, rings, star_field)
if wanted("hardware"):
    build_hardware_materials()
if wanted("hardware") or wanted("crew"):
    build_crew_materials()
if wanted("crew"):
    # People and suits, when they have been built on this machine (Tools/Editor/build_crew.ps1).
    exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "import_crew.py"), encoding="utf-8").read())
if wanted("audio"):
    import_audio()
if wanted("level"):
    build_level()
if wanted("vehicles"):
    # Launch vehicles (meshes from build_vehicles.py + their data tables).
    exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "import_vehicles.py"), encoding="utf-8").read())
log("Done")
