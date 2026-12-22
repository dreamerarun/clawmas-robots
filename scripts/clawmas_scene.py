#!/usr/bin/env python3
"""Christmas living room with cute robots walking around the tree (Isaac Sim 5.1).

Scene: NVIDIA SimReady 6.3 residential assets (couch, coffee table, rug, plant, wall clock, painting,
photo frames, candles, mugs, plates, vase, books, Rubik's cube, armchair), an ArchVis floor lamp,
the NVIDIA Vegetation Colorado Spruce as the Christmas tree, NVIDIA Base MDL materials (oak floor,
red brick fireplace, linen), plus hand-built decorations: baubles, a star, a chasing string of
serial lights, gifts, stockings and Santa hats.

Robots (all kinematic puppets driven by forward kinematics, see scripts/puppet.py; no physics):
  * 3 x Pollen Robotics MicroDuck (Isaac Lab 6.3 asset) walking in a line around the tree with a
    foot-placement IK gait (scripts/duck_gait.py) and Santa hats,
  * LeKiwi (official SIGRobotics-UIUC URDF) driving around the tree on its omni wheels, waving its arm,
  * Seeed reBot Arm B601-RS riding a little red wagon, holding up a present and waving,
  * 2 x Reachy Mini (Pollen Robotics / Hugging Face) singing on the coffee table, heads on the music's beat,
  * Cosmo Owl (Get Set Robotics) lifting two presents at a little gift table.

Modes:
  GUI (default)            live animation in the Isaac Sim window, loops until closed
  --record out.mp4         also write an MP4 (--duration seconds, --cam main|orbit|both)
  --preview DIR            render stills from several cameras and exit
  --record x.mp4 --cam ad  the Christmas advert's 33 s cut (then scripts/make_music.py, scripts/make_ad.py)
  --ad-stills DIR          two stills per advert shot, then exit
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
# where clips, stills and cards go: OpenClaw's media folder, so every channel (and the Control UI) may deliver them
OUT_DIR = Path(os.environ.get("CLAWMAS_OUT", Path.home() / ".openclaw" / "media" / "clawmas"))
sys.path.insert(0, str(ROOT / "scripts"))

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--headless", action="store_true")
ap.add_argument("--record", type=Path, help="write an MP4 here")
ap.add_argument("--cam", choices=["tour", "main", "orbit", "low", "ad"], default="tour",
                help="camera for --record (ad: the Christmas advert's cut, see scripts/make_ad.py)")
ap.add_argument("--duration", type=float, default=None, help="seconds to record (default 50, or the advert's length)")
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--width", type=int, default=1920)
ap.add_argument("--height", type=int, default=1080)
ap.add_argument("--preview", type=Path, help="render stills into this folder and exit")
ap.add_argument("--preview-time", type=float, default=3.0, help="animation time shown in the stills")
ap.add_argument("--save-scene", type=Path, default=None)
ap.add_argument("--port", type=int, default=8790, help="director HTTP port (127.0.0.1 only)")
ap.add_argument("--window", default="1600x900", help="GUI window size WxH")
ap.add_argument("--no-director", action="store_true", help="plain animation, no control API")
ap.add_argument("--subframes", type=int, default=2, help="RTX subframes per recorded frame")
ap.add_argument("--version", type=int, choices=[1, 2], default=1,
                help="2: adds the Get Set workbench (3 Jetson dev kits, SO-101 leader + follower, LeLamp) and a dancing "
                     "XLeRobot, and the longer advert cut")
ap.add_argument("--ad-stills", type=Path, help="render one still from the middle of each advert shot into this folder and exit")
ARGS = ap.parse_args()

from isaacsim import SimulationApp  # noqa: E402

simulation_app = SimulationApp({
    "headless": ARGS.headless or ARGS.preview is not None,
    "width": int(ARGS.window.split("x")[0]), "height": int(ARGS.window.split("x")[1]),
    "renderer": "RaytracedLighting",
    "anti_aliasing": 3,
})

import carb  # noqa: E402
import omni.kit.commands  # noqa: E402
import omni.replicator.core as rep  # noqa: E402
import omni.usd  # noqa: E402
from isaacsim.core.utils.viewports import set_camera_view  # noqa: E402
from pxr import Gf, Sdf, Usd, UsdGeom, UsdLux, UsdPhysics, UsdShade, Vt  # noqa: E402

from puppet import Puppet, _axis_motion, set_root_pose  # noqa: E402

# --------------------------------------------------------------------------- paths
NV = ROOT / "assets" / "nvidia"
SR6 = NV / "Isaac" / "6.3" / "Isaac" / "SimReady"
MAT = NV / "Isaac" / "5.1" / "NVIDIA" / "Materials" / "Base"
TREE_USD = NV / "Vegetation" / "Trees" / "Colorado_Spruce.usd"
DUCK_USD = NV / "Isaac" / "6.3" / "Isaac" / "IsaacLab" / "Robots" / "PollenRobotics" / "MicroDuck" / "microduck_walk.usd"
LEKIWI_USD = ROOT / "assets" / "lekiwi" / "usd" / "lekiwi.usd"
REBOT_USD = Path.home() / "rebot-arm-dli-isaacsim" / "assets" / "rebot_physx" / "00-arm-rs_asm-v3.usd"
REACHY_USD = ROOT / "assets" / "reachy_mini" / "usd" / "reachy_mini.usd"
SO101_USD = ROOT / "assets" / "so101" / "usd" / "so101_follower.usd"
SO101_LEADER_USD = ROOT / "assets" / "so101" / "usd" / "so101_leader.usd"
XLE_USD = ROOT / "assets" / "xlerobot" / "usd" / "xlerobot.usd"
LELAMP_USD = ROOT / "assets" / "lelamp" / "usd" / "lelamp.usd"
OMX_F_USD = ROOT / "assets" / "omx" / "usd" / "omx_follower.usd"
OMX_L_USD = ROOT / "assets" / "omx" / "usd" / "omx_leader.usd"
COSMO_USD = ROOT / "assets" / "cosmo_owl" / "usd" / "cosmo_owl.usd"
FLOOR_LAMP_USD = NV / "ArchVis" / "Residential" / "Lighting" / "Floor Lamps" / "FloorLamp.usd"
ENVELOPE = json.loads((ROOT / "assets" / "tree_envelope.json").read_text())
GAIT = json.loads((ROOT / "assets" / "duck_gait.json").read_text())


def simready(rel: str) -> Path | None:
    """Newest version folder of a SimReady 6.3 asset, e.g. 'Residential/Decor/Decor_Vase_A01'."""
    d = SR6 / rel
    if not d.exists():
        return None
    for ver in sorted([p for p in d.iterdir() if p.is_dir()], reverse=True):
        main = sorted([p for p in ver.iterdir() if p.name.startswith("sm_") and p.suffix in (".usd", ".usda")])
        if main:
            return main[0]
    return None


# --------------------------------------------------------------------------- layout (metres, Z up)
ROOM_X = (-3.6, 3.4)
ROOM_Y = (-2.8, 3.0)       # back wall face at y = 3.0, camera side open
CEIL_Z = 2.75
TREE = np.array([0.35, 0.75])   # tree trunk on the floor
FX = -1.9                       # fireplace centre x (on the back wall)
TABLE = np.array([-2.12, 0.55])  # coffee table centre
TREE_H = 2.30                   # tree height incl. stand
TREE_STAND_H = 0.12
TREE_YAW = 15.0                 # deg, tree asset rotated about its trunk
TREE_XY_SCALE = 0.0050          # cm-unit asset -> m, slimmer than tall (living-room tree)
TREE_Z_SCALE = (TREE_H - TREE_STAND_H) / (ENVELOPE["z1"] - 0.0) / 1.0
DUCK_R = 1.05                   # duck walking circle around the tree
WAGON_R = 1.40                  # reBot wagon circle
KIWI_RX, KIWI_RY = 1.85, 1.80   # LeKiwi ellipse
COSMO = np.array([-1.0, -1.45])  # Cosmo Owl's body origin (floor xy), front-left of the tree
COSMO_FACING = math.radians(-60.0)  # it faces the room's camera side, turned a little toward the tree's right
TRIPOD = 0.6477                  # Cosmo Owl body origin above the tripod's feet (cosmo_owl robot config)

# Music timing, shared with scripts/make_ad.py: the advert is cut on bars, Reachy Mini nods on the beat.
BPM = 140.0
BEAT = 60.0 / BPM
BAR = 4 * BEAT
AD_BARS = 19.5 if ARGS.version == 1 else 30.5
AD_LEN = AD_BARS * BAR          # 33.4 s (version 2: 52.3 s)
COSMO_SHIFT = (21 - 10) * BAR if ARGS.version == 2 else 0.0   # Cosmo Owl's shot starts 11 bars later in version 2
# version 2: the Get Set workbench (front right, robots facing -y, the camera side) and XLeRobot by the window
BENCH = np.array([2.2, -1.75])              # 2.2 m long: x 1.1 .. 3.3
BENCH_H = 0.76
XLE_POS = np.array([1.95, 2.35])      # in front of the window
BENCH_SHOT = (14 * BAR, 18 * BAR)          # the SO-101 pair's pick and place happens inside this shot
OMX_SHOT = (18 * BAR, 21 * BAR)            # ... and the OMX pair's stacking inside this one

stage: Usd.Stage = None
_mats: dict[str, UsdShade.Material] = {}
_bbox = None


# --------------------------------------------------------------------------- helpers
def xform(path, t=(0, 0, 0), yaw_deg=0.0, scale=(1, 1, 1), rot_xyz=None):
    x = UsdGeom.Xform.Define(stage, path)
    x.ClearXformOpOrder()
    x.AddTranslateOp().Set(Gf.Vec3d(*map(float, t)))
    if rot_xyz is not None:
        x.AddRotateXYZOp().Set(Gf.Vec3f(*map(float, rot_xyz)))
    else:
        x.AddRotateZOp().Set(float(yaw_deg))
    x.AddScaleOp().Set(Gf.Vec3f(*map(float, scale)))
    return x


def place(path, usd: Path | None, at=(0, 0, 0), yaw_deg=0.0, scale=1.0, fit=None, rot_xyz=None):
    """Reference `usd` so that its bounding-box bottom-centre lands at `at` (asset units -> metres).

    fit=(axis, size): uniformly rescale so the bbox extent along axis 'x'|'y'|'z' equals size (m).
    """
    if usd is None or not Path(usd).exists():
        carb.log_warn(f"[christmas] missing asset {usd}; skipped {path}")
        print(f"[christmas] MISSING {path}: {usd}", flush=True)
        return None
    outer = xform(path, at, yaw_deg, rot_xyz=rot_xyz)
    inner = UsdGeom.Xform.Define(stage, f"{path}/asset")
    inner.GetPrim().GetReferences().AddReference(str(usd))
    layer = Sdf.Layer.FindOrOpen(str(usd))
    mpu = layer.pseudoRoot.GetInfo("metersPerUnit") if layer and layer.pseudoRoot.HasInfo("metersPerUnit") else 0.01
    up = layer.pseudoRoot.GetInfo("upAxis") if layer and layer.pseudoRoot.HasInfo("upAxis") else "Z"
    k = mpu * scale
    rot = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(1, 0, 0), 90.0)) if up == "Y" else Gf.Matrix4d(1.0)
    inner.ClearXformOpOrder()
    op = inner.AddTransformOp()
    op.Set(rot)
    bc = UsdGeom.BBoxCache(0, ["default", "render"])
    r = bc.ComputeRelativeBound(inner.GetPrim(), outer.GetPrim()).ComputeAlignedRange()
    size = r.GetSize()
    if fit is not None:
        ax, want = fit
        k = want / max(1e-9, size["xyz".index(ax)])
    else:
        k = k
    c = r.GetMidpoint()
    m = rot * Gf.Matrix4d().SetScale(k) * Gf.Matrix4d().SetTranslate(
        Gf.Vec3d(-c[0] * k, -c[1] * k, -r.GetMin()[2] * k))
    op.Set(m)
    print(f"[christmas] {path}: size {np.round(np.array(size) * k, 3)} m", flush=True)
    return outer


def pbr(name, color, rough=0.5, metal=0.0, emissive=None, opacity=None):
    if name in _mats:
        return _mats[name]
    m = UsdShade.Material.Define(stage, f"/World/Looks/{name}")
    s = UsdShade.Shader.Define(stage, f"/World/Looks/{name}/Shader")
    s.CreateIdAttr("UsdPreviewSurface")
    s.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
    s.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
    s.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metal)
    if emissive is not None:
        s.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*emissive))
    if opacity is not None:
        s.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
    m.CreateSurfaceOutput().ConnectToSource(s.ConnectableAPI(), "surface")
    _mats[name] = m
    return m


def mdl(name, mdl_path: Path, scale=1.0, rot=0.0):
    if name in _mats:
        return _mats[name]
    path = f"/World/Looks/{name}"
    omni.kit.commands.execute("CreateMdlMaterialPrim", mtl_url=str(mdl_path), mtl_name=mdl_path.stem, mtl_path=path)
    sh = UsdShade.Shader(stage.GetPrimAtPath(f"{path}/Shader"))
    sh.CreateInput("project_uvw", Sdf.ValueTypeNames.Bool).Set(True)
    sh.CreateInput("world_or_object", Sdf.ValueTypeNames.Bool).Set(True)
    sh.CreateInput("texture_scale", Sdf.ValueTypeNames.Float2).Set(Gf.Vec2f(scale, scale))
    sh.CreateInput("texture_rotate", Sdf.ValueTypeNames.Float).Set(rot)
    m = UsdShade.Material(stage.GetPrimAtPath(path))
    _mats[name] = m
    return m


def glow(name, color, intensity=4000.0, base=(0.9, 0.9, 0.9), rough=0.25):
    """OmniPBR with emission (bulbs, star, flames). Returns (material, shader) so intensity can be animated."""
    path = f"/World/Looks/{name}"
    if name not in _mats:
        omni.kit.commands.execute("CreateMdlMaterialPrim", mtl_url="OmniPBR.mdl", mtl_name="OmniPBR", mtl_path=path)
        sh = UsdShade.Shader(stage.GetPrimAtPath(f"{path}/Shader"))
        sh.CreateInput("diffuse_color_constant", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*base))
        sh.CreateInput("reflection_roughness_constant", Sdf.ValueTypeNames.Float).Set(rough)
        sh.CreateInput("enable_emission", Sdf.ValueTypeNames.Bool).Set(True)
        sh.CreateInput("emissive_color", Sdf.ValueTypeNames.Color3f).Set(Gf.Vec3f(*color))
        sh.CreateInput("emissive_intensity", Sdf.ValueTypeNames.Float).Set(intensity)
        _mats[name] = UsdShade.Material(stage.GetPrimAtPath(path))
    sh = UsdShade.Shader(stage.GetPrimAtPath(f"{path}/Shader"))
    return _mats[name], sh.GetInput("emissive_intensity")


def picture(path, center, width, height, image: Path, facing="-y", glow=1.0, cutout=False, rough=0.6):
    """Textured quad (UsdPreviewSurface + UsdUVTexture). facing: the side it is seen from, "-y" (back wall),
    "+y", "-x" (right wall), "+x" (left wall) or "up" (on the floor, image top towards +y).
    glow scales the texture's emission (0 = none); cutout uses the texture's alpha."""
    w, h = width / 2, height / 2
    # corners in uv order (0,0) (1,0) (1,1) (0,1), as seen from the viewing side
    pts = {"-y": [(-w, 0, -h), (w, 0, -h), (w, 0, h), (-w, 0, h)],
           "+y": [(w, 0, -h), (-w, 0, -h), (-w, 0, h), (w, 0, h)],
           "-x": [(0, w, -h), (0, -w, -h), (0, -w, h), (0, w, h)],
           "+x": [(0, -w, -h), (0, w, -h), (0, w, h), (0, -w, h)],
           "up": [(-w, -h, 0), (w, -h, 0), (w, h, 0), (-w, h, 0)]}[facing]
    m = UsdGeom.Mesh.Define(stage, path)
    m.CreatePointsAttr([Gf.Vec3f(*map(float, p)) for p in pts])
    m.CreateFaceVertexCountsAttr([4])
    m.CreateFaceVertexIndicesAttr([0, 1, 2, 3])
    m.CreateSubdivisionSchemeAttr("none")
    m.CreateDoubleSidedAttr(False)
    st = UsdGeom.PrimvarsAPI(m).CreatePrimvar("st", Sdf.ValueTypeNames.TexCoord2fArray, UsdGeom.Tokens.faceVarying)
    st.Set([Gf.Vec2f(0, 0), Gf.Vec2f(1, 0), Gf.Vec2f(1, 1), Gf.Vec2f(0, 1)])
    m.ClearXformOpOrder()
    m.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    name = "Pic_" + image.stem
    mat = UsdShade.Material.Define(stage, f"/World/Looks/{name}")
    sh = UsdShade.Shader.Define(stage, f"/World/Looks/{name}/Shader")
    sh.CreateIdAttr("UsdPreviewSurface")
    sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
    rd = UsdShade.Shader.Define(stage, f"/World/Looks/{name}/st")
    rd.CreateIdAttr("UsdPrimvarReader_float2")
    rd.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")
    tx = UsdShade.Shader.Define(stage, f"/World/Looks/{name}/Tex")
    tx.CreateIdAttr("UsdUVTexture")
    tx.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(str(image))
    tx.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
    tx.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(rd.ConnectableAPI(), "result")
    tx.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
    sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tx.ConnectableAPI(), "rgb")
    if glow:
        tg = tx
        if glow != 1.0:                      # a second reader of the same image, scaled, for the emission
            tg = UsdShade.Shader.Define(stage, f"/World/Looks/{name}/TexGlow")
            tg.CreateIdAttr("UsdUVTexture")
            tg.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(str(image))
            tg.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("sRGB")
            tg.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(rd.ConnectableAPI(), "result")
            tg.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(Gf.Vec4f(glow, glow, glow, 1.0))
            tg.CreateOutput("rgb", Sdf.ValueTypeNames.Float3)
        sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(tg.ConnectableAPI(), "rgb")
    if cutout:
        tx.CreateOutput("a", Sdf.ValueTypeNames.Float)
        sh.CreateInput("opacity", Sdf.ValueTypeNames.Float).ConnectToSource(tx.ConnectableAPI(), "a")
        sh.CreateInput("opacityThreshold", Sdf.ValueTypeNames.Float).Set(0.5)
    mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
    bind(m, mat)
    return m


def hide_glass(path):
    """SimReady frames carry an OmniGlass cover that reads as a black mirror at night: hide it."""
    root = stage.GetPrimAtPath(path)
    if not root.IsValid():
        return
    for p in Usd.PrimRange(root):
        if "glass" in p.GetName().lower():
            UsdGeom.Imageable(p).GetVisibilityAttr().Set("invisible") if p.IsA(UsdGeom.Imageable) else None


def disk(path, center, radius, height, material, segments=72):
    pts, faces = [], []
    for z in (0.0, height):
        pts.append((0, 0, z))
        for i in range(segments):
            a = 2 * math.pi * i / segments
            pts.append((radius * math.cos(a), radius * math.sin(a), z))
    n = segments + 1
    for i in range(segments):
        j = (i + 1) % segments
        faces.append([0, 1 + j, 1 + i])
        faces.append([n, n + 1 + i, n + 1 + j])
        faces.append([1 + i, 1 + j, n + 1 + j, n + 1 + i])
    m = mesh(path, pts, faces, material)
    m.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    return m


def bind(prim_or_geom, mat, stronger=False):
    p = prim_or_geom.GetPrim() if hasattr(prim_or_geom, "GetPrim") else prim_or_geom
    api = UsdShade.MaterialBindingAPI.Apply(p)
    if stronger:
        api.Bind(mat, UsdShade.Tokens.strongerThanDescendants)
    else:
        api.Bind(mat)


def box(path, center, size, material=None, yaw=0.0):
    c = UsdGeom.Cube.Define(stage, path)
    c.CreateSizeAttr(1.0)
    c.ClearXformOpOrder()
    c.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    if yaw:
        c.AddRotateZOp().Set(float(yaw))
    c.AddScaleOp().Set(Gf.Vec3f(*map(float, size)))
    if material is not None:
        bind(c, material)
    return c


def cyl(path, center, radius, height, axis="Z", material=None, rot_xyz=None):
    c = UsdGeom.Cylinder.Define(stage, path)
    c.CreateRadiusAttr(radius)
    c.CreateHeightAttr(height)
    c.CreateAxisAttr(axis)
    c.ClearXformOpOrder()
    c.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    if rot_xyz is not None:
        c.AddRotateXYZOp().Set(Gf.Vec3f(*map(float, rot_xyz)))
    if material is not None:
        bind(c, material)
    return c


def sphere(path, center, radius, material=None):
    s = UsdGeom.Sphere.Define(stage, path)
    s.CreateRadiusAttr(radius)
    s.ClearXformOpOrder()
    s.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    if material is not None:
        bind(s, material)
    return s


def cone(path, center, radius, height, material=None, rot_xyz=None):
    c = UsdGeom.Cone.Define(stage, path)
    c.CreateRadiusAttr(radius)
    c.CreateHeightAttr(height)
    c.CreateAxisAttr("Z")
    c.ClearXformOpOrder()
    c.AddTranslateOp().Set(Gf.Vec3d(*map(float, center)))
    if rot_xyz is not None:
        c.AddRotateXYZOp().Set(Gf.Vec3f(*map(float, rot_xyz)))
    if material is not None:
        bind(c, material)
    return c


def mesh(path, points, faces, material=None, normals=None):
    m = UsdGeom.Mesh.Define(stage, path)
    m.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, p)) for p in points]))
    m.CreateFaceVertexCountsAttr(Vt.IntArray([len(f) for f in faces]))
    m.CreateFaceVertexIndicesAttr(Vt.IntArray([i for f in faces for i in f]))
    m.CreateSubdivisionSchemeAttr("none")
    if material is not None:
        bind(m, material)
    return m


def light_xf(light, t, rot_xyz=None):
    x = UsdGeom.Xformable(light.GetPrim())
    x.ClearXformOpOrder()
    x.AddTranslateOp().Set(Gf.Vec3d(*map(float, t)))
    if rot_xyz is not None:
        x.AddRotateXYZOp().Set(Gf.Vec3f(*map(float, rot_xyz)))


# --------------------------------------------------------------------------- tree helpers
def tree_radius(z_world: float, theta: float) -> float:
    """Outer radius of the scaled spruce (m) at world height z and azimuth theta (bilinear in the table)."""
    env = ENVELOPE["env"]
    nz, nt = ENVELOPE["NZ"], ENVELOPE["NT"]
    z_cm = (z_world - TREE_STAND_H) / TREE_Z_SCALE
    fz = (z_cm - ENVELOPE["z0"]) / (ENVELOPE["z1"] - ENVELOPE["z0"]) * nz - 0.5
    th_local = (theta - math.radians(TREE_YAW) + math.pi) % (2 * math.pi) - math.pi
    ft = (th_local + math.pi) / (2 * math.pi) * nt - 0.5
    z0 = int(math.floor(fz))
    t0 = int(math.floor(ft))
    az, at = fz - z0, ft - t0
    def e(a, b):
        a = min(max(a, 0), nz - 1)
        return env[a][b % nt]
    r = ((1 - az) * ((1 - at) * e(z0, t0) + at * e(z0, t0 + 1)) +
         az * ((1 - at) * e(z0 + 1, t0) + at * e(z0 + 1, t0 + 1)))
    # smooth over azimuth a little: average with neighbours (avoid hanging into gaps)
    return r * TREE_XY_SCALE


def tree_surface(z, theta, inset=0.92):
    r = tree_radius(z, theta) * inset
    return np.array([TREE[0] + r * math.cos(theta), TREE[1] + r * math.sin(theta), z])


# --------------------------------------------------------------------------- room
def build_room():
    floor = mdl("OakPlanks", MAT / "Wood" / "Oak_Planks.mdl", scale=1.0)
    wallpaper = pbr("WallPaint", (0.72, 0.60, 0.50), rough=0.9)       # warm taupe
    wainscot = pbr("Wainscot", (0.93, 0.91, 0.86), rough=0.6)
    ceiling = pbr("Ceiling", (0.95, 0.94, 0.92), rough=0.95)
    x0, x1 = ROOM_X
    y0, y1 = ROOM_Y
    W, D = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    box("/World/Room/Floor", (cx, cy, -0.01), (W, D, 0.02), floor)
    box("/World/Room/BackWall", (cx, y1 + 0.05, CEIL_Z / 2), (W, 0.1, CEIL_Z), wallpaper)
    box("/World/Room/LeftWall", (x0 - 0.05, cy, CEIL_Z / 2), (0.1, D, CEIL_Z), wallpaper)
    box("/World/Room/RightWall", (x1 + 0.05, cy, CEIL_Z / 2), (0.1, D, CEIL_Z), wallpaper)
    box("/World/Room/Ceiling", (cx, cy, CEIL_Z + 0.05), (W, D, 0.1), ceiling)
    box("/World/Room/FrontWall", (cx, y0 - 0.05, CEIL_Z / 2), (W, 0.1, CEIL_Z), wallpaper)
    box("/World/Room/WainscotFront", (cx, y0 + 0.01, 0.45), (W, 0.02, 0.9), wainscot)
    # door in the front wall
    door = mdl("Walnut", MAT / "Wood" / "Walnut.mdl", scale=0.7)
    box("/World/Room/Door", (-1.6, y0 + 0.03, 1.02), (0.92, 0.04, 2.04), door)
    box("/World/Room/DoorFrame", (-1.6, y0 + 0.015, 1.06), (1.04, 0.02, 2.12), pbr("ChairRail", (0.98, 0.97, 0.94), rough=0.4))
    sphere("/World/Room/DoorKnob", (-1.95, y0 + 0.07, 1.0), 0.03, pbr("Brass", (0.80, 0.62, 0.30), 0.3, 1.0))
    build_wreath((-1.6, y0 + 0.08, 1.62), 0.22, facing=-1.0)
    build_wreath((ROOM_X[1] - 0.06, -1.2, 1.7), 0.26, facing=0.0)
    # wainscot panels + skirting along the walls
    box("/World/Room/WainscotBack", (cx, y1 - 0.01, 0.45), (W, 0.02, 0.9), wainscot)
    box("/World/Room/WainscotLeft", (x0 + 0.01, cy, 0.45), (0.02, D, 0.9), wainscot)
    box("/World/Room/WainscotRight", (x1 - 0.01, cy, 0.45), (0.02, D, 0.9), wainscot)
    rail = pbr("ChairRail", (0.98, 0.97, 0.94), rough=0.4)
    box("/World/Room/RailBack", (cx, y1 - 0.025, 0.91), (W, 0.03, 0.04), rail)
    box("/World/Room/RailLeft", (x0 + 0.025, cy, 0.91), (0.03, D, 0.04), rail)
    box("/World/Room/RailRight", (x1 - 0.025, cy, 0.91), (0.03, D, 0.04), rail)
    # crown moulding
    box("/World/Room/CrownBack", (cx, y1 - 0.04, CEIL_Z - 0.04), (W, 0.08, 0.08), rail)
    # window on the back wall (night outside) with snow on the sill
    wx, wz, ww, wh = 1.95, 1.55, 1.10, 1.25
    night = pbr("NightSky", (0.01, 0.015, 0.04), rough=0.1, emissive=(0.004, 0.008, 0.03))
    frame = pbr("WindowFrame", (0.96, 0.96, 0.95), rough=0.4)
    box("/World/Room/Window/Pane", (wx, y1 - 0.005, wz), (ww, 0.01, wh), night)
    for i, (dx, dz, sx, sz) in enumerate([(0, wh / 2, ww + 0.1, 0.06), (0, -wh / 2, ww + 0.1, 0.06),
                                         (-ww / 2, 0, 0.06, wh), (ww / 2, 0, 0.06, wh), (0, 0, 0.035, wh),
                                         (0, 0.05, ww, 0.035)]):
        box(f"/World/Room/Window/Frame_{i}", (wx + dx, y1 - 0.03, wz + dz), (sx, 0.05, sz), frame)
    star_m = pbr("SkyStar", (1, 1, 1), emissive=(1.0, 1.0, 0.9))
    srng = random.Random(3)
    for i in range(26):
        sx = wx + srng.uniform(-ww / 2 + 0.05, ww / 2 - 0.05)
        sz = wz + srng.uniform(-wh / 2 + 0.25, wh / 2 - 0.05)
        sphere(f"/World/Room/Window/Star_{i}", (sx, y1 - 0.012, sz), 0.003 + 0.003 * srng.random(), star_m)
    sphere("/World/Room/Window/Moon", (wx + 0.3, y1 - 0.011, wz + 0.4), 0.07, pbr("Moon", (1, 1, 0.9), emissive=(0.9, 0.9, 0.75)))
    # snow piled on the outside of the glass
    box("/World/Room/Window/SnowBand", (wx, y1 - 0.011, wz - wh / 2 + 0.07), (ww, 0.004, 0.12),
        pbr("SnowBand", (0.75, 0.8, 0.9), emissive=(0.12, 0.14, 0.2)))
    box("/World/Room/Window/Sill", (wx, y1 - 0.08, wz - wh / 2 - 0.04), (ww + 0.25, 0.18, 0.04), frame)
    snow = pbr("Snow", (0.97, 0.98, 1.0), rough=0.7)
    for i in range(4):   # snowflakes "stuck" on the glass corners
        box(f"/World/Room/Window/Snow_{i}", (wx - ww / 2 + 0.06 + i * 0.32, y1 - 0.012, wz - wh / 2 + 0.05),
            (0.28, 0.006, 0.05 + 0.02 * (i % 2)), snow)
    # curtains (linen)
    linen = mdl("LinenRed", MAT / "Textiles" / "Linen_Beige.mdl", scale=1.0)
    for i, sx in enumerate((-1, 1)):
        for k in range(5):
            box(f"/World/Room/Window/Curtain_{i}_{k}", (wx + sx * (ww / 2 + 0.16) + 0.035 * k * sx * 0.5,
                                                        y1 - 0.12 - 0.02 * (k % 2), 1.32),
                (0.07, 0.04, 2.25), linen)
    cyl("/World/Room/Window/Rod", (wx, y1 - 0.12, 2.48), 0.014, ww + 0.9, axis="X",
        material=pbr("Brass", (0.80, 0.62, 0.30), 0.3, 1.0))
    # snowy night outside: a dim backdrop behind the glass



def build_wreath(center, radius, facing=-1.0):
    """Fir wreath (ring of small green spheres) with berries and a red bow. facing: -1 front wall (+y normal),
    0 right wall (-x normal)."""
    fir = [pbr("WreathFir", (0.03, 0.20, 0.06), 0.8), pbr("WreathFir2", (0.05, 0.28, 0.08), 0.75)]
    berry = pbr("WreathBerry", (0.75, 0.02, 0.03), 0.2)
    bow = pbr("WreathBow", (0.80, 0.03, 0.05), 0.35, 0.1)
    cx, cy, cz = center
    name = f"/World/Wreaths/W{abs(hash(center)) % 10000}"
    def at(u, v, d=0.0):          # u: horizontal along the wall, v: vertical, d: out of the wall
        if facing == 0.0:
            return (cx - d, cy + u, cz + v)
        return (cx + u, cy + d, cz + v)
    for i in range(36):
        a = 2 * math.pi * i / 36
        for k, rr in enumerate((radius * 0.82, radius)):
            sphere(f"{name}/F{i}_{k}", at(rr * math.cos(a + 0.08 * k), rr * math.sin(a + 0.08 * k), 0.02 + 0.015 * k),
                   0.045 + 0.01 * (i % 2), fir[(i + k) % 2])
        if i % 4 == 0:
            sphere(f"{name}/B{i}", at(radius * 0.9 * math.cos(a + 0.2), radius * 0.9 * math.sin(a + 0.2), 0.07), 0.014, berry)
    for k, sx in enumerate((-1, 1)):
        sphere(f"{name}/Bow{k}", at(0.05 * sx, -radius - 0.01, 0.07), 0.04, bow)
        box(f"{name}/Tail{k}", at(0.03 * sx, -radius - 0.1, 0.06), (0.03, 0.02, 0.14) if facing != 0.0 else (0.02, 0.03, 0.14), bow)
    sphere(f"{name}/Knot", at(0.0, -radius - 0.01, 0.08), 0.025, bow)


def build_fireplace():
    brick = mdl("BrickRed", MAT / "Masonry" / "Brick_Wall_Red.mdl", scale=0.6)
    stone = pbr("MantelStone", (0.88, 0.86, 0.82), rough=0.55)
    soot = pbr("Soot", (0.03, 0.025, 0.02), rough=0.95)
    fx, y1 = FX, ROOM_Y[1]
    W, H, D = 1.60, 1.15, 0.38
    yc = y1 - D / 2
    # brick surround (left, right, top) around the firebox opening
    ow, oh = 0.78, 0.66
    box("/World/Fireplace/Left", (fx - (W + ow) / 4, yc, H / 2), ((W - ow) / 2, D, H), brick)
    box("/World/Fireplace/Right", (fx + (W + ow) / 4, yc, H / 2), ((W - ow) / 2, D, H), brick)
    box("/World/Fireplace/Top", (fx, yc, (H + oh) / 2), (ow, D, H - oh), brick)
    box("/World/Fireplace/Back", (fx, y1 - 0.02, oh / 2), (ow, 0.04, oh), soot)
    box("/World/Fireplace/Hearth", (fx, y1 - D - 0.1, 0.03), (W + 0.1, 0.24, 0.06), stone)
    box("/World/Fireplace/FireboxFloor", (fx, yc, 0.07), (ow, D, 0.02), soot)
    box("/World/Fireplace/Mantel", (fx, y1 - D / 2 - 0.05, H + 0.04), (W + 0.25, D + 0.12, 0.08), stone)
    # chimney breast up to the ceiling
    box("/World/Fireplace/Chimney", (fx, y1 - 0.12, (H + 0.08 + CEIL_Z) / 2), (W - 0.2, 0.24, CEIL_Z - H - 0.08), brick)
    # logs + flames
    wood = pbr("Logs", (0.25, 0.14, 0.07), rough=0.9)
    for i, (dx, dz, a) in enumerate([(-0.12, 0.13, 8), (0.12, 0.13, -8), (0.0, 0.2, 90)]):
        cyl(f"/World/Fireplace/Log_{i}", (fx + dx, yc - 0.02, dz), 0.045, 0.5,
            axis="X" if a != 90 else "Y", material=wood, rot_xyz=(0, 0, a if a != 90 else 0))
    flames = []
    for i in range(7):
        col = [(1.0, 0.32, 0.03), (1.0, 0.5, 0.06), (0.95, 0.2, 0.02)][i % 3]
        mat, inp = glow(f"Flame_{i % 3}", col, 120.0, base=(1.0, 0.35, 0.04))
        h = 0.18 + 0.08 * ((i * 37) % 5) / 4
        c = cone(f"/World/Fireplace/Flame_{i}", (fx - 0.24 + 0.08 * i, yc - 0.04 + 0.03 * (i % 2), 0.2 + h / 2),
                 0.035 + 0.01 * (i % 2), h, mat)
        flames.append((c, inp, h))
    return flames


# --------------------------------------------------------------------------- furniture (SimReady)
def build_furniture():
    R = "Residential"
    # couch on the left, facing the tree / room centre
    place("/World/Furniture/Couch", simready(f"{R}/Furnishing/Furniture_Couch_A01"), at=(-3.1, 0.55, 0), yaw_deg=-90)
    place("/World/Furniture/Rug", simready(f"{R}/Decor/Rugs/TextileDecor_Rug_A01"), at=(TABLE[0], TABLE[1], 0), yaw_deg=90,
          fit=("y", 1.9))
    place("/World/Furniture/CoffeeTable", simready(f"{R}/Furnishing/Tables/Furniture_CoffeeTable_A01"),
          at=(TABLE[0], TABLE[1], 0.012), yaw_deg=90)
    place("/World/Furniture/Armchair", simready(f"{R}/Furnishing/Sofa_Soft_B01"), at=(2.75, -0.65, 0), yaw_deg=135)
    place("/World/Furniture/Plant", simready(f"{R}/Decor/Decor_Plant_Big_Potted_C01"), at=(2.95, 2.55, 0))
    place("/World/Furniture/FloorLamp", FLOOR_LAMP_USD, at=(3.1, 0.55, 0), yaw_deg=180)
    # wall decor
    place("/World/Decor/Painting", simready(f"{R}/Decor/Decor_Painting_A01"), at=(FX, ROOM_Y[1] - 0.27, 1.55),
          yaw_deg=90, fit=("z", 0.62))
    hide_glass("/World/Decor/Painting")
    picture("/World/Decor/PaintingCanvas", (FX, ROOM_Y[1] - 0.27 - 0.019, 1.55 + 0.31), 0.60, 0.50,
            ROOT / "assets" / "textures" / "brand_lightbox.png", glow=1.35)
    build_branding()
    place("/World/Decor/WallClock", simready(f"{R}/Decor/Decor_WallClock_A01"), at=(ROOM_X[1] - 0.04, 1.6, 1.65),
          yaw_deg=90, fit=("z", 0.38))


def build_branding():
    """Get Set Robotics in the room: the lit sign on the left wall above the couch (with a soft light washing it)
    and the round rug in front of the tree. (The fireplace lightbox is the painting's canvas; the wagon's decals
    are in ReBotWagon.) Textures: scripts/make_brand_textures.py."""
    T = ROOT / "assets" / "textures"
    x = ROOM_X[0] + 0.035
    box("/World/Brand/WallSignBack", (x - 0.012, 0.55, 1.50), (0.03, 1.58, 0.54), pbr("SignFrame", (0.86, 0.80, 0.70), 0.35, 0.6))
    picture("/World/Brand/WallSign", (x + 0.004, 0.55, 1.50), 1.5, 0.4625, T / "brand_wall_sign.png", facing="+x", glow=1.6)
    wash = UsdLux.RectLight.Define(stage, "/World/Lights/SignWash")
    wash.CreateWidthAttr(0.3)
    wash.CreateHeightAttr(1.6)
    wash.CreateIntensityAttr(1200.0)
    wash.CreateColorTemperatureAttr(4200.0)
    wash.CreateEnableColorTemperatureAttr(True)
    light_xf(wash, (x + 0.9, 0.55, 2.15), rot_xyz=(0, 61, 0))      # aims down-left at the sign
    wash.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool).Set(False)
    picture("/World/Brand/Rug", (TREE[0], -0.72, 0.004), 1.15, 1.15, T / "brand_rug.png", facing="up", glow=0.0,
            cutout=True, rough=0.95)


def build_table_and_mantel_props():
    R = "Residential"
    # SimReady coffee-table top height measured at build time
    top = table_top("/World/Furniture/CoffeeTable", default=0.42)
    cx, cy = TABLE
    place("/World/Props/Mug_0", simready(f"{R}/Kitchen/Dishware/Dishware_Mug_Vintage_A01"), at=(cx - 0.22, cy + 0.05, top))
    place("/World/Props/Mug_1", simready(f"{R}/Kitchen/Dishware/Dishware_Mug_Vintage_A01"), at=(cx + 0.18, cy + 0.12, top), yaw_deg=140)
    place("/World/Props/Plate", simready(f"{R}/Kitchen/Dishware/Dishware_Plate_Small_B01"), at=(cx - 0.05, cy, top))
    cookie = pbr("Cookie", (0.70, 0.45, 0.20), rough=0.8)
    icing = pbr("Icing", (0.95, 0.95, 0.92), rough=0.5)
    for i in range(5):
        a = i * 2 * math.pi / 5
        cyl(f"/World/Props/Cookie_{i}", (cx - 0.05 + 0.055 * math.cos(a), cy + 0.055 * math.sin(a), top + 0.02),
            0.028, 0.009, material=cookie)
        cyl(f"/World/Props/CookieIcing_{i}", (cx - 0.05 + 0.055 * math.cos(a), cy + 0.055 * math.sin(a), top + 0.025),
            0.018, 0.002, material=icing)
    place("/World/Props/Book", simready(f"{R}/Personal_Items/Decor_Book_B02"), at=(cx - 0.2, cy + 0.25, top), yaw_deg=20)
    place("/World/Props/Rubik", simready(f"{R}/Recreation/Toys/Toys_RubiksCube_A01"), at=(cx - 0.22, cy - 0.25, top), yaw_deg=30)
    # mantel: candles, photo frames, vase
    my = ROOM_Y[1] - 0.24
    mz = 1.15 + 0.08
    cand = "Lighting/Residential/Candles"
    for i, (name, dx) in enumerate([("Decor_Candle_A01", -0.62), ("Decor_Candle_C01", -0.5), ("Decor_Candle_F01", 0.52),
                                    ("Decor_Candle_A01", 0.64)]):
        place(f"/World/Mantel/Candle_{i}", simready_any(f"{cand}/{name}"), at=(FX + dx, my, mz))
    for k, (dx, photo) in enumerate(((-0.32, "photo_ducks.png"), (0.33, "photo_wagon.png"))):
        place(f"/World/Mantel/Frame_{k}", simready(f"{R}/Decor/Decor_Photoframe_B02"), at=(FX + dx, my - 0.03, mz),
              yaw_deg=90)
        hide_glass(f"/World/Mantel/Frame_{k}")
        if (ROOT / "assets" / "textures" / photo).exists():
            picture(f"/World/Mantel/Photo_{k}", (FX + dx, my - 0.03 - 0.0135, mz + 0.1615), 0.17, 0.25,
                    ROOT / "assets" / "textures" / photo)
    place("/World/Mantel/Vase", simready(f"{R}/Decor/Decor_Vase_A01"), at=(FX, my, mz))
    # tea lights on the hearth
    for k in range(3):
        place(f"/World/Mantel/TeaLight_{k}", simready_any(f"{cand}/Lighting_Candles_Tea_A01"),
              at=(FX - 0.7 + 0.08 * k, ROOM_Y[1] - 0.47, 0.06))


def simready_any(rel):
    p = SR6 / rel
    if not p.exists():
        return None
    for ver in sorted([d for d in p.iterdir() if d.is_dir()], reverse=True):
        mains = sorted(q for q in ver.iterdir() if q.name.startswith("sm_") and q.suffix in (".usd", ".usda"))
        if mains:
            return mains[0]
    return None


def table_top(path, default):
    prim = stage.GetPrimAtPath(path)
    if not prim.IsValid():
        return default
    r = UsdGeom.BBoxCache(0, ["default", "render"]).ComputeWorldBound(prim).ComputeAlignedRange()
    return float(r.GetMax()[2])


# --------------------------------------------------------------------------- stockings
def build_stockings():
    reds = [pbr("StockingRed", (0.70, 0.04, 0.05), 0.8), pbr("StockingGreen", (0.05, 0.38, 0.12), 0.8),
            pbr("StockingRed", (0.70, 0.04, 0.05), 0.8)]
    cuff = pbr("StockingCuff", (0.97, 0.97, 0.95), 0.95)
    y = ROOM_Y[1] - 0.38 - 0.07
    for i, dx in enumerate((-0.45, 0.0, 0.45)):
        x = FX + dx
        box(f"/World/Stockings/S{i}/Leg", (x, y, 0.98), (0.11, 0.035, 0.24), reds[i])
        box(f"/World/Stockings/S{i}/Foot", (x + 0.05, y, 0.88), (0.2, 0.035, 0.09), reds[i])
        box(f"/World/Stockings/S{i}/Cuff", (x, y - 0.005, 1.1), (0.13, 0.045, 0.06), cuff)
        cyl(f"/World/Stockings/S{i}/Hook", (x, y + 0.03, 1.15), 0.006, 0.05, axis="Y",
            material=pbr("Brass", (0.80, 0.62, 0.30), 0.3, 1.0))


# --------------------------------------------------------------------------- tree + decorations
def build_tree():
    stand = pbr("TreeStandRed", (0.55, 0.03, 0.04), 0.35)
    gold = pbr("Gold", (0.95, 0.72, 0.30), 0.22, 1.0)
    cyl("/World/Tree/Stand", (TREE[0], TREE[1], TREE_STAND_H / 2), 0.16, TREE_STAND_H, material=stand)
    cyl("/World/Tree/StandRim", (TREE[0], TREE[1], TREE_STAND_H - 0.01), 0.168, 0.02, material=gold)
    # tree skirt: red felt disk with a white fluffy rim
    disk("/World/Tree/Skirt", (TREE[0], TREE[1], 0.0), 0.80, 0.013, pbr("SkirtRed", (0.55, 0.02, 0.03), 0.95))
    disk("/World/Tree/SkirtRim", (TREE[0], TREE[1], 0.0), 0.86, 0.009, pbr("SkirtRim", (0.96, 0.96, 0.94), 1.0))
    t = xform("/World/Tree/Spruce", (TREE[0], TREE[1], TREE_STAND_H), TREE_YAW,
              (TREE_XY_SCALE, TREE_XY_SCALE, TREE_Z_SCALE))
    t.GetPrim().GetReferences().AddReference(str(TREE_USD))


def build_ornaments(rng):
    cols = [("BaubleRed", (0.75, 0.02, 0.03), 0.18, 0.6), ("BaubleGold", (0.95, 0.70, 0.25), 0.15, 1.0),
            ("BaubleSilver", (0.85, 0.86, 0.9), 0.08, 1.0), ("BaubleBlue", (0.05, 0.15, 0.65), 0.15, 0.5),
            ("BaubleGreen", (0.05, 0.45, 0.15), 0.2, 0.4)]
    mats = [pbr(n, c, r, m) for n, c, r, m in cols]
    cap = pbr("BaubleCap", (0.85, 0.75, 0.45), 0.3, 1.0)
    z_lo, z_hi = TREE_STAND_H + 0.25, TREE_H - 0.30
    n = 0
    # golden-angle spiral gives an even spread
    for i in range(78):
        f = (i + 0.5) / 78
        z = z_lo + (z_hi - z_lo) * (1 - math.sqrt(1 - f))  # more baubles at the wide bottom
        th = (i * 2.39996 + rng.uniform(-0.2, 0.2)) % (2 * math.pi) - math.pi
        r = 0.028 + 0.016 * rng.random() * (1 - f * 0.6)
        p = tree_surface(z, th, inset=0.86)
        k = i % len(mats)
        sphere(f"/World/Tree/Ornaments/B{n}", p, r, mats[k])
        cyl(f"/World/Tree/Ornaments/B{n}_cap", p + np.array([0, 0, r]), r * 0.3, r * 0.35, material=cap)
        n += 1
    # candy canes
    cane_w = pbr("CaneWhite", (0.96, 0.96, 0.95), 0.3)
    cane_r = pbr("CaneRed", (0.8, 0.03, 0.05), 0.3)
    for i in range(10):
        th = -math.pi + i * 2 * math.pi / 10 + 0.3
        z = TREE_STAND_H + 0.5 + 0.12 * (i % 4)
        p = tree_surface(z, th, inset=0.9)
        for s in range(6):
            cyl(f"/World/Tree/Canes/C{i}_{s}", p + np.array([0, 0, -0.06 + 0.02 * s]), 0.007, 0.02,
                material=cane_r if s % 2 else cane_w)
        for s in range(5):
            a = math.pi * s / 4
            cyl(f"/World/Tree/Canes/C{i}_h{s}", p + np.array([0.022 * (1 - math.cos(a)) * math.cos(th),
                                                              0.022 * (1 - math.cos(a)) * math.sin(th),
                                                              0.06 + 0.022 * math.sin(a)]), 0.007, 0.012,
                material=cane_r if s % 2 else cane_w)
    print(f"[christmas] {n} baubles", flush=True)


def build_star():
    """Five-pointed extruded star on the tree top, emissive gold, with a warm point light."""
    top = np.array([TREE[0], TREE[1], TREE_H + 0.06])
    R, r, th = 0.13, 0.055, 0.03
    pts = []
    for zf in (-th / 2, th / 2):
        pts.append((0.0, zf, 0.0))  # centre
        for i in range(10):
            a = math.pi / 2 + i * math.pi / 5
            rad = R if i % 2 == 0 else r
            pts.append((rad * math.cos(a), zf, rad * math.sin(a)))
    faces = []
    for i in range(10):   # front/back fans
        faces.append([0, 1 + i, 1 + (i + 1) % 10])
        faces.append([11, 12 + (i + 1) % 10, 12 + i])
        faces.append([1 + i, 12 + i, 12 + (i + 1) % 10, 1 + (i + 1) % 10])   # sides
    mat, inp = glow("StarGold", (1.0, 0.78, 0.30), 6000.0, base=(1.0, 0.8, 0.35))
    xform("/World/Tree/Star", top, 0.0)
    mesh("/World/Tree/Star/Mesh", pts, faces, mat)
    sl = UsdLux.SphereLight.Define(stage, "/World/Tree/Star/Light")
    sl.CreateRadiusAttr(0.05)
    sl.CreateIntensityAttr(25000.0)
    sl.CreateColorAttr(Gf.Vec3f(1.0, 0.8, 0.45))
    return inp, sl


def build_serial_lights(rng):
    """Spiral string of bulbs on the branch tips + a garland on the mantel. Returns animation handles."""
    palette = [(1.0, 0.12, 0.08), (0.10, 1.0, 0.25), (0.15, 0.35, 1.0), (1.0, 0.75, 0.15), (1.0, 0.92, 0.75)]
    NPH = 4
    groups = {}
    for c in range(len(palette)):
        for ph in range(NPH):
            groups[(c, ph)] = glow(f"Bulb_{c}_{ph}", palette[c], 5000.0, base=(0.9, 0.9, 0.9), rough=0.15)
    wire = pbr("LightWire", (0.02, 0.12, 0.04), 0.6)
    turns, nb = 7.5, 230
    z_lo, z_hi = TREE_STAND_H + 0.12, TREE_H - 0.18
    pts, bulbs = [], []
    for i in range(nb * 4):
        f = i / (nb * 4 - 1)
        z = z_lo + (z_hi - z_lo) * f
        th = (2 * math.pi * turns * f) % (2 * math.pi) - math.pi
        p = tree_surface(z, th, inset=0.95)
        pts.append(p)
        if i % 4 == 0:
            bulbs.append(p)
    curve = UsdGeom.BasisCurves.Define(stage, "/World/Tree/Lights/Wire")
    curve.CreateTypeAttr("linear")
    curve.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*map(float, p)) for p in pts]))
    curve.CreateCurveVertexCountsAttr(Vt.IntArray([len(pts)]))
    curve.CreateWidthsAttr(Vt.FloatArray([0.004]))
    bind(curve, wire)
    for i, p in enumerate(bulbs):
        c, ph = i % len(palette), (i // len(palette)) % NPH
        s = sphere(f"/World/Tree/Lights/Bulb_{i}", p, 0.012, groups[(c, ph)][0])
        s.AddScaleOp().Set(Gf.Vec3f(1.0, 1.0, 1.35))
    # mantel garland (green fir rope + bulbs)
    fir = pbr("GarlandFir", (0.04, 0.22, 0.07), 0.85)
    my = ROOM_Y[1] - 0.44
    gpts = []
    for i in range(80):
        f = i / 79
        x = FX - 0.95 + 1.9 * f
        z = 1.17 - 0.09 * abs(math.sin(math.pi * 4 * f))
        gpts.append((x, my, z))
    g = UsdGeom.BasisCurves.Define(stage, "/World/Mantel/Garland")
    g.CreateTypeAttr("linear")
    g.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(*p) for p in gpts]))
    g.CreateCurveVertexCountsAttr(Vt.IntArray([len(gpts)]))
    g.CreateWidthsAttr(Vt.FloatArray([0.05]))
    bind(g, fir)
    for i in range(0, 80, 3):
        c, ph = (i // 3) % len(palette), ((i // 3) // len(palette)) % NPH
        sphere(f"/World/Mantel/GarlandBulb_{i}", np.array(gpts[i]) + np.array([0, -0.03, -0.01]), 0.011,
               groups[(c, ph)][0])
    # a few real (coloured) lights inside the branches so the string lights the tree and the floor
    lights = []
    for i in range(10):
        z = z_lo + 0.1 + (z_hi - z_lo - 0.4) * i / 9
        th = i * 2.4 % (2 * math.pi) - math.pi
        p = tree_surface(z, th, inset=0.75)
        col = palette[i % len(palette)]
        sl = UsdLux.SphereLight.Define(stage, f"/World/Tree/Lights/Glow_{i}")
        sl.CreateRadiusAttr(0.04)
        sl.CreateIntensityAttr(9000.0)
        sl.CreateColorAttr(Gf.Vec3f(*col))
        light_xf(sl, p)
        lights.append((sl, i % len(palette)))
    print(f"[christmas] {len(bulbs)} tree bulbs, {len(range(0, 80, 3))} garland bulbs", flush=True)
    return {"groups": groups, "lights": lights, "palette": palette, "nph": NPH}


def build_gifts(rng):
    wraps = [((0.75, 0.05, 0.06), (0.95, 0.80, 0.30)), ((0.05, 0.40, 0.15), (0.95, 0.10, 0.10)),
             ((0.10, 0.20, 0.60), (0.95, 0.95, 0.95)), ((0.95, 0.93, 0.88), (0.80, 0.05, 0.05)),
             ((0.90, 0.70, 0.20), (0.10, 0.35, 0.15)), ((0.55, 0.10, 0.45), (0.95, 0.85, 0.40))]
    spots = [(0.62, -2.1, 0.30, 0.22, 0.20), (0.58, -1.55, 0.22, 0.22, 0.16), (0.66, -0.95, 0.36, 0.28, 0.14),
             (0.55, -0.3, 0.2, 0.2, 0.26), (0.64, 0.5, 0.26, 0.20, 0.18), (0.6, 1.25, 0.32, 0.25, 0.22),
             (0.55, 2.0, 0.2, 0.18, 0.12), (0.45, -1.2, 0.16, 0.16, 0.12), (0.42, 0.95, 0.18, 0.14, 0.1)]
    for i, (r, th, sx, sy, sz) in enumerate(spots):
        paper, ribbon = wraps[i % len(wraps)]
        x, y = TREE[0] + r * math.cos(th), TREE[1] + r * math.sin(th)
        yaw = math.degrees(th) + rng.uniform(-20, 20)
        root = f"/World/Gifts/G{i}"
        xform(root, (x, y, 0.012), yaw)
        pm = pbr(f"Wrap_{i % len(wraps)}", paper, 0.55)
        rm = pbr(f"Ribbon_{i % len(wraps)}", ribbon, 0.3, 0.3)
        box(f"{root}/Box", (0, 0, sz / 2), (sx, sy, sz), pm)
        box(f"{root}/RibbonA", (0, 0, sz / 2), (sx + 0.004, 0.025, sz + 0.004), rm)
        box(f"{root}/RibbonB", (0, 0, sz / 2), (0.025, sy + 0.004, sz + 0.004), rm)
        for k, a in enumerate((35, -35)):
            cyl(f"{root}/Bow_{k}", (0.025 * (1 if k else -1), 0, sz + 0.018), 0.022, 0.012, axis="Y",
                    material=rm, rot_xyz=(0, 0, a))


def gift_box(root, size, paper, ribbon):
    pm = pbr(f"HeldWrap", paper, 0.5)
    rm = pbr(f"HeldRibbon", ribbon, 0.3, 0.3)
    box(f"{root}/Box", (0, 0, 0), (size, size, size), pm)
    box(f"{root}/RibbonA", (0, 0, 0), (size + 0.003, 0.012, size + 0.003), rm)
    box(f"{root}/RibbonB", (0, 0, 0), (0.012, size + 0.003, size + 0.003), rm)
    sphere(f"{root}/Bow", (0, 0, size / 2 + 0.008), 0.012, rm)


# --------------------------------------------------------------------------- lights + cameras
def build_lights():
    dome = UsdLux.DomeLight.Define(stage, "/World/Lights/Dome")
    dome.CreateIntensityAttr(140.0)
    dome.CreateColorAttr(Gf.Vec3f(0.55, 0.65, 1.0))
    # warm ceiling fill (cosy evening)
    for i, (x, y) in enumerate([(-1.6, 0.4), (1.5, 0.4), (0.3, -1.4), (0.3, 2.0)]):
        l = UsdLux.RectLight.Define(stage, f"/World/Lights/CeilingFill_{i}")
        l.CreateWidthAttr(0.8)
        l.CreateHeightAttr(0.8)
        l.CreateIntensityAttr(5500.0)
        l.CreateColorTemperatureAttr(2900.0)
        l.CreateEnableColorTemperatureAttr(True)
        light_xf(l, (x, y, CEIL_Z - 0.01))
    lamp = UsdLux.SphereLight.Define(stage, "/World/Lights/FloorLamp")
    lamp.CreateRadiusAttr(0.09)
    lamp.CreateIntensityAttr(30000.0)
    lamp.CreateColorTemperatureAttr(2700.0)
    lamp.CreateEnableColorTemperatureAttr(True)
    light_xf(lamp, (3.1, 0.55, 1.5))
    fire = UsdLux.RectLight.Define(stage, "/World/Lights/Fire")
    fire.CreateWidthAttr(0.6)
    fire.CreateHeightAttr(0.35)
    fire.CreateIntensityAttr(15000.0)
    fire.CreateColorAttr(Gf.Vec3f(1.0, 0.5, 0.15))
    light_xf(fire, (FX, ROOM_Y[1] - 0.25, 0.3), rot_xyz=(90, 0, 0))   # faces -y (into the room)
    key = UsdLux.RectLight.Define(stage, "/World/Lights/SoftKey")
    key.CreateWidthAttr(1.5)
    key.CreateHeightAttr(1.0)
    key.CreateIntensityAttr(1800.0)
    key.CreateColorTemperatureAttr(3300.0)
    key.CreateEnableColorTemperatureAttr(True)
    light_xf(key, (0.6, -2.6, 2.3), rot_xyz=(65, 0, 0))   # from the camera side, aimed at the tree
    moon = UsdLux.RectLight.Define(stage, "/World/Lights/Moonlight")
    moon.CreateWidthAttr(1.0)
    moon.CreateHeightAttr(1.1)
    moon.CreateIntensityAttr(900.0)
    moon.CreateColorAttr(Gf.Vec3f(0.6, 0.72, 1.0))
    light_xf(moon, (1.95, ROOM_Y[1] - 0.15, 1.55), rot_xyz=(90, 0, 0))
    # area lights are only for illumination: do not show them as bright rectangles in the image
    for p in stage.GetPrimAtPath("/World/Lights").GetChildren():
        p.CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool).Set(False)
    return fire


def look_at_camera(path, eye, target, focal=24.0):
    cam = UsdGeom.Camera.Define(stage, path)
    cam.CreateFocalLengthAttr(focal)
    cam.CreateHorizontalApertureAttr(36.0)
    cam.CreateVerticalApertureAttr(20.25)
    cam.CreateClippingRangeAttr(Gf.Vec2f(0.01, 100.0))
    set_look(cam, eye, target)
    return cam


def set_look(cam, eye, target):
    m = Gf.Matrix4d().SetLookAt(Gf.Vec3d(*map(float, eye)), Gf.Vec3d(*map(float, target)), Gf.Vec3d(0, 0, 1)).GetInverse()
    x = UsdGeom.Xformable(cam.GetPrim())
    ops = x.GetOrderedXformOps()
    if not ops:
        x.ClearXformOpOrder()
        ops = [x.AddTransformOp()]
    ops[0].Set(m)


MAIN_EYE, MAIN_TGT = (0.55, -2.55, 1.35), (0.35, 0.95, 0.75)
LOW_EYE, LOW_TGT = (1.6, -1.2, 0.45), (0.3, 0.9, 0.35)


class Tour:
    """Cinematic camera: establishing shot -> ducks -> LeKiwi -> reBot wagon -> orbit (loops every 50 s)."""
    SHOTS = [(0.0, "wide"), (9.0, "ducks"), (19.0, "kiwi"), (29.0, "wagon"), (39.0, "orbit")]
    PERIOD = 50.0

    def __init__(self, robots):
        self.r = robots
        self.eye = None
        self.tgt = None

    def follow(self, xy_heading, dist, height, tz, side=1.0, ahead=0.25):
        x, y, hd = xy_heading
        out = np.array([x - TREE[0], y - TREE[1]])
        out /= max(1e-6, np.linalg.norm(out))
        fwd = np.array([math.cos(hd), math.sin(hd)])
        e = np.array([x, y]) + out * dist * side + fwd * ahead * dist
        return (e[0], e[1], height), (x + fwd[0] * 0.05, y + fwd[1] * 0.05, tz)

    def target(self, t):
        tl = t % self.PERIOD
        shot = [n for t0, n in self.SHOTS if tl >= t0][-1]
        t0 = [t0 for t0, n in self.SHOTS if n == shot][0]
        u = tl - t0
        if shot == "wide":
            k = u / 9.0
            eye = (0.55 - 0.3 * k, -2.65 + 0.8 * k, 1.45 - 0.35 * k)
            return eye, (0.35, 0.85, 0.85 - 0.15 * k)
        if shot == "ducks":
            d = self.r["ducks"].pos[1]
            return self.follow(d, 0.75, 0.30, 0.14, ahead=0.6)
        if shot == "kiwi":
            return self.follow(self.r["kiwi"].pos, 0.25, 0.6, 0.22, ahead=3.6)
        if shot == "wagon":
            return self.follow(self.r["wagon"].pos, 1.15, 0.85, 0.45, ahead=0.5)
        return orbit_pose(u * 1.2)

    @staticmethod
    def safe(e):
        """Keep the camera in open floor space (not in furniture or walls)."""
        e = np.array(e, float)
        v = e[:2] - TREE
        r = np.linalg.norm(v)
        if r > 2.2:
            e[:2] = TREE + v / r * 2.2
        e[0] = min(max(e[0], ROOM_X[0] + 0.4), ROOM_X[1] - 0.4)
        e[1] = min(max(e[1], ROOM_Y[0] + 0.3), 2.2)
        if e[0] < -1.6 and -0.3 < e[1] < 1.4:      # over the coffee table / couch: stay above them
            e[2] = max(e[2], 0.9)
        return e

    def update(self, t, dt, cam):
        e, g = self.target(t)
        e, g = self.safe(e), np.array(g, float)
        cut = self.eye is None or any(abs((t % self.PERIOD) - t0) < dt * 0.5 for t0, _ in self.SHOTS)
        if cut:
            self.eye, self.tgt = e, g
        else:
            a = 1.0 - math.exp(-dt / 0.35)          # smooth follow
            self.eye = self.eye + a * (e - self.eye)
            self.tgt = self.tgt + a * (g - self.tgt)
        set_look(cam, self.eye, self.tgt)


class AdCam(Tour):
    """The Christmas advert's camera (AD_LEN s), cut on the music's bars (BPM above, scripts/make_ad.py):
    wide push-in -> ducks -> LeKiwi -> reBot wagon -> Reachy Minis singing -> Cosmo Owl's presents -> finale."""
    SHOTS = ([(0, "wide"), (2, "ducks"), (4, "kiwi"), (6, "wagon"), (8, "reachy"), (10, "cosmo"), (14, "finale")]
             if ARGS.version == 1 else
             [(0, "wide"), (2, "ducks"), (4, "kiwi"), (6, "wagon"), (8, "reachy"), (10, "xle"), (12, "jetsons"),
              (14, "bench"), (18, "omx"), (21, "cosmo"), (25, "finale")])
    FOCAL = {"wide": 20.0, "ducks": 24.0, "kiwi": 24.0, "wagon": 24.0, "reachy": 28.0, "cosmo": 24.0, "finale": 17.0,
             "xle": 26.0, "jetsons": 30.0, "bench": 24.0, "omx": 28.0}

    def shot(self, t):
        b = (t % AD_LEN) / BAR
        i = max(k for k, (b0, _) in enumerate(self.SHOTS) if b >= b0)
        b0, name = self.SHOTS[i]
        b1 = self.SHOTS[i + 1][0] if i + 1 < len(self.SHOTS) else AD_BARS
        return name, (b - b0) / (b1 - b0), b0 * BAR

    def target(self, t):
        name, k, _ = self.shot(t)
        if name == "wide":
            return (0.75 - 0.35 * k, -2.65 + 0.75 * k, 1.55 - 0.35 * k), (0.35, 0.85, 0.95 - 0.15 * k)
        if name == "ducks":
            return self.follow(self.r["ducks"].pos[1], 0.75, 0.30, 0.14, ahead=0.6)
        if name == "kiwi":
            return self.follow(self.r["kiwi"].pos, 0.25, 0.6, 0.22, ahead=3.6)
        if name == "wagon":
            return self.follow(self.r["wagon"].pos, 1.15, 0.85, 0.45, ahead=0.5)
        if name == "reachy":
            a, b = (np.array(r.pos) for r in self.r["reachy"])
            c = (a + b) / 2
            eye = (c[0] + 0.95 - 0.1 * k, c[1] - 0.12 + 0.24 * k, c[2] + 0.2)
            return eye, (c[0], c[1], c[2] + 0.33)          # tilted up a little: the wall sign shows behind them
        if name == "xle":
            x, y = XLE_POS
            return (x - 0.78 + 0.12 * k, y - 1.15 + 0.06 * k, 1.18), (x, y, 0.95)
        if name == "jetsons":
            bx, by = BENCH
            c = bx - 0.82
            return (c - 0.32 + 0.6 * k, by - 0.58, BENCH_H + 0.26 - 0.04 * k), (c - 0.02 + 0.06 * k, by - 0.05, BENCH_H + 0.03)
        if name == "bench":
            bx, by = BENCH
            return (bx - 0.25 - 0.15 * k, by - 0.78 + 0.1 * k, BENCH_H + 0.38 - 0.05 * k), (bx - 0.08, by + 0.02, BENCH_H + 0.14)
        if name == "omx":
            bx, by = BENCH
            c = bx + 0.8
            return (c - 0.3 + 0.25 * k, by - 0.68 + 0.08 * k, BENCH_H + 0.34 - 0.04 * k), (c + 0.02, by, BENCH_H + 0.1)
        if name == "cosmo":
            P = self.r["cosmo"].P
            eye = P @ np.array([0.28 - 0.2 * k, -1.08 + 0.1 * k, 0.02 - 0.03 * k, 1.0])
            tgt = P @ np.array([0.0, -0.2, -0.2 + 0.07 * min(1, 2 * k), 1.0])
            return tuple(eye[:3]), tuple(tgt[:3])
        u = _smooth(k * 1.6)
        return (0.95 + 0.25 * u, -1.75 - 0.85 * u, 0.95 + 0.7 * u), (-0.35 - 0.25 * u, 0.35 - 0.05 * u, 0.55 + 0.15 * u)

    def update(self, t, dt, cam):
        e, g = self.target(t)
        e, g = np.array(e, float), np.array(g, float)
        name, k, t0 = self.shot(t)
        follow = name in ("ducks", "kiwi", "wagon")
        if self.eye is None or not follow or abs((t % AD_LEN) - t0) < dt * 0.5:
            self.eye, self.tgt = e, g
        else:
            a = 1.0 - math.exp(-dt / 0.35)
            self.eye = self.eye + a * (e - self.eye)
            self.tgt = self.tgt + a * (g - self.tgt)
        cam.GetFocalLengthAttr().Set(self.FOCAL[name])
        set_look(cam, self.eye, self.tgt)


def orbit_pose(t):
    a = -math.pi / 2 + 0.55 * math.sin(2 * math.pi * t / 40.0)
    r = 3.0 - 0.5 * math.sin(2 * math.pi * t / 20.0) ** 2
    h = 1.05 + 0.25 * math.cos(2 * math.pi * t / 40.0)
    eye = (TREE[0] + r * math.cos(a), TREE[1] + r * math.sin(a), h)
    eye = (eye[0], max(eye[1], ROOM_Y[0] + 0.2), eye[2])
    return eye, (TREE[0], TREE[1], 0.65)


# --------------------------------------------------------------------------- robots
def disable_physics(root_path):
    """Robots are kinematic puppets: switch off any rigid bodies / joints / articulations under them."""
    for p in Usd.PrimRange(stage.GetPrimAtPath(root_path), Usd.TraverseInstanceProxies()):
        if p.IsInstanceProxy():
            continue
        if p.HasAPI(UsdPhysics.RigidBodyAPI):
            p.CreateAttribute("physics:rigidBodyEnabled", Sdf.ValueTypeNames.Bool).Set(False)
        if p.IsA(UsdPhysics.Joint):
            p.CreateAttribute("physics:jointEnabled", Sdf.ValueTypeNames.Bool).Set(False)
        if p.HasAPI(UsdPhysics.CollisionAPI):
            p.CreateAttribute("physics:collisionEnabled", Sdf.ValueTypeNames.Bool).Set(False)
        if p.HasAPI(UsdPhysics.ArticulationRootAPI):
            p.RemoveAPI(UsdPhysics.ArticulationRootAPI)


class Ducks:
    N = 3

    def __init__(self):
        self.p = []
        self.heads = []
        self.trunk = "Geometry/trunk_base"
        for i in range(self.N):
            path = f"/World/Robots/Duck_{i}"
            x = UsdGeom.Xform.Define(stage, path)
            x.GetPrim().GetReferences().AddReference(str(DUCK_USD))
            disable_physics(path)
            self.p.append(Puppet(stage, path, str(DUCK_USD)))
        self.T0 = self.p[0].authored[self.trunk]
        self.fwd = np.array(GAIT["forward_in_trunk"])
        self.table = GAIT["table"]
        self.cycle = GAIT["period"] * GAIT["speed"]
        self.h = GAIT["trunk_height"] - GAIT["crouch"]
        self.spacing = 0.42
        self.hat_done = False
        self.pos = [(0.0, 0.0, 0.0)] * self.N

    def q_at(self, phase, t, i):
        n = len(self.table)
        f = phase * n
        a = int(f) % n
        b = (a + 1) % n
        w = f - int(f)
        q = {k: (1 - w) * self.table[a][k] + w * self.table[b][k] for k in self.table[a]}
        st = GAIT["stand"]
        q["neck_pitch"] = st["neck_pitch"] + 0.05 * math.sin(4 * math.pi * phase)
        q["head_pitch"] = st["head_pitch"] - 0.05 * math.sin(4 * math.pi * phase)
        # look around now and then (each duck its own rhythm), glancing at the tree
        q["head_yaw"] = 0.55 * math.sin(0.45 * t + 1.7 * i) * (0.5 + 0.5 * math.sin(0.23 * t + i))
        q["head_roll"] = 0.18 * math.sin(0.9 * t + 2.1 * i)
        return q

    def update(self, t, dance=None):
        """t: the ducks' own clock (walking). dance: global time while dancing in place, else None."""
        for i, pup in enumerate(self.p):
            s = GAIT["speed"] * t + i * self.spacing          # arc length travelled (m)
            ang = s / DUCK_R + 0.9                              # counter-clockwise around the tree
            pos = np.array([TREE[0] + DUCK_R * math.cos(ang), TREE[1] + DUCK_R * math.sin(ang)])
            heading = ang + math.pi / 2
            phase = (s / self.cycle) % 1.0
            q = self.q_at(phase, t, i)
            bob = GAIT["bob"] * math.cos(4 * math.pi * phase)
            if dance is not None:                               # dance in place on the 140 BPM beat
                b = dance / BEAT + 0.5 * i
                q = dict(GAIT["stand"])
                q["neck_pitch"] += 0.28 * (0.5 + 0.5 * math.cos(2 * math.pi * b))
                q["head_pitch"] -= 0.18 * (0.5 + 0.5 * math.cos(2 * math.pi * b))
                q["head_roll"] = 0.32 * math.sin(math.pi * b)
                q["head_yaw"] = 0.35 * math.sin(math.pi * b / 2)
                hop = 0.5 + 0.5 * math.cos(2 * math.pi * b)
                q["left_hip_pitch"] -= 0.12 * hop
                q["right_hip_pitch"] += 0.12 * hop
                q["left_knee"] -= 0.25 * hop
                q["right_knee"] += 0.25 * hop
                q["left_ankle"] += 0.13 * hop
                q["right_ankle"] -= 0.13 * hop
                bob = -0.012 * hop + 0.010 * max(0.0, math.sin(math.pi * b)) ** 8
                heading += 0.55 * math.sin(math.pi * b / 2) + 0.7
            # world pose of the trunk -> root prim pose
            fwd_yaw = math.atan2(self.fwd[1], self.fwd[0])
            Rz = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), math.degrees(heading - fwd_yaw)))
            trunk_world = np.array(Rz, dtype=float).T
            trunk_world[:3, 3] = [pos[0], pos[1], self.h + bob]
            root = trunk_world @ np.linalg.inv(self.T0)
            set_matrix(f"/World/Robots/Duck_{i}", root)
            pup.apply(q)
            self.pos[i] = (pos[0], pos[1], heading)
        if not self.hat_done:
            self.add_hats()

    def add_hats(self):
        """Santa hat on each duck's head, fitted to the head's bounding box."""
        self.hat_done = True
        red = pbr("HatRed", (0.78, 0.03, 0.05), 0.85)
        fur = pbr("HatFur", (0.97, 0.97, 0.95), 1.0)
        bc = UsdGeom.BBoxCache(0, ["default", "render"])
        for i, pup in enumerate(self.p):
            head_rel = [b for b in pup.bodies if b.endswith("yaw_roll_motion")]
            if not head_rel:
                return
            head = stage.GetPrimAtPath(f"/World/Robots/Duck_{i}/{head_rel[0]}")
            r = bc.ComputeWorldBound(head).ComputeAlignedRange()
            M = np.array(UsdGeom.Xformable(head).ComputeLocalToWorldTransform(0), dtype=float).T
            Minv = np.linalg.inv(M)
            top = np.array([(r.GetMin()[0] + r.GetMax()[0]) / 2, (r.GetMin()[1] + r.GetMax()[1]) / 2, r.GetMax()[2] - 0.006, 1])
            top_l = Minv @ top
            up_l = Minv[:3, :3] @ np.array([0, 0, 1.0])
            up_l /= np.linalg.norm(up_l)
            # hat frame: z along world-up at the standing pose
            z = up_l
            xh = np.cross([0, 1.0, 0], z) if abs(z[1]) < 0.9 else np.cross([1.0, 0, 0], z)
            xh /= np.linalg.norm(xh)
            yh = np.cross(z, xh)
            H = np.eye(4)
            H[:3, 0], H[:3, 1], H[:3, 2], H[:3, 3] = xh, yh, z, top_l[:3]
            # undo the link's world scale (none expected) and author the hat
            hp = f"{head.GetPath()}/SantaHat"
            hx = UsdGeom.Xform.Define(stage, hp)
            hx.ClearXformOpOrder()
            hx.AddTransformOp().Set(Gf.Matrix4d(H.T.tolist()))
            cyl(f"{hp}/Brim", (0, 0, 0.006), 0.036, 0.014, material=fur)
            cone(f"{hp}/Cone", (0.0, 0, 0.042), 0.031, 0.065, material=red, rot_xyz=(0, -14, 0))
            sphere(f"{hp}/Pom", (-0.016, 0, 0.074), 0.011, material=fur)


def set_matrix(path, M):
    prim = stage.GetPrimAtPath(path)
    xf = UsdGeom.Xformable(prim)
    ops = xf.GetOrderedXformOps()
    if len(ops) != 1 or ops[0].GetOpName() != "xformOp:transform":
        xf.ClearXformOpOrder()
        op = xf.AddTransformOp(UsdGeom.XformOp.PrecisionDouble)
    else:
        op = ops[0]
    op.Set(Gf.Matrix4d(np.asarray(M).T.tolist()))


class LeKiwi:
    WHEELS = ("base_left_wheel", "base_back_wheel", "base_right_wheel")
    WHEEL_R = 0.0508

    def __init__(self):
        self.path = "/World/Robots/LeKiwi"
        x = UsdGeom.Xform.Define(stage, self.path)
        x.GetPrim().GetReferences().AddReference(str(LEKIWI_USD))
        vs = x.GetPrim().GetVariantSets()
        if vs.HasVariantSet("Physics"):
            x.GetPrim().GetVariantSet("Physics").SetVariantSelection("None")
        disable_physics(self.path)
        self.pup = Puppet(stage, self.path, str(LEKIWI_USD), {"Physics": "PhysX"})
        self.colour()
        # floor offset: lowest point of the robot in its asset frame
        bb = UsdGeom.BBoxCache(0, ["default", "render"]).ComputeRelativeBound(
            stage.GetPrimAtPath(self.path), stage.GetPrimAtPath(self.path)).ComputeAlignedRange()
        self.z_off = -bb.GetMin()[2]
        self.wheel_angle = {w: 0.0 for w in self.WHEELS}
        self.prev = None
        self.forward_yaw = math.pi / 2   # arm / camera point along +y of the asset
        # wheel axle axes and positions in the base frame (for omni-wheel kinematics)
        W = self.pup.fk({})
        base = self.pup.roots[0]
        self.wheels = {}
        for name, b0, b1, L0, L1inv, ax, prismatic, fixed in self.pup.joints:
            if name in self.WHEELS:
                F = np.linalg.inv(W[base]) @ W[b0] @ L0
                i = "XYZ".index(ax)
                self.wheels[name] = (F[:3, 3].copy(), F[:3, i].copy())
        self.held = None

    def colour(self):
        red = pbr("KiwiRed", (0.80, 0.06, 0.06), 0.45)
        white = pbr("KiwiWhite", (0.93, 0.93, 0.90), 0.5)
        black = pbr("KiwiBlack", (0.05, 0.05, 0.06), 0.5)
        green = pbr("KiwiGreen", (0.05, 0.45, 0.16), 0.45)
        grey = pbr("KiwiWheel", (0.35, 0.36, 0.38), 0.4, 0.3)
        for b in self.pup.bodies:
            n = b.lower()
            if "servo" in n or "sts3215" in n or "camera_model" in n or "battery" in n or "standoff" in n:
                m = black
            elif "wheel" in n and "mount" not in n:
                m = grey
            elif any(k in n for k in ("so_arm", "rotation_pitch", "wrist", "jaw", "base_08q", "passive_horn",
                                      "waveshare")):
                m = red
            elif "camera" in n:
                m = black
            elif "plate" in n or "bottom" in n or "top" in n:
                m = white
            else:
                m = green
            vis = stage.GetPrimAtPath(f"{self.path}/{b}/visuals")
            if vis.IsValid():
                vis.SetInstanceable(False)
            p = stage.GetPrimAtPath(f"{self.path}/{b}")
            if p.IsValid():
                bind(p, m, stronger=True)

    def update(self, t, dt):
        # ellipse around the tree, clockwise, while the base slowly spins (omni wheels!)
        w = 0.085
        ang = -w * t + 2.6
        pos = np.array([TREE[0] + KIWI_RX * math.cos(ang), TREE[1] + KIWI_RY * math.sin(ang)])
        tangent = math.atan2(-KIWI_RY * math.cos(ang), KIWI_RX * math.sin(ang))
        yaw = tangent + 0.9 * math.sin(0.35 * t)          # wiggle: face in / out while driving
        q = {}
        if self.prev is not None and dt > 0:
            v_world = (pos - self.prev[0]) / dt
            omega = (yaw - self.prev[1] + math.pi) % (2 * math.pi) - math.pi
            omega /= dt
            c, s = math.cos(-(yaw - self.forward_yaw)), math.sin(-(yaw - self.forward_yaw))
            v = np.array([c * v_world[0] - s * v_world[1], s * v_world[0] + c * v_world[1], 0.0])
            for name, (p, a) in self.wheels.items():
                vc = v + np.cross([0, 0, omega], p)
                roll_dir = np.cross(a, [0, 0, 1.0])
                self.wheel_angle[name] += dt * float(vc @ roll_dir) / self.WHEEL_R
        self.prev = (pos, yaw)
        self.pos = (pos[0], pos[1], tangent)
        q.update(self.wheel_angle)
        # waving arm: shoulder up, elbow bent, wrist waving
        q["arm_shoulder_pan"] = 0.45 * math.sin(0.5 * t)
        q["arm_shoulder_lift"] = -0.8 + 0.1 * math.sin(1.3 * t)
        q["arm_elbow_flex"] = 1.6 + 0.12 * math.sin(1.3 * t + 0.5)
        q["arm_wrist_flex"] = -0.2 + 0.6 * math.sin(3.4 * t)          # the wave
        q["arm_wrist_roll"] = 0.3 * math.sin(1.6 * t)
        q["arm_gripper"] = 0.45 + 0.35 * math.sin(2.4 * t)
        R = np.array(Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), math.degrees(yaw - self.forward_yaw))),
                     dtype=float).T
        R[:3, 3] = [pos[0], pos[1], self.z_off]
        set_matrix(self.path, R)
        self.pup.apply(q)


class ReBotWagon:
    """reBot B601-RS on a little red wagon, holding up a present and waving."""
    WHEEL_R = 0.06

    def __init__(self):
        self.root = "/World/Robots/Wagon"
        UsdGeom.Xform.Define(stage, self.root)
        red = pbr("WagonRed", (0.72, 0.04, 0.05), 0.35, 0.1)
        trim = pbr("Gold", (0.95, 0.72, 0.30), 0.22, 1.0)
        tyre = pbr("Tyre", (0.04, 0.04, 0.045), 0.7)
        hub = pbr("Hub", (0.85, 0.86, 0.88), 0.25, 1.0)
        L, Wd, H = 0.46, 0.32, 0.12
        z0 = self.WHEEL_R + 0.01
        box(f"{self.root}/Body", (0, 0, z0 + H / 2), (L, Wd, H), red)
        box(f"{self.root}/TrimF", (L / 2, 0, z0 + H - 0.01), (0.02, Wd + 0.02, 0.025), trim)
        box(f"{self.root}/TrimB", (-L / 2, 0, z0 + H - 0.01), (0.02, Wd + 0.02, 0.025), trim)
        box(f"{self.root}/TrimL", (0, Wd / 2, z0 + H - 0.01), (L + 0.02, 0.02, 0.025), trim)
        box(f"{self.root}/TrimR", (0, -Wd / 2, z0 + H - 0.01), (L + 0.02, 0.02, 0.025), trim)
        decal = ROOT / "assets" / "textures" / "brand_decal.png"
        picture(f"{self.root}/DecalR", (0, -Wd / 2 - 0.002, z0 + H / 2 - 0.004), 0.30, 0.095, decal, facing="-y",
                glow=0.0, cutout=True, rough=0.35)
        picture(f"{self.root}/DecalL", (0, Wd / 2 + 0.002, z0 + H / 2 - 0.004), 0.30, 0.095, decal, facing="+y",
                glow=0.0, cutout=True, rough=0.35)
        box(f"{self.root}/Deck", (0, 0, z0 + H), (L - 0.02, Wd - 0.02, 0.01), pbr("WagonDeck", (0.3, 0.18, 0.1), 0.7))
        # pull handle
        cyl(f"{self.root}/Handle", (L / 2 + 0.12, 0, z0 + 0.05), 0.008, 0.26, axis="X", material=trim,
            rot_xyz=(0, -25, 0))
        cyl(f"{self.root}/Grip", (L / 2 + 0.235, 0, z0 + 0.105), 0.012, 0.09, axis="Y", material=tyre)
        self.wheels = []
        for i, (x, y) in enumerate([(0.15, 0.18), (0.15, -0.18), (-0.15, 0.18), (-0.15, -0.18)]):
            wp = f"{self.root}/Wheel_{i}"
            wx = xform(wp, (x, y, self.WHEEL_R), 0.0)
            cyl(f"{wp}/Tyre", (0, 0, 0), self.WHEEL_R, 0.035, axis="Y", material=tyre)
            cyl(f"{wp}/Hub", (0, 0.012 * (1 if y > 0 else -1), 0), 0.028, 0.02, axis="Y", material=hub)
            box(f"{wp}/Spoke", (0, 0.022 * (1 if y > 0 else -1), 0), (0.05, 0.004, 0.008), trim)
            self.wheels.append(wx.AddRotateYOp(opSuffix="spin"))
        # aluminium riser + the arm
        alu = pbr("RiserAluminium", (0.62, 0.64, 0.67), 0.35, 0.9)
        self.deck_z = z0 + H + 0.005
        box(f"{self.root}/Riser", (-0.04, 0, self.deck_z + 0.02), (0.17, 0.17, 0.04), alu)
        self.arm = f"{self.root}/ReBot"
        r = xform(self.arm, (-0.04, 0, self.deck_z + 0.04), 0.0)
        r.GetPrim().GetReferences().AddReference(str(REBOT_USD))
        r.GetPrim().GetVariantSet("Physics").SetVariantSelection("None")
        disable_physics(self.arm)
        self.pup = Puppet(stage, self.arm, str(REBOT_USD), {"Physics": "PhysX"})
        self.colour()
        # gifts riding in the wagon + one held in the gripper
        for k, (x, y, s, col) in enumerate([(0.13, 0.07, 0.09, ((0.1, 0.35, 0.15), (0.95, 0.8, 0.3))),
                                            (0.12, -0.08, 0.07, ((0.95, 0.93, 0.88), (0.8, 0.05, 0.05)))]):
            gp = f"{self.root}/Cargo_{k}"
            xform(gp, (x, y, self.deck_z + s / 2), 20.0 * k)
            pm = pbr(f"CargoWrap_{k}", col[0], 0.5)
            rm = pbr(f"CargoRibbon_{k}", col[1], 0.3, 0.3)
            box(f"{gp}/Box", (0, 0, 0), (s, s, s), pm)
            box(f"{gp}/RA", (0, 0, 0), (s + 0.003, 0.012, s + 0.003), rm)
            box(f"{gp}/RB", (0, 0, 0), (0.012, s + 0.003, s + 0.003), rm)
        link6 = f"{self.arm}/link6/HeldGift"
        hx = UsdGeom.Xform.Define(stage, link6)
        hx.ClearXformOpOrder()
        hx.AddTranslateOp().Set(Gf.Vec3d(0.0, 0.0, 0.140))
        gift_box(link6, 0.05, (0.75, 0.05, 0.06), (0.95, 0.80, 0.30))
        self.angle = 0.0
        self.wheel_rot = 0.0

    def colour(self):
        pal = {"green": pbr("ReBotGreen", (0.278, 0.616, 0.298), 0.45),
               "black": pbr("ReBotBlack", (0.055, 0.055, 0.062), 0.55),
               "alu": pbr("ReBotAluminium", (0.78, 0.80, 0.83), 0.32, 0.85),
               "motor": pbr("ReBotMotor", (0.13, 0.13, 0.14), 0.38, 0.6)}
        parts = {
            "base_link/visuals/base_link": "alu", "link1/visuals/link1": "alu",
            "link2/visuals/motor_2_3": "motor", "link2/visuals/cnc2": "alu", "link2/visuals/pla2_black": "black",
            "link2/visuals/pla2_green": "green", "link3/visuals/cnc3": "alu", "link3/visuals/motor_4": "motor",
            "link3/visuals/pla3_black": "black", "link3/visuals/pla3_green": "green", "link4/visuals/motor_5": "motor",
            "link4/visuals/cnc4": "alu", "link5/visuals/motor_6": "motor", "link5/visuals/cnc5": "alu",
            "link5/visuals/pla5_green": "green", "link6/visuals/link6": "alu", "link6/visuals/pla7_green": "green",
            "link6/visuals/cnc7": "alu", "link6/visuals/motor_7": "motor", "gripper_left/visuals/pla_left": "black",
            "gripper_left/visuals/cnc_left": "alu", "gripper_right/visuals/pla_right": "black",
            "gripper_right/visuals/cnc_right": "alu"}
        for rel in {p.split("/visuals/")[0] for p in parts}:
            v = stage.GetPrimAtPath(f"{self.arm}/{rel}/visuals")
            if v.IsValid():
                v.SetInstanceable(False)
        for rel, key in parts.items():
            p = stage.GetPrimAtPath(f"{self.arm}/{rel}")
            if p.IsValid():
                bind(p, pal[key], stronger=True)

    def update(self, t, dt):
        w = 0.07
        ang = -w * t - 0.4                       # clockwise around the tree
        pos = (TREE[0] + WAGON_R * math.cos(ang), TREE[1] + WAGON_R * math.sin(ang))
        heading = ang - math.pi / 2
        set_matrix(self.root, _pose(pos[0], pos[1], 0.0, heading))
        self.pos = (pos[0], pos[1], heading)
        self.wheel_rot += dt * w * WAGON_R / self.WHEEL_R
        for op in self.wheels:          # wheels roll about their axle (local Y)
            op.Set(math.degrees(self.wheel_rot))
        # arm: hold the present up and wave it
        wave = math.sin(2.2 * t)
        q = {"joint1": math.radians(-40 + 60 * math.sin(0.3 * t)),        # between the tree and the room
             "joint2": math.radians(-95 + 6 * math.sin(1.1 * t)),
             "joint3": math.radians(-85 + 8 * math.sin(1.1 * t + 0.4)),
             "joint4": math.radians(20 + 22 * wave),
             "joint5": math.radians(18 * math.sin(2.2 * t + 1.0)),
             "joint6": math.radians(25 * math.sin(0.8 * t)),
             "joint_left": 0.025, "joint_right": 0.025}
        self.pup.apply(q)


def urdf_colours(root_path, urdf: Path, rough=0.5):
    """Bind each visual's URDF colour (the importer leaves every part on a default material). USD visual prims are
    named after the URDF visual's name or its mesh file, so match on either."""
    import xml.etree.ElementTree as ET
    r = ET.parse(urdf).getroot()
    named = {m.get("name"): m.find("color").get("rgba") for m in r.findall("material") if m.find("color") is not None}
    for link in r.findall("link"):
        table = []
        for v in link.findall("visual"):
            m, mesh = v.find("material"), v.find("geometry/mesh")
            if mesh is None or m is None:
                continue
            c = m.find("color")
            rgba = c.get("rgba") if c is not None else named.get(m.get("name"))
            if rgba:
                keys = [k for k in (v.get("name"), Path(mesh.get("filename")).stem) if k]
                table.append((keys, tuple(float(x) for x in rgba.split()[:3])))
        vis = stage.GetPrimAtPath(f"{root_path}/{link.get('name')}/visuals")
        if not table or not vis.IsValid():
            continue
        vis.SetInstanceable(False)
        for child in vis.GetChildren():
            n, best = child.GetName(), None
            for keys, rgb in table:
                for k in keys:
                    if (n == k or n.startswith(k)) and (best is None or len(k) > best[0]):
                        best = (len(k), rgb)
            if best:
                rgb = best[1]
                bind(child, pbr("Cad_%02x%02x%02x" % tuple(int(round(c * 255)) for c in rgb), rgb, rough), stronger=True)


def santa_hat(link_path, size=1.0, inset=0.006, tilt=-14.0, name="SantaHat", fit_prim=None):
    """Santa hat on top of a link (or of `fit_prim`'s bounding box), upright at the link's current pose."""
    red = pbr("HatRed", (0.78, 0.03, 0.05), 0.85)
    fur = pbr("HatFur", (0.97, 0.97, 0.95), 1.0)
    link = stage.GetPrimAtPath(link_path)
    r = UsdGeom.BBoxCache(0, ["default", "render"]).ComputeWorldBound(
        stage.GetPrimAtPath(fit_prim) if fit_prim else link).ComputeAlignedRange()
    M = np.array(UsdGeom.Xformable(link).ComputeLocalToWorldTransform(0), dtype=float).T
    Minv = np.linalg.inv(M)
    top = Minv @ np.array([(r.GetMin()[0] + r.GetMax()[0]) / 2, (r.GetMin()[1] + r.GetMax()[1]) / 2,
                           r.GetMax()[2] - inset * size, 1])
    z = Minv[:3, :3] @ np.array([0, 0, 1.0])
    z /= np.linalg.norm(z)
    xh = np.cross([0, 1.0, 0], z) if abs(z[1]) < 0.9 else np.cross([1.0, 0, 0], z)
    xh /= np.linalg.norm(xh)
    H = np.eye(4)
    H[:3, 0], H[:3, 1], H[:3, 2], H[:3, 3] = xh, np.cross(z, xh), z, top[:3]
    hp = f"{link_path}/{name}"
    hx = UsdGeom.Xform.Define(stage, hp)
    hx.ClearXformOpOrder()
    hx.AddTransformOp().Set(Gf.Matrix4d(H.T.tolist()))
    hx.AddScaleOp().Set(Gf.Vec3f(size, size, size))
    cyl(f"{hp}/Brim", (0, 0, 0.006), 0.036, 0.014, material=fur)
    cone(f"{hp}/Cone", (0.0, 0, 0.042), 0.031, 0.065, material=red, rot_xyz=(0, tilt, 0))
    sphere(f"{hp}/Pom", (0.016 * tilt / 14.0, 0, 0.074), 0.011, material=fur)
    return hp


def _rot(axis, a):
    """4x4 rotation about a unit axis (numpy, column vectors)."""
    k = np.asarray(axis, float)
    k = k / np.linalg.norm(k)
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    M = np.eye(4)
    M[:3, :3] = np.eye(3) + math.sin(a) * K + (1 - math.cos(a)) * K @ K
    return M


def _trans(p):
    M = np.eye(4)
    M[:3, 3] = p
    return M


def _smooth(u):
    u = min(1.0, max(0.0, u))
    return u * u * (3 - 2 * u)


class ReachyMini:
    """Pollen Robotics / Hugging Face Reachy Mini, singing along: the head nods on the beat, sways each bar and
    looks around, the antennas swing, the body turns. The head is a real Stewart platform here: for every head pose
    the six motor horns and rods are solved (numerically, on the asset's own joints) so each rod still meets the
    head, the way the robot does it."""

    def __init__(self, idx, xy, z, face_xy, side):
        self.path = f"/World/Robots/ReachyMini_{idx}"
        x = UsdGeom.Xform.Define(stage, self.path)
        x.GetPrim().GetReferences().AddReference(str(REACHY_USD))
        if x.GetPrim().GetVariantSets().HasVariantSet("Physics"):
            x.GetPrim().GetVariantSet("Physics").SetVariantSelection("None")
        disable_physics(self.path)
        self.pup = Puppet(stage, self.path, str(REACHY_USD), {"Physics": "PhysX"})
        W0 = self.pup.fk({})
        look = W0["camera"][:3, 3] - W0["head"][:3, 3]           # where the face looks, asset frame
        yaw = math.atan2(face_xy[1] - xy[1], face_xy[0] - xy[0]) - math.atan2(look[1], look[0])
        self.root = _pose(xy[0], xy[1], z, yaw)
        set_matrix(self.path, self.root)
        self.pos = (xy[0], xy[1], z)
        self.side = side
        by_child = {j[2]: j for j in self.pup.joints}

        def chain_to(link):                       # joints from body_down_3dprint out to `link`
            out = []
            while link != "body_down_3dprint":
                j = by_child[link]
                out.append(j)
                link = j[1]
            return out[::-1]
        self.chains = {i: chain_to(f"closing_{i}_1") for i in range(1, 6)}
        self.chains[6] = chain_to("xl_330")
        B0inv = np.linalg.inv(W0["body_down_3dprint"])
        X0inv = np.linalg.inv(W0["xl_330"])
        self.head0 = B0inv @ W0["xl_330"]                         # head (xl_330) in the body frame at rest
        self.anchor = {i: X0inv @ W0[f"closing_{i}_2"][:, 3] for i in range(1, 6)}
        self.centre = (B0inv @ W0["head"])[:3, 3]
        fwd = (B0inv @ W0["camera"])[:3, 3] - self.centre
        fwd[2] = 0.0
        self.fwd = fwd / np.linalg.norm(fwd)
        self.lat = np.cross([0, 0, 1.0], self.fwd)
        self.q = {}
        urdf_colours(self.path, ROOT / "assets" / "reachy_mini" / "src" / "reachy_mini.urdf")
        vis = stage.GetPrimAtPath(f"{self.path}/xl_330/visuals")
        shell = [c.GetPath().pathString for c in vis.GetChildren() if c.GetName().startswith("head_back")]
        self.hat = santa_hat(f"{self.path}/xl_330", size=1.45, inset=0.006, fit_prim=shell[0] if shell else None)

    def _cfk(self, chain):
        M = np.eye(4)
        for name, b0, b1, L0, L1inv, ax, prismatic, fixed in chain:
            M = M @ L0 @ (np.eye(4) if fixed else _axis_motion(ax, self.q.get(name, 0.0), prismatic)) @ L1inv
        return M

    def _solve(self, chain, resid, iters=8):
        names = [j[0] for j in chain if not j[7]]
        for _ in range(iters):
            e = resid(self._cfk(chain))
            if float(np.abs(e).max()) < 2e-7:
                break
            J = np.zeros((len(e), len(names)))
            for k, n in enumerate(names):
                q0 = self.q.get(n, 0.0)
                self.q[n] = q0 + 1e-6
                J[:, k] = (resid(self._cfk(chain)) - e) / 1e-6
                self.q[n] = q0
            dq = -J.T @ np.linalg.solve(J @ J.T + 1e-9 * np.eye(len(e)), e)
            for k, n in enumerate(names):
                self.q[n] = self.q.get(n, 0.0) + float(dq[k])
        return float(np.abs(resid(self._cfk(chain))).max())

    def head_pose(self, pitch, roll, yaw, dz):
        R = _rot([0, 0, 1], yaw) @ _rot(self.lat, pitch) @ _rot(self.fwd, roll)
        return _trans(self.centre + [0, 0, dz]) @ R @ _trans(-self.centre) @ self.head0

    def set_head(self, H):
        err = 0.0
        for i in range(1, 6):
            tgt = (H @ self.anchor[i])[:3]
            err = max(err, self._solve(self.chains[i], lambda M, tgt=tgt: M[:3, 3] - tgt))

        def r6(M):
            dR = H[:3, :3].T @ M[:3, :3]
            return np.concatenate([M[:3, 3] - H[:3, 3], 0.05 * 0.5 * np.array(
                [dR[2, 1] - dR[1, 2], dR[0, 2] - dR[2, 0], dR[1, 0] - dR[0, 1]])])
        return max(err, self._solve(self.chains[6], r6))

    def update(self, t):
        b = t / BEAT
        s = self.side
        nod = 0.5 + 0.5 * math.cos(2 * math.pi * b)                   # 1 on every beat: head down
        pitch = math.radians(-3 + 9 * nod)
        roll = math.radians(9) * s * math.sin(2 * math.pi * t / BAR)  # sway once a bar, the two in mirror
        yaw = math.radians(14) * math.sin(2 * math.pi * t / (4 * BAR) + 1.3 * s)
        self.set_head(self.head_pose(pitch, roll, yaw, -0.007 * nod))
        self.q["yaw_body"] = 0.35 * math.sin(2 * math.pi * t / (4 * BAR) + 0.7 * s) + 0.25 * s
        sw = 0.55 * math.sin(math.pi * b)                              # antennas swing with the beat
        self.q["left_antenna"] = sw
        self.q["right_antenna"] = sw
        self.pup.apply(self.q)


class CosmoOwl:
    """Cosmo Owl (Get Set Robotics' bimanual robot) at a little gift table: it picks up two presents by their
    ribbon loops, lifts them and shows them to the room in time with the music, puts them back and waves.
    Joint keyframes come from numerical IK on the asset's own kinematics (gripper geometry from the cosmo_owl
    robot config); the arms move between them in joint space."""
    # GSR_01 body frame (+X up, +Y forward, +Z left) -> robot frame F (z up, facing -y), as the cosmo_owl mount
    # (the body origin is on the LEFT shoulder's joint-1 shaft; the right one is 0.33 m to its right, so F is
    # shifted 0.165 m to put the robot's centre, and its tripod, at x = 0)
    MOUNT = np.array([[0, 0, 1, 0.165], [0, -1, 0, 0], [1, 0, 0, 0], [0, 0, 0, 1]], float)
    GRASP = np.array([-0.04914, 0.08452, -0.00020])     # pad centre in link6 (left arm; right mirrors z)
    APPROACH = np.array([-0.49687, 0.80394, 0.32681])   # along the fingers
    FINGER = np.array([0.09279, -0.32521, 0.94108])     # moving-finger closing direction
    HOME = np.radians([-2.6, 146.4, 17.8, -26.2, -25.6, 3.9])
    CLOSED, OPEN = 0.465, -0.30
    TABLE_Z = -0.4175                                    # work surface in F (0.23 m above the floor)
    GIFT = 0.095                                         # cube size
    # timeline (s, within one AD_LEN loop): arms' keyframe names; "~" segments are joint-space moves
    _S = COSMO_SHIFT
    TIMELINE = [(0.0, "home")] + [(t + COSMO_SHIFT, k) for t, k in [
        (15.2, "home"), (16.6, "pre"), (17.9, "grasp"), (18.4, "grasp"), (19.5, "lift"), (20.9, "present"),
        (23.4, "present"), (24.7, "lift"), (25.8, "grasp"), (26.3, "grasp"), (27.1, "pre"), (28.1, "home")]] + [
        (AD_LEN, "home")]
    GRIP = [(0.0, "open")] + [(t + COSMO_SHIFT, k) for t, k in [(17.9, "open"), (18.35, "closed"), (25.8, "closed"),
                                                       (26.25, "open")]]
    HOLD = (18.3 + _S, 25.85 + _S)

    def __init__(self):
        self.path = "/World/Robots/CosmoOwl"
        x = UsdGeom.Xform.Define(stage, self.path)
        x.GetPrim().GetReferences().AddReference(str(COSMO_USD))
        if x.GetPrim().GetVariantSets().HasVariantSet("Physics"):
            x.GetPrim().GetVariantSet("Physics").SetVariantSelection("None")
        disable_physics(self.path)
        self.pup = Puppet(stage, self.path, str(COSMO_USD), {"Physics": "PhysX"})
        self.P = _pose(COSMO[0], COSMO[1], TRIPOD, COSMO_FACING + math.pi / 2)   # F -> world
        set_matrix(self.path, self.P @ self.MOUNT)
        self.pos = (COSMO[0], COSMO[1], COSMO_FACING)
        urdf_colours(self.path, ROOT / "assets" / "cosmo_owl" / "src" / "gsr_robot_chain.urdf", rough=0.45)
        self.build_table()
        self.solve_keyframes()
        self.hat = None

    # ---------------------------------------------------------------- props (built in F, placed in the world)
    def fxf(self, path, p_f, yaw_deg=0.0):
        w = self.P @ np.array([*p_f, 1.0])
        return xform(path, w[:3], math.degrees(COSMO_FACING + math.pi / 2) + yaw_deg)

    def build_table(self):
        wood = pbr("GiftTableWood", (0.42, 0.24, 0.12), 0.55)
        cloth = pbr("GiftTableRunner", (0.70, 0.04, 0.06), 0.9)
        trim = pbr("GiftTableTrim", (0.96, 0.95, 0.92), 0.9)
        root = "/World/GiftTable"
        self.fxf(root, (0.0, -0.31, -TRIPOD))
        # a soft warm fill from the front: this corner is away from the ceiling fills (not visible itself)
        fill = UsdLux.SphereLight.Define(stage, "/World/Lights/CosmoFill")
        fill.CreateRadiusAttr(0.25)
        fill.CreateIntensityAttr(2500.0)
        fill.CreateColorTemperatureAttr(3100.0)
        fill.CreateEnableColorTemperatureAttr(True)
        light_xf(fill, (self.P @ np.array([0.35, -1.0, 0.35, 1.0]))[:3])
        fill.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool).Set(False)
        top_h = TRIPOD + self.TABLE_Z
        box(f"{root}/Top", (0, 0, top_h - 0.0125), (0.66, 0.40, 0.025), wood)
        for i, (dx, dy) in enumerate([(0.3, 0.17), (-0.3, 0.17), (0.3, -0.17), (-0.3, -0.17)]):
            box(f"{root}/Leg_{i}", (dx, dy, (top_h - 0.025) / 2), (0.035, 0.035, top_h - 0.025), wood)
        box(f"{root}/Runner", (0, 0, top_h + 0.001), (0.66 + 0.004, 0.16, 0.003), cloth)
        box(f"{root}/RunnerHemA", (0.0, 0.081, top_h + 0.0015), (0.664, 0.01, 0.003), trim)
        box(f"{root}/RunnerHemB", (0.0, -0.081, top_h + 0.0015), (0.664, 0.01, 0.003), trim)
        # the two presents Cosmo Owl lifts (ribbon loop on top, along the robot's forward axis)
        self.gifts = []
        wraps = [((0.06, 0.42, 0.16), (0.96, 0.80, 0.30)), ((0.78, 0.05, 0.07), (0.97, 0.97, 0.95))]
        for k, s in enumerate((1, -1)):
            gp = f"/World/Robots/CosmoGift_{k}"
            UsdGeom.Xform.Define(stage, gp)
            paper, ribbon = wraps[k]
            pm = pbr(f"CosmoWrap_{k}", paper, 0.5)
            rm = pbr(f"CosmoRibbon_{k}", ribbon, 0.3, 0.3)
            g = self.GIFT
            box(f"{gp}/Box", (0, 0, g / 2), (g, g, g), pm)
            box(f"{gp}/RA", (0, 0, g / 2), (g + 0.003, 0.014, g + 0.003), rm)
            box(f"{gp}/RB", (0, 0, g / 2), (0.014, g + 0.003, g + 0.003), rm)
            # loop: two posts and a bar along y, the bar is what the jaws pinch
            box(f"{gp}/LoopA", (0, 0.022, g + 0.018), (0.012, 0.006, 0.036), rm)
            box(f"{gp}/LoopB", (0, -0.022, g + 0.018), (0.012, 0.006, 0.036), rm)
            box(f"{gp}/LoopBar", (0, 0, g + 0.033), (0.012, 0.05, 0.008), rm)
            rest = _trans([s * 0.12, -0.25, self.TABLE_Z])
            self.gifts.append((gp, rest))
        # a few more presents that stay on the table and on the floor beside it
        for k, (p, sz, yaw, w) in enumerate([((0.0, -0.37, self.TABLE_Z), 0.07, 20, 4), ((0.42, -0.30, -TRIPOD), 0.16, 10, 1),
                                             ((-0.45, -0.22, -TRIPOD), 0.12, -25, 2)]):
            gp = f"/World/GiftTable/Extra_{k}"
            self.fxf(gp, p, yaw)
            paper, ribbon = [((0.75, 0.05, 0.06), (0.95, 0.80, 0.30)), ((0.05, 0.40, 0.15), (0.95, 0.10, 0.10)),
                             ((0.10, 0.20, 0.60), (0.95, 0.95, 0.95)), ((0.95, 0.93, 0.88), (0.80, 0.05, 0.05)),
                             ((0.90, 0.70, 0.20), (0.10, 0.35, 0.15))][w]
            pm = pbr(f"Wrap_x{w}", paper, 0.55)
            rm = pbr(f"Ribbon_x{w}", ribbon, 0.3, 0.3)
            box(f"{gp}/Box", (0, 0, sz / 2), (sz, sz, sz * 0.8 if k else sz), pm)
            box(f"{gp}/RA", (0, 0, sz / 2), (sz + 0.004, 0.02, sz + 0.004), rm)
            box(f"{gp}/RB", (0, 0, sz / 2), (0.02, sz + 0.004, sz + 0.004), rm)

    # ---------------------------------------------------------------- kinematics
    def arm_vecs(self, arm):
        f = np.array([1, 1, -1.0]) if arm == "right" else np.ones(3)
        return self.GRASP * f, self.APPROACH * f, self.FINGER * f

    def tcp(self, W, arm):
        """(pad centre, approach, finger axis) of `arm` in F."""
        g, a, fn = self.arm_vecs(arm)
        L = self.MOUNT @ W[f"{arm}_link6"]
        return (L @ np.array([*g, 1.0]))[:3], L[:3, :3] @ a, L[:3, :3] @ fn

    def ik_best(self, seed, pos, approach, finger, w=0.08, tries=20):
        """Left-arm IK from several starts; the best fit, preferring solutions near `seed`."""
        rng = np.random.default_rng(11)
        starts = [dict(seed), dict(self.key["home"])]
        for _ in range(tries):
            q = dict(self.key["home"])
            for i in range(1, 7):
                q[f"left_joint{i}"] = float(np.clip(q[f"left_joint{i}"] + rng.normal(0, 0.8), -2.6, 2.6))
            starts.append(q)
        best = None
        for q0 in starts:
            q, pe, re = self.ik("left", q0, pos, approach, finger, w, iters=150)
            jd = sum((q[f"left_joint{i}"] - seed[f"left_joint{i}"]) ** 2 for i in range(1, 7))
            cost = pe + 0.01 * re + 0.004 * jd
            if best is None or cost < best[0]:
                best = (cost, q, pe, re)
        return best[1], best[2], best[3]

    def ik(self, arm, q, pos, approach, finger, w=0.08, iters=200):
        names = [f"{arm}_joint{i}" for i in range(1, 7)]

        def resid(qd):
            p, a, f = self.tcp(self.pup.fk(qd), arm)
            return np.concatenate([p - pos, w * (a - approach), w * (f - finger)])
        q = dict(q)
        for _ in range(iters):
            e = resid(q)
            J = np.zeros((len(e), 6))
            for k, n in enumerate(names):
                q2 = dict(q)
                q2[n] += 1e-5
                J[:, k] = (resid(q2) - e) / 1e-5
            dq = -np.linalg.solve(J.T @ J + 1e-4 * np.eye(6), J.T @ e)
            for k, n in enumerate(names):
                q[n] = float(np.clip(q[n] + dq[k], -2.6, 2.6))
        e = resid(q)
        return q, float(np.linalg.norm(e[:3])), float(np.linalg.norm(e[3:]) / w)

    def solve_keyframes(self):
        q = {}
        for arm in ("left", "right"):
            for i, v in enumerate(self.HOME):
                q[f"{arm}_joint{i + 1}"] = float(v)
        self.key = {"home": dict(q)}
        Wh = self.pup.fk(q)
        zg = self.TABLE_Z + self.GIFT + 0.033                   # loop bar height in F
        down = np.array([0, 0, -1.0])
        tilt = np.array([0, -math.sin(0.6), -math.cos(0.6)])    # fingers forward-down while showing the presents
        spots = {"pre": ((0.12, -0.25, zg + 0.10), down), "grasp": ((0.12, -0.25, zg), down),
                 "lift": ((0.12, -0.25, zg + 0.17), down), "present": ((0.14, -0.33, zg + 0.24), tilt)}
        fin_home = self.tcp(Wh, "left")[2]
        finger = np.array([np.sign(fin_home[0]) or 1.0, 0.0, 0.0])
        prev = "home"
        for name in ("pre", "grasp", "lift", "present"):
            pos, appr = spots[name]
            kq, perr, rerr = self.ik_best(self.key[prev], np.array(pos), appr, finger)
            for i in range(1, 7):
                kq[f"right_joint{i}"] = kq[f"left_joint{i}"]
            p_r = self.tcp(self.pup.fk(kq), "right")[0]
            print(f"[christmas] Cosmo Owl {name}: position error {perr * 1000:.1f} mm, orientation error {rerr:.3f}, "
                  f"right arm mirror error {np.linalg.norm(p_r - np.array([-pos[0], pos[1], pos[2]])) * 1000:.1f} mm",
                  flush=True)
            self.key[name] = kq
            prev = name
        # where each present sits relative to the closed gripper (link6) at the grasp pose
        Wg = self.pup.fk(self.key["grasp"])
        self.attach = []
        for k, (arm, (gp, rest)) in enumerate(zip(("left", "right"), self.gifts)):
            L = self.MOUNT @ Wg[f"{arm}_link6"]
            self.attach.append((gp, rest, np.linalg.inv(L) @ rest, arm))

    def q_at(self, t):
        tl = t % AD_LEN
        tl_keys = self.TIMELINE
        for (t0, a), (t1, b) in zip(tl_keys, tl_keys[1:]):
            if t0 <= tl <= t1:
                u = _smooth((tl - t0) / max(1e-6, t1 - t0))
                qa, qb = self.key[a], self.key[b]
                q = {n: (1 - u) * qa[n] + u * qb[n] for n in qa}
                break
        keys = self.GRIP + [(AD_LEN, self.GRIP[-1][1])]
        for (t0, a), (t1, b) in zip(keys, keys[1:]):
            if t0 <= tl <= t1:
                ga = self.CLOSED - 0.11 if a == "closed" else self.OPEN
                gb = self.CLOSED - 0.11 if b == "closed" else self.OPEN
                g = ga + (gb - ga) * _smooth((tl - t0) / max(1e-6, t1 - t0))
                break
        for arm in ("left", "right"):
            q[f"{arm}_gripper_joint"] = g
        # while showing the presents: a little lift on every beat
        if 20.9 + self._S <= tl <= 23.4 + self._S:
            k = math.sin(math.pi * min(1.0, (tl - 20.9 - self._S) / 0.4)) if tl < 21.3 + self._S else 1.0
            bounce = 0.06 * k * (0.5 + 0.5 * math.cos(2 * math.pi * tl / BEAT))
            for arm in ("left", "right"):
                q[f"{arm}_joint3"] += bounce
        # the wave at the end (right arm raised, wrist waving)
        if 28.1 + self._S <= tl <= AD_LEN - 0.8:
            u = _smooth((tl - 28.1 - self._S) / 1.0) * _smooth((AD_LEN - 0.8 - tl) / 1.0)
            for i in range(1, 7):
                n = f"right_joint{i}"
                q[n] += u * (self.key["present"][n] - self.key["home"][n])
            q["right_joint5"] += u * 0.45 * math.sin(2 * math.pi * tl / (2 * BEAT))
        return q, self.HOLD[0] <= tl <= self.HOLD[1]

    def update(self, t):
        q, holding = self.q_at(t)
        W = self.pup.apply(q)
        for gp, rest, off, arm in self.attach:
            G = (self.MOUNT @ W[f"{arm}_link6"] @ off) if holding else rest
            set_matrix(gp, self.P @ G)
        if self.hat is None:
            self.hat = santa_hat(f"{self.path}/GSR_01", size=1.6, inset=0.0, name="SantaHat")


# --------------------------------------------------------------------------- version 2: workbench, Jetsons, more robots
def _jet_mats():
    return {"pcb": pbr("JetPCB", (0.05, 0.09, 0.06), 0.45), "metal": pbr("JetMetal", (0.74, 0.75, 0.77), 0.3, 0.9),
            "dark": pbr("JetDark", (0.13, 0.14, 0.15), 0.4, 0.4), "black": pbr("JetBlack", (0.05, 0.05, 0.055), 0.5),
            "gold": pbr("JetGold", (0.85, 0.68, 0.3), 0.3, 1.0)}


def jetson_orin_nano(root):
    """Orin Nano dev kit (~100 x 79 mm board): carrier, module, finned heatsink, a spinning fan, I/O, status LED.
    Same layout as the website's model (getset-shop scripts/build_models.py)."""
    m = _jet_mats()
    box(f"{root}/Board", (0, 0, 0.0128), (0.100, 0.079, 0.0016), m["pcb"])
    for i, (sx, sy) in enumerate([(-1, -1), (-1, 1), (1, -1), (1, 1)]):
        cyl(f"{root}/Standoff_{i}", (sx * 0.046, sy * 0.0355, 0.006), 0.0025, 0.012, material=m["metal"])
    box(f"{root}/Module", (0.004, 0.006, 0.0164), (0.070, 0.045, 0.004), m["dark"])
    box(f"{root}/SinkBase", (0.004, 0.006, 0.0204), (0.066, 0.046, 0.004), m["black"])
    for k in range(15):
        box(f"{root}/Fin_{k}", (0.004 - 0.033 + 0.0044 * (k + 0.5), 0.006, 0.0304), (0.0017, 0.046, 0.016), m["black"])
    fan = xform(f"{root}/Fan", (0.004, 0.006, 0.0434))
    cyl(f"{root}/Fan/Hub", (0, 0, 0), 0.008, 0.0105, material=m["dark"])
    for k in range(7):
        box(f"{root}/Fan/Blade_{k}", (0.0125 * math.cos(2 * math.pi * k / 7), 0.0125 * math.sin(2 * math.pi * k / 7), 0),
            (0.011, 0.006, 0.002), m["dark"], yaw=math.degrees(2 * math.pi * k / 7) + 25)
    cyl(f"{root}/Fan/Ring", (0, 0, -0.005), 0.019, 0.001, material=m["black"])
    for k, x in enumerate((-0.038, -0.022)):
        box(f"{root}/USB_{k}", (x, -0.033, 0.0209), (0.014, 0.017, 0.0145), m["metal"])
    box(f"{root}/Ethernet", (-0.004, -0.031, 0.0204), (0.016, 0.021, 0.0135), m["metal"])
    box(f"{root}/GPIO", (0.012, 0.035, 0.0186), (0.051, 0.006, 0.0085), m["black"])
    led, inp = glow("JetsonLED", (0.25, 1.0, 0.2), 6000.0, base=(0.1, 0.5, 0.1))
    sphere(f"{root}/LED", (0.044, -0.032, 0.0148), 0.0018, led)
    return fan.AddRotateZOp(opSuffix="spin"), inp


def jetson_agx_orin(root):
    """AGX Orin dev kit cube (~110 mm): dark base, silver slatted top over a spinning fan, front I/O, power LED."""
    m = _jet_mats()
    a = 0.110
    box(f"{root}/Base", (0, 0, 0.015), (a, a, 0.030), m["black"])
    box(f"{root}/Shell", (0, 0, 0.047), (a * 0.985, a * 0.985, 0.034), m["metal"])
    box(f"{root}/TopPlate", (0, 0, 0.0645), (a * 0.9, a * 0.9, 0.002), m["black"])
    fan = xform(f"{root}/Fan", (0, 0, 0.0665))
    for k in range(9):
        box(f"{root}/Fan/Blade_{k}", (0.02 * math.cos(2 * math.pi * k / 9), 0.02 * math.sin(2 * math.pi * k / 9), 0),
            (0.026, 0.008, 0.0015), m["dark"], yaw=math.degrees(2 * math.pi * k / 9) + 30)
    for k in range(22):
        box(f"{root}/Slat_{k}", (-a * 0.45 + a * 0.9 * (k + 0.5) / 22, 0, 0.0695), (a * 0.9 / 22 * 0.5, a * 0.9, 0.004), m["metal"])
    f = -a / 2 - 0.001
    box(f"{root}/USB", (-0.020, f, 0.014), (0.013, 0.004, 0.012), m["metal"])
    box(f"{root}/Ethernet", (0.000, f, 0.0145), (0.016, 0.004, 0.013), m["metal"])
    led, inp = glow("JetsonLEDWhite", (0.85, 1.0, 0.85), 5000.0)
    cyl(f"{root}/PowerLED", (0.038, f - 0.0005, 0.016), 0.003, 0.002, axis="Y", material=led)
    return fan.AddRotateZOp(opSuffix="spin"), inp


def jetson_thor(root, bow=True):
    """Thor dev kit (~243 x 112 mm): black base, silver body, vented lid, front I/O, green power button;
    wrapped with a red ribbon and a bow (it is Christmas)."""
    m = _jet_mats()
    w, d = 0.243, 0.112
    box(f"{root}/Base", (0, 0, 0.006), (w, d, 0.012), m["black"])
    box(f"{root}/Body", (0, 0, 0.032), (w, d * 0.99, 0.040), m["metal"])
    lid_w = w * 0.56
    lid_x = w / 2 - lid_w / 2 - 0.004
    box(f"{root}/Lid", (lid_x, 0, 0.056), (lid_w, d * 0.94, 0.008), m["black"])
    for k in range(18):
        box(f"{root}/Vent_{k}", (lid_x - lid_w * 0.42 + lid_w * 0.84 * (k + 0.5) / 18, 0, 0.0605),
            (lid_w * 0.84 / 18 * 0.45, d * 0.7, 0.0015), m["dark"])
    f = -d / 2 - 0.001
    for k in range(4):
        box(f"{root}/USB_{k}", (-0.095 + k * 0.017, f, 0.024), (0.013, 0.004, 0.006), m["black"])
    led, inp = glow("ThorButton", (0.46, 0.85, 0.05), 6000.0, base=(0.3, 0.6, 0.05))
    cyl(f"{root}/PowerButton", (0.100, f - 0.0005, 0.030), 0.004, 0.003, axis="Y", material=led)
    if bow:
        rib = pbr("ThorRibbon", (0.80, 0.04, 0.06), 0.3, 0.3)
        box(f"{root}/RibbonA", (-0.035, 0, 0.031), (0.022, d + 0.004, 0.066), rib)
        box(f"{root}/RibbonB", (0, 0, 0.031), (w + 0.004, 0.022, 0.066), rib)
        for k, a in enumerate((35, -35)):
            cyl(f"{root}/Bow_{k}", (-0.035 + 0.026 * (1 if k else -1), 0, 0.078), 0.024, 0.014, axis="Y",
                material=rib, rot_xyz=(0, 0, a))
        sphere(f"{root}/BowKnot", (-0.035, 0, 0.072), 0.011, rib)
    return None, inp


def colour_parts(root, rule):
    """Bind a material to every visual child of every link under `root`, chosen by rule(child name)."""
    for link in stage.GetPrimAtPath(root).GetChildren():
        vis = stage.GetPrimAtPath(f"{link.GetPath()}/visuals")
        if not vis.IsValid():
            continue
        vis.SetInstanceable(False)
        for child in vis.GetChildren():
            mat = rule(child.GetName().lower())
            if mat is not None:
                bind(child, mat, stronger=True)


def ref_robot(path, usd):
    x = UsdGeom.Xform.Define(stage, path)
    x.GetPrim().GetReferences().AddReference(str(usd))
    if x.GetPrim().GetVariantSets().HasVariantSet("Physics"):
        x.GetPrim().GetVariantSet("Physics").SetVariantSelection("None")
    disable_physics(path)
    return Puppet(stage, path, str(usd), {"Physics": "PhysX"})


def ik_point(pup, q, names, link, target, axis_local=None, axis_target=None, w=0.05, iters=150, lim=3.0):
    """Damped least-squares IK in the asset frame: put `link`'s origin at target (and, weakly, its axis_local
    along axis_target)."""
    q = dict(q)

    def resid(qd):
        M = pup.fk(qd)[link]
        e = [M[:3, 3] - target]
        if axis_local is not None:
            e.append(w * (M[:3, :3] @ axis_local - axis_target))
        return np.concatenate(e)
    for _ in range(iters):
        e = resid(q)
        J = np.zeros((len(e), len(names)))
        for k, n in enumerate(names):
            q2 = dict(q)
            q2[n] = q2.get(n, 0.0) + 1e-5
            J[:, k] = (resid(q2) - e) / 1e-5
        dq = -np.linalg.solve(J.T @ J + 2e-4 * np.eye(len(names)), J.T @ e)
        for k, n in enumerate(names):
            q[n] = float(np.clip(q.get(n, 0.0) + dq[k], -lim, lim))
    return q, float(np.linalg.norm(resid(q)[:3]))


class Workbench:
    """The Get Set workbench, front right: three Jetson dev kits (Thor with a bow, Orin Nano between the arms,
    AGX Orin), the SO-101 leader and follower, a bowl of baubles and a little tree, LeLamp; logo on the apron."""

    def __init__(self):
        root = "/World/Bench"
        xform(root, (BENCH[0], BENCH[1], 0.0))
        wood = pbr("BenchWood", (0.55, 0.36, 0.20), 0.5)
        steel = pbr("BenchSteel", (0.08, 0.08, 0.09), 0.4, 0.7)
        box(f"{root}/Top", (0, 0, BENCH_H - 0.02), (2.2, 0.6, 0.04), wood)
        box(f"{root}/Apron", (0, -0.29, BENCH_H - 0.07), (2.16, 0.02, 0.07), steel)
        for i, (x, y) in enumerate([(-1.06, -0.26), (1.06, -0.26), (-1.06, 0.26), (1.06, 0.26), (0, 0.26)]):
            box(f"{root}/Leg_{i}", (x, y, (BENCH_H - 0.04) / 2), (0.04, 0.04, BENCH_H - 0.04), steel)
        box(f"{root}/Shelf", (0, 0, 0.16), (2.12, 0.52, 0.02), wood)
        picture(f"{root}/ApronLogo", (-0.2, -0.301, BENCH_H - 0.07), 0.2, 0.063,
                ROOT / "assets" / "textures" / "brand_decal.png", facing="-y", glow=0.6, cutout=True, rough=0.3)
        self.leds, self.fans = [], []
        for name, fn, p, yaw in (("JetsonThor", jetson_thor, (-0.90, 0.08), 0.0),          # the Jetson display, left end
                                 ("JetsonOrinNano", jetson_orin_nano, (-0.67, -0.13), 12.0),
                                 ("JetsonAGXOrin", jetson_agx_orin, (-0.91, -0.15), -10.0)):
            jp = f"{root}/{name}"
            xform(jp, (p[0], p[1], BENCH_H), yaw)
            fan, led = fn(jp)
            self.leds.append(led)
            if fan is not None:
                self.fans.append(fan)
        # bowl of baubles and the little tree the bauble goes on
        self.bowl = np.array([BENCH[0] - 0.17, BENCH[1] - 0.11, BENCH_H])
        self.tree = np.array([BENCH[0] + 0.17, BENCH[1] - 0.10, BENCH_H])
        H = BENCH_H
        cyl(f"{root}/Bowl", (-0.17, -0.11, H + 0.018), 0.07, 0.036, material=pbr("BowlRed", (0.6, 0.05, 0.06), 0.25, 0.1))
        cols = [(0.85, 0.7, 0.2), (0.1, 0.45, 0.85), (0.9, 0.9, 0.92), (0.15, 0.55, 0.2)]
        for k in range(5):
            a = 2 * math.pi * k / 5
            sphere(f"{root}/BowlBauble_{k}", (-0.17 + 0.035 * math.cos(a), -0.11 + 0.035 * math.sin(a), H + 0.044), 0.02,
                   pbr(f"Bauble_b{k % 4}", cols[k % 4], 0.15, 0.6))
        green = pbr("MiniTree", (0.05, 0.32, 0.12), 0.8)
        cyl(f"{root}/MiniTrunk", (0.17, -0.10, H + 0.02), 0.012, 0.04, material=pbr("MiniTrunk", (0.35, 0.2, 0.1), 0.8))
        for k, (r, h, z) in enumerate([(0.085, 0.12, 0.09), (0.065, 0.10, 0.16), (0.045, 0.08, 0.22)]):
            cone(f"{root}/MiniTree_{k}", (0.17, -0.10, H + z), r, h, green)
        star, _ = glow("MiniStar", (1.0, 0.85, 0.4), 3000.0)
        sphere(f"{root}/MiniStar", (0.17, -0.10, H + 0.275), 0.013, star)
        # monitor between the SO-101 arms: our Physical AI partner, Solo Tech (getsolo.tech)
        box(f"{root}/MonitorFoot", (-0.24, 0.25, H + 0.005), (0.16, 0.1, 0.01), steel)
        box(f"{root}/MonitorStem", (-0.24, 0.27, H + 0.08), (0.03, 0.02, 0.15), steel)
        box(f"{root}/MonitorBody", (-0.24, 0.262, H + 0.25), (0.46, 0.022, 0.29), steel)
        picture(f"{root}/MonitorScreen", (-0.24, 0.2505, H + 0.25), 0.44, 0.275,
                ROOT / "assets" / "textures" / "solo_screen.png", facing="-y", glow=1.4, rough=0.25)
        self.so101 = SO101Pair(self)
        self.lamp = LeLamp(np.array([BENCH[0] + 0.38, BENCH[1] + 0.14]), self.tree)
        self.omx = OMXPair()

    def update(self, t):
        for k, f in enumerate(self.fans):
            f.Set(float((t * (2400 + 500 * k)) % 360.0))
        for k, inp in enumerate(self.leds):
            inp.Set(float(5000.0 + 2500.0 * (0.5 + 0.5 * math.sin(2 * math.pi * t / (2 * BEAT) + k))))
        self.so101.update(t)
        self.lamp.update(t)
        self.omx.update(t)


class SO101Pair:
    """SO-101 leader (white) and follower (orange), teleoperation: the follower copies the leader 0.12 s later.
    During the workbench shot the follower picks a bauble from the bowl and hangs it on the little tree."""
    ARM = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
    LAG = 0.12

    def __init__(self, bench):
        self.fpath, self.lpath = "/World/Robots/SO101_Follower", "/World/Robots/SO101_Leader"
        self.f = ref_robot(self.fpath, SO101_USD)
        self.l = ref_robot(self.lpath, SO101_LEADER_USD)
        self.Rf = _pose(BENCH[0] - 0.03, BENCH[1] + 0.14, BENCH_H, -math.pi / 2)    # forward (+x) -> -y
        self.Rl = _pose(BENCH[0] - 0.45, BENCH[1] + 0.14, BENCH_H, -math.pi / 2)
        set_matrix(self.fpath, self.Rf)
        set_matrix(self.lpath, self.Rl)
        orange = pbr("SO101Orange", (0.95, 0.47, 0.13), 0.45)
        white = pbr("SO101White", (0.93, 0.93, 0.90), 0.5)
        black = pbr("SO101Servo", (0.06, 0.06, 0.07), 0.45)
        colour_parts(self.fpath, lambda n: black if ("sts3215" in n or "motor" in n and "holder" not in n) else orange)
        colour_parts(self.lpath, lambda n: black if ("sts3215" in n or "motor" in n and "holder" not in n) else white)
        W0 = self.f.fk({})
        self.tip = "gripper_frame_link"
        self.point = W0[self.tip][:3, :3].T @ np.array([1.0, 0, 0])      # finger direction in the tip frame
        inv = np.linalg.inv(self.Rf)

        def local(p):
            return (inv @ np.array([*p, 1.0]))[:3]
        down = (inv[:3, :3] @ np.array([0, 0, -1.0]))
        r = 0.02
        pick = bench.bowl + [0, 0, 0.044 + r + 0.006]
        self.hang = bench.tree + [-0.055, -0.035, 0.115]
        targets = {"rest": ((bench.bowl + bench.tree) / 2 + [0, 0.06, 0.22], None),
                   "above_bowl": (pick + [0, 0, 0.10], down), "at_bowl": (pick, down),
                   "above_tree": (self.hang + [0, 0, 0.09], down), "at_tree": (self.hang, down)}
        q = {"shoulder_lift": -0.5, "elbow_flex": 0.8}
        self.key = {}
        for name in ("rest", "above_bowl", "at_bowl", "above_tree", "at_tree"):
            p, ax = targets[name]
            q, err = ik_point(self.f, q, self.ARM, self.tip, local(p), self.point if ax is not None else None, ax)
            self.key[name] = dict(q)
            print(f"[christmas] SO-101 {name}: position error {err * 1000:.1f} mm", flush=True)
        s0 = BENCH_SHOT[0]
        self.timeline = [(0.0, "rest"), (s0 - 0.9, "rest"), (s0 + 0.5, "above_bowl"), (s0 + 1.3, "at_bowl"),
                         (s0 + 1.7, "at_bowl"), (s0 + 2.5, "above_bowl"), (s0 + 3.8, "above_tree"),
                         (s0 + 4.6, "at_tree"), (s0 + 5.0, "at_tree"), (s0 + 5.7, "above_tree"), (s0 + 6.6, "rest"),
                         (AD_LEN, "rest")]
        self.grip = [(0.0, 0.9), (s0 + 1.35, 0.9), (s0 + 1.65, 0.15), (s0 + 4.65, 0.15), (s0 + 4.95, 0.9), (AD_LEN, 0.9)]
        self.hold = (s0 + 1.6, s0 + 4.95)
        # the carried bauble: in the bowl, then in the gripper, then on the tree
        self.bauble = "/World/Robots/SO101Bauble"      # world pose: not under the (offset) bench
        UsdGeom.Xform.Define(stage, self.bauble)
        sphere(f"{self.bauble}/Ball", (0, 0, -r - 0.006), r, pbr("BaubleRed", (0.85, 0.05, 0.07), 0.12, 0.6))
        cyl(f"{self.bauble}/Cap", (0, 0, -0.004), 0.006, 0.006, material=_jet_mats()["gold"])
        Wg = self.f.fk(self.key["at_bowl"])
        self.off = np.linalg.inv(self.Rf @ Wg[self.tip]) @ _trans(pick)
        Wt = self.f.fk(self.key["at_tree"])
        self.on_tree = self.Rf @ Wt[self.tip] @ self.off
        self.in_bowl = _trans(pick)

    def q_at(self, t):
        tl = t % AD_LEN
        for (t0, a), (t1, b) in zip(self.timeline, self.timeline[1:]):
            if t0 <= tl <= t1:
                u = _smooth((tl - t0) / max(1e-6, t1 - t0))
                q = {n: (1 - u) * self.key[a][n] + u * self.key[b][n] for n in self.ARM}
                break
        for (t0, a), (t1, b) in zip(self.grip, self.grip[1:]):
            if t0 <= tl <= t1:
                q["gripper"] = a + (b - a) * _smooth((tl - t0) / max(1e-6, t1 - t0))
                break
        if tl < BENCH_SHOT[0] - 0.9 or tl > BENCH_SHOT[0] + 6.6:      # idle: a little sway, waiting
            q["shoulder_pan"] += 0.15 * math.sin(2 * math.pi * t / (2 * BAR))
            q["wrist_flex"] += 0.12 * math.sin(2 * math.pi * t / BAR)
        return q

    def update(self, t):
        Wf = self.f.apply(self.q_at(t - self.LAG))
        self.l.apply(self.q_at(t))
        tl = t % AD_LEN
        if tl < self.hold[0]:
            M = self.in_bowl
        elif tl <= self.hold[1]:
            M = self.Rf @ Wf[self.tip] @ self.off
        else:
            M = self.on_tree
        set_matrix(self.bauble, M)


class OMXPair:
    """ROBOTIS OMX: OMX-F follower and OMX-L leader (teleoperation, the follower 0.12 s behind). During its shot the
    follower stacks a small present on a bigger one."""
    ARM = ["joint1", "joint2", "joint3", "joint4", "joint5"]
    LAG = 0.12

    def __init__(self):
        self.fpath, self.lpath = "/World/Robots/OMX_Follower", "/World/Robots/OMX_Leader"
        fill = UsdLux.SphereLight.Define(stage, "/World/Lights/OMXFill")       # the bench's right end is dim
        fill.CreateRadiusAttr(0.25)
        fill.CreateIntensityAttr(2200.0)
        fill.CreateColorTemperatureAttr(3400.0)
        fill.CreateEnableColorTemperatureAttr(True)
        light_xf(fill, (BENCH[0] + 0.75, BENCH[1] - 0.9, 1.55))
        fill.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool).Set(False)
        self.f = ref_robot(self.fpath, OMX_F_USD)
        self.l = ref_robot(self.lpath, OMX_L_USD)
        bx, by = BENCH
        self.Rf = _pose(bx + 0.92, by + 0.13, BENCH_H, -math.pi / 2)
        self.Rl = _pose(bx + 0.62, by + 0.13, BENCH_H, -math.pi / 2)
        set_matrix(self.fpath, self.Rf)
        set_matrix(self.lpath, self.Rl)
        urdf_colours(self.fpath, ROOT / "assets" / "omx" / "src" / "omx_f.urdf")
        urdf_colours(self.lpath, ROOT / "assets" / "omx" / "src" / "omx_l.urdf")
        W0 = self.f.fk({})
        self.tip = "end_effector_link"
        d = W0[self.tip][:3, 3] - W0["link5"][:3, 3]
        self.point = W0[self.tip][:3, :3].T @ (d / np.linalg.norm(d))       # finger direction in the tip frame
        inv = np.linalg.inv(self.Rf)
        # presents: a small one (picked) and a bigger one it goes on
        root = "/World/Bench"
        g, big = 0.045, 0.07
        self.p_small = np.array([bx + 0.76, by - 0.13, BENCH_H])
        self.p_big = np.array([bx + 1.0, by - 0.12, BENCH_H])
        box(f"{root}/OMXBig", (1.0, -0.12, BENCH_H + big / 2), (big, big, big), pbr("OMXBigWrap", (0.1, 0.25, 0.6), 0.5))
        box(f"{root}/OMXBigRibbon", (1.0, -0.12, BENCH_H + big / 2), (big + 0.003, 0.012, big + 0.003),
            pbr("OMXBigRibbon", (0.95, 0.85, 0.4), 0.3, 0.4))
        self.gift = "/World/Robots/OMXGift"      # world pose: not under the (offset) bench
        UsdGeom.Xform.Define(stage, self.gift)
        box(f"{self.gift}/Box", (0, 0, -g / 2), (g, g, g), pbr("OMXSmallWrap", (0.85, 0.08, 0.1), 0.5))
        box(f"{self.gift}/Ribbon", (0, 0, -g / 2), (0.01, g + 0.003, g + 0.003), pbr("OMXSmallRibbon", (0.97, 0.97, 0.95), 0.4))
        # the gift's frame is its top centre: picked there (fingers down), set down centred on the big one
        pick = self.p_small + [0, 0, g]
        place = self.p_big + [0, 0, big + g]
        down = np.array([0, 0, -1.0])

        def local(p):
            return (inv @ np.array([*p, 1.0]))[:3]
        grip_at = np.array([0, 0, -0.012])             # the fingers hold it 12 mm below its top
        targets = {"rest": ((pick + place) / 2 + [0, 0.05, 0.16], None),
                   "above_pick": (pick + grip_at + [0, 0, 0.08], down), "at_pick": (pick + grip_at, down),
                   "above_place": (place + grip_at + [0, 0, 0.08], down),
                   "at_place": (place + grip_at + [0, 0, 0.003], down)}
        q = {"joint2": -0.3, "joint3": 0.3}
        self.key = {}
        for name in ("rest", "above_pick", "at_pick", "above_place", "at_place"):
            p, ax = targets[name]
            q, err = ik_point(self.f, q, self.ARM, self.tip, local(p), self.point if ax is not None else None, ax)
            self.key[name] = dict(q)
            print(f"[christmas] OMX {name}: position error {err * 1000:.1f} mm", flush=True)
        s0 = OMX_SHOT[0]
        self.timeline = [(0.0, "rest"), (s0 - 0.6, "rest"), (s0 + 0.4, "above_pick"), (s0 + 1.0, "at_pick"),
                         (s0 + 1.3, "at_pick"), (s0 + 1.9, "above_pick"), (s0 + 2.9, "above_place"),
                         (s0 + 3.5, "at_place"), (s0 + 3.8, "at_place"), (s0 + 4.4, "above_place"), (s0 + 5.3, "rest"),
                         (AD_LEN, "rest")]
        self.grip = [(0.0, 0.5), (s0 + 1.0, 0.5), (s0 + 1.25, 0.12), (s0 + 3.5, 0.12), (s0 + 3.75, 0.5), (AD_LEN, 0.5)]
        self.hold = (s0 + 1.25, s0 + 3.75)
        Wp = self.f.fk(self.key["at_pick"])
        self.off = np.linalg.inv(self.Rf @ Wp[self.tip]) @ _trans(pick)
        self.at_start = _trans(pick)
        self.at_end = _trans(place)

    def q_at(self, t):
        tl = t % AD_LEN
        for (t0, a), (t1, b) in zip(self.timeline, self.timeline[1:]):
            if t0 <= tl <= t1:
                u = _smooth((tl - t0) / max(1e-6, t1 - t0))
                q = {n: (1 - u) * self.key[a][n] + u * self.key[b][n] for n in self.ARM}
                break
        for (t0, a), (t1, b) in zip(self.grip, self.grip[1:]):
            if t0 <= tl <= t1:
                g = a + (b - a) * _smooth((tl - t0) / max(1e-6, t1 - t0))
                break
        q["gripper_joint_1"], q["gripper_joint_2"] = g, -g
        if tl < OMX_SHOT[0] - 0.6 or tl > OMX_SHOT[0] + 5.3:          # idle: a slow look around
            q["joint1"] += 0.25 * math.sin(2 * math.pi * t / (4 * BAR))
            q["joint4"] += 0.12 * math.sin(2 * math.pi * t / BAR)
        return q

    def update(self, t):
        Wf = self.f.apply(self.q_at(t - self.LAG))
        ql = self.q_at(t)
        ql.pop("gripper_joint_2")
        self.l.apply(ql)
        tl = t % AD_LEN
        if tl < self.hold[0]:
            M = self.at_start
        elif tl <= self.hold[1]:
            M = self.Rf @ Wf[self.tip] @ self.off
        else:
            M = self.at_end
        set_matrix(self.gift, M)


class LeLamp:
    """LeLamp (Human Computer Lab): an expressive lamp robot, glowing, nodding with the music and looking around."""

    def __init__(self, xy, look_at):
        self.path = "/World/Robots/LeLamp"
        self.pup = ref_robot(self.path, LELAMP_USD)
        W0 = self.pup.fk({})
        head = W0["diffuser"][:3, 3]
        yaw = math.atan2(look_at[1] - xy[1], look_at[0] - xy[0]) - math.atan2(head[1], head[0])
        set_matrix(self.path, _pose(xy[0], xy[1], BENCH_H, yaw))
        blue = pbr("LeLampBlue", (0.16, 0.33, 0.86), 0.45)
        black = pbr("LeLampServo", (0.06, 0.06, 0.07), 0.45)
        light, self.light = glow("LeLampLight", (1.0, 0.85, 0.6), 3500.0, base=(1.0, 0.95, 0.85))
        colour_parts(self.path, lambda n: light if "diffuser" in n else black if ("scs" in n or "sts" in n or "ge_" in n)
                     else blue)
        self.names = sorted(self.pup.dof_names)

    def update(self, t):
        b = t / BEAT
        nod = 0.5 + 0.5 * math.cos(2 * math.pi * b)
        q = {"joint_1": 0.35 * math.sin(2 * math.pi * t / (4 * BAR)),
             "joint_2": 0.10 * math.sin(2 * math.pi * t / (2 * BAR)),
             "joint_3": 0.12 * nod - 0.06,
             "joint_4": 0.18 * nod - 0.09,
             "joint_5": 0.25 * math.sin(2 * math.pi * t / BAR)}
        self.pup.apply(q)
        self.light.Set(float(3000.0 + 1200.0 * nod))


class XLeRobot:
    """XLeRobot (Vector-Wangel): dual-arm mobile robot dancing by the window: body swaying, arms waving in turn on
    the beat, grippers clapping, head nodding."""

    def __init__(self):
        self.path = "/World/Robots/XLeRobot"
        self.pup = ref_robot(self.path, XLE_USD)
        urdf_colours(self.path, ROOT / "assets" / "xlerobot" / "src" / "xlerobot.urdf")
        fill = UsdLux.SphereLight.Define(stage, "/World/Lights/XLeFill")     # the window corner is dark
        fill.CreateRadiusAttr(0.25)
        fill.CreateIntensityAttr(2500.0)
        fill.CreateColorTemperatureAttr(3200.0)
        fill.CreateEnableColorTemperatureAttr(True)
        light_xf(fill, (XLE_POS[0] - 0.8, XLE_POS[1] - 0.8, 1.6))
        fill.GetPrim().CreateAttribute("visibleInPrimaryRay", Sdf.ValueTypeNames.Bool).Set(False)
        look = np.array([0.6, 0.5]) - XLE_POS
        self.yaw0 = math.atan2(look[1], look[0])                    # its arms (+x) toward the room
        self.pos = (XLE_POS[0], XLE_POS[1], self.yaw0)

    def update(self, t):
        b = t / BEAT
        sway = 0.30 * math.sin(2 * math.pi * t / (2 * BAR))
        set_matrix(self.path, _pose(XLE_POS[0], XLE_POS[1], 0.0, self.yaw0 + sway))
        up1 = 0.5 + 0.5 * math.sin(math.pi * b)                    # arms take turns, one beat each
        up2 = 1.0 - up1
        q = {"Rotation": 0.45 * math.sin(2 * math.pi * t / BAR), "Rotation_2": -0.45 * math.sin(2 * math.pi * t / BAR),
             # Pitch > 0 raises an arm (0 = straight forward), Elbow > 0 bends the forearm down
             "Pitch": 0.1 + 1.25 * up1, "Elbow": 0.7 - 0.5 * up1, "Wrist_Pitch": 0.5 * math.sin(2 * math.pi * b),
             "Pitch_2": 0.1 + 1.25 * up2, "Elbow_2": 0.7 - 0.5 * up2, "Wrist_Pitch_2": 0.5 * math.sin(2 * math.pi * b + 1),
             "Wrist_Roll": 0.4 * math.sin(2 * math.pi * t / BAR), "Wrist_Roll_2": -0.4 * math.sin(2 * math.pi * t / BAR),
             "Jaw": 0.35 + 0.35 * math.cos(2 * math.pi * b), "Jaw_2": 0.35 + 0.35 * math.cos(2 * math.pi * b),
             "head_pan_joint": 0.45 * math.sin(2 * math.pi * t / (4 * BAR)),
             "head_tilt_joint": 0.15 + 0.12 * math.cos(2 * math.pi * b)}
        self.pup.apply(q)


def _pose(x, y, z, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    M = np.eye(4)
    M[:2, :2] = [[c, -s], [s, c]]
    M[:3, 3] = [x, y, z]
    return M


# --------------------------------------------------------------------------- animation of lights
class LightShow:
    def __init__(self, serial, star, fire, flames, rng):
        self.s = serial
        self.star_inp, self.star_light = star
        self.fire = fire
        self.flames = flames
        self.rng = rng

    def update(self, t, mode="auto", star=True, fire=True):
        nph = self.s["nph"]
        names = {"chase": 0, "twinkle": 1, "breathe": 2, "party": 3, "off": 4}
        mode = int(t // 12) % 3 if mode == "auto" else names[mode]   # auto: chase -> twinkle -> slow breathe
        for (c, ph), (mat, inp) in self.s["groups"].items():
            if mode == 0:
                k = 0.5 + 0.5 * math.cos(2 * math.pi * (t * 1.2 - ph / nph))
                level = 0.08 + 0.92 * k ** 3
            elif mode == 1:
                level = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(7.3 * t + 2.9 * ph + 1.7 * c)) ** 4
            elif mode == 2:
                level = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(1.4 * t + 0.4 * c))
            elif mode == 3:                         # party: each colour flashes on its own beat
                b = t / BEAT
                level = 0.1 + 0.9 * (1.0 if int(b * 2 + c) % 4 == 0 else 0.15) * (0.6 + 0.4 * math.sin(9 * t + ph))
            else:
                level = 0.0
            inp.Set(float(9000.0 * level))
        for sl, c in self.s["lights"]:
            sl.GetIntensityAttr().Set(0.0 if mode == 4 else float(6000.0 + 5000.0 * (0.5 + 0.5 * math.sin(2.0 * t + 1.3 * c))))
        self.star_inp.Set(float(5000.0 + 2500.0 * math.sin(1.7 * t)) if star else 0.0)
        f = 0.75 + 0.15 * math.sin(11 * t) + 0.1 * math.sin(23 * t + 1.3)
        self.fire.GetIntensityAttr().Set(float(15000.0 * f) if fire else 0.0)
        for c, inp, h in self.flames:
            UsdGeom.Imageable(c.GetPrim()).GetVisibilityAttr().Set("inherited" if fire else "invisible")
        for i, (c, inp, h) in enumerate(self.flames):
            sz = 1.0 + 0.18 * math.sin(9 * t + 1.7 * i) + 0.08 * math.sin(21 * t + i)
            ops = UsdGeom.Xformable(c.GetPrim()).GetOrderedXformOps()
            if len(ops) < 2:
                UsdGeom.Xformable(c.GetPrim()).AddScaleOp()
                ops = UsdGeom.Xformable(c.GetPrim()).GetOrderedXformOps()
            ops[-1].Set(Gf.Vec3f(1.0, 1.0, float(sz)))


# --------------------------------------------------------------------------- recording
class Recorder:
    def __init__(self, cam_path, out: Path, w, h, fps):
        self.out = out
        out.parent.mkdir(parents=True, exist_ok=True)
        self.rp = rep.create.render_product(cam_path, (w, h))
        self.an = rep.AnnotatorRegistry.get_annotator("rgb")
        self.an.attach([self.rp])
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
             "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
             "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
        self.frames = 0

    def grab(self):
        d = self.an.get_data()
        if d is None or d.size == 0:
            return
        self.proc.stdin.write(np.ascontiguousarray(d[..., :3]).tobytes())
        self.frames += 1

    def close(self):
        self.proc.stdin.close()
        self.proc.wait()
        print(f"[christmas] wrote {self.out} ({self.frames} frames)", flush=True)


# --------------------------------------------------------------------------- main
def build_scene():
    global stage
    ctx = omni.usd.get_context()
    ctx.new_stage()
    stage = ctx.get_stage()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    UsdGeom.Xform.Define(stage, "/World")
    stage.SetDefaultPrim(stage.GetPrimAtPath("/World"))
    rng = random.Random(7)
    build_room()
    flames = build_fireplace()
    build_furniture()
    build_table_and_mantel_props()
    build_stockings()
    build_tree()
    build_ornaments(rng)
    star = build_star()
    serial = build_serial_lights(rng)
    build_gifts(rng)
    fire = build_lights()
    look_at_camera("/World/Cameras/Main", MAIN_EYE, MAIN_TGT, focal=20.0)
    look_at_camera("/World/Cameras/Low", LOW_EYE, LOW_TGT, focal=24.0)
    e, tg = orbit_pose(0.0)
    look_at_camera("/World/Cameras/Orbit", e, tg, focal=20.0)
    look_at_camera("/World/Cameras/Tour", MAIN_EYE, MAIN_TGT, focal=20.0)
    look_at_camera("/World/Cameras/Ad", MAIN_EYE, MAIN_TGT, focal=20.0)
    robots = {"ducks": Ducks(), "kiwi": LeKiwi(), "wagon": ReBotWagon()}
    # two Reachy Minis singing on the coffee table (at its two ends, facing the tree), and Cosmo Owl
    top = table_top("/World/Furniture/CoffeeTable", default=0.42)
    cx, cy = TABLE
    robots["reachy"] = [ReachyMini(0, (cx + 0.12, cy - 0.47), top, (cx + 1.5, cy - 0.45), -1.0),
                        ReachyMini(1, (cx + 0.12, cy - 0.15), top, (cx + 1.5, cy - 0.17), 1.0)]
    robots["cosmo"] = CosmoOwl()
    if ARGS.version == 2:
        robots["bench"] = Workbench()
        robots["xle"] = XLeRobot()
    robots["tour"] = Tour(robots)
    robots["ad"] = AdCam(robots)
    show = LightShow(serial, star, fire, flames, rng)
    return robots, show


def animate(robots, show, t, dt):
    robots["ducks"].update(t)
    robots["kiwi"].update(t, dt)
    robots["wagon"].update(t, dt)
    for r in robots["reachy"]:
        r.update(t)
    robots["cosmo"].update(t)
    for k in ("bench", "xle"):
        if k in robots:
            robots[k].update(t)
    show.update(t)


def main():
    robots, show = build_scene()
    animate(robots, show, 0.0, 0.0)
    for _ in range(10):
        simulation_app.update()
    if ARGS.save_scene and str(ARGS.save_scene) not in ("", "."):
        ARGS.save_scene.parent.mkdir(parents=True, exist_ok=True)
        stage.GetRootLayer().Export(str(ARGS.save_scene))
        print(f"[christmas] scene saved to {ARGS.save_scene}", flush=True)

    if ARGS.ad_stills:
        from PIL import Image
        ARGS.ad_stills.mkdir(parents=True, exist_ok=True)
        cam = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Ad"))
        rp = rep.create.render_product("/World/Cameras/Ad", (1280, 720))
        an = rep.AnnotatorRegistry.get_annotator("rgb")
        an.attach([rp])
        ad = robots["ad"]
        times = []
        for i, (b0, name) in enumerate(AdCam.SHOTS):
            b1 = AdCam.SHOTS[i + 1][0] if i + 1 < len(AdCam.SHOTS) else AD_BARS
            times += [(f"{i}_{name}_a", (b0 + 0.25 * (b1 - b0)) * BAR), (f"{i}_{name}_b", (b0 + 0.75 * (b1 - b0)) * BAR)]
        t, dt = 0.0, 1 / 30
        for label, ts in times:
            while t < ts:
                animate(robots, show, t, dt)
                t += dt
            ad.eye = None
            ad.update(t, dt, cam)
            for _ in range(24):
                rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
            Image.fromarray(an.get_data()[..., :3]).save(ARGS.ad_stills / f"{label}.png")
            print(f"[christmas] ad still {label} t={t:.2f}", flush=True)
        simulation_app.close()
        return

    if ARGS.preview:
        from PIL import Image
        ARGS.preview.mkdir(parents=True, exist_ok=True)
        t = ARGS.preview_time
        for k in range(int(t * 30)):
            animate(robots, show, k / 30, 1 / 30)
        wagon_xy = np.array(UsdGeom.Xformable(stage.GetPrimAtPath("/World/Robots/Wagon")).ComputeLocalToWorldTransform(0).ExtractTranslation())
        kiwi_xy = np.array(UsdGeom.Xformable(stage.GetPrimAtPath("/World/Robots/LeKiwi")).ComputeLocalToWorldTransform(0).ExtractTranslation())
        duck_xy = np.array(UsdGeom.Xformable(stage.GetPrimAtPath("/World/Robots/Duck_1")).ComputeLocalToWorldTransform(0).ExtractTranslation())

        def near(p, d=0.9, h=0.55, tz=0.25):
            v = np.array([p[0] - TREE[0], p[1] - TREE[1]])
            v = v / max(1e-6, np.linalg.norm(v))
            eye = (p[0] + v[0] * d - 0.3 * v[1], p[1] + v[1] * d + 0.3 * v[0], h)
            return eye, (p[0], p[1], tz)
        shots = {"main": (MAIN_EYE, MAIN_TGT, 20.0), "low": (LOW_EYE, LOW_TGT, 24.0),
                 "orbit": (*orbit_pose(t), 20.0),
                 "top": ((TREE[0], TREE[1] - 0.01, 6.5), (TREE[0], TREE[1], 0.0), 12.0),
                 "wagon": (*near(wagon_xy, 1.0, 0.7, 0.35), 24.0), "kiwi": (*near(kiwi_xy, 0.9, 0.55, 0.2), 24.0),
                 "ducks": (*near(duck_xy, 0.7, 0.35, 0.13), 24.0),
                 "fireplace": ((FX + 0.5, 0.9, 1.2), (FX, 3.0, 0.95), 20.0)}
        for name, (eye, tgt, focal) in shots.items():
            UsdGeom.Imageable(stage.GetPrimAtPath("/World/Room/Ceiling")).GetVisibilityAttr().Set(
                "invisible" if name == "top" else "inherited")
            cam = look_at_camera(f"/World/Cameras/Preview_{name}", eye, tgt, focal)
            rp = rep.create.render_product(str(cam.GetPath()), (1280, 720))
            an = rep.AnnotatorRegistry.get_annotator("rgb")
            an.attach([rp])
            for _ in range(30):
                rep.orchestrator.step(rt_subframes=4, delta_time=0.0, pause_timeline=False)
            Image.fromarray(an.get_data()[..., :3]).save(ARGS.preview / f"{name}.png")
            an.detach()
            print(f"[christmas] preview {name}", flush=True)
        simulation_app.close()
        return

    set_camera_view(eye=list(MAIN_EYE), target=list(MAIN_TGT), camera_prim_path="/OmniverseKit_Persp")
    rec = None
    if ARGS.record:
        cam = {"main": "/World/Cameras/Main", "orbit": "/World/Cameras/Orbit", "low": "/World/Cameras/Low",
               "tour": "/World/Cameras/Tour", "ad": "/World/Cameras/Ad"}[ARGS.cam]
        rec = Recorder(cam, ARGS.record, ARGS.width, ARGS.height, ARGS.fps)
        dt = 1.0 / ARGS.fps
        duration = ARGS.duration or (AD_LEN if ARGS.cam == "ad" else 50.0)
        n = int(round(duration * ARGS.fps))
        adcam = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Ad"))
        orbit = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Orbit"))
        tour = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Tour"))
        t0 = time.time()
        for k in range(n):
            t = k * dt
            animate(robots, show, t, dt)
            set_look(orbit, *orbit_pose(t))
            robots["tour"].update(t, dt, tour)
            robots["ad"].update(t, dt, adcam)
            rep.orchestrator.step(rt_subframes=ARGS.subframes, delta_time=0.0, pause_timeline=False)
            rec.grab()
            if k % 60 == 0:
                print(f"[christmas] frame {k}/{n}  {time.time() - t0:.0f}s", flush=True)
        rec.close()
        if ARGS.headless:
            simulation_app.close()
            return
    # live GUI loop (real time)
    t, last = 0.0, time.perf_counter()
    orbit = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Orbit"))
    tour = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Tour"))
    adcam = UsdGeom.Camera(stage.GetPrimAtPath("/World/Cameras/Ad"))
    print("[christmas] running. Viewport camera menu: Main / Tour (cinematic) / Ad (the advert's cut) / Orbit / Low. "
          "Close the window to quit.",
          flush=True)
    director = None
    if not ARGS.no_director:
        from director import Director
        director = Director(sys.modules[__name__], robots, show, ARGS.port, OUT_DIR, ROOT / "logs" / "director.jsonl")
        director.set_view("wide")
    while simulation_app.is_running():
        now = time.perf_counter()
        dt = min(0.1, now - last)
        last = now
        t += dt
        if director is not None:
            director.pump()
            director.tick(dt)
            simulation_app.update()
            continue
        animate(robots, show, t, dt)
        set_look(orbit, *orbit_pose(t))
        robots["tour"].update(t, dt, tour)
        robots["ad"].update(t, dt, adcam)
        simulation_app.update()
    simulation_app.close()


if __name__ == "__main__":
    main()
