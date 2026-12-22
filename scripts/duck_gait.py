#!/usr/bin/env python3
"""Pre-compute a MicroDuck walking cycle by foot-placement inverse kinematics (offline, pxr only).

The cycle is expressed in the trunk frame: the stance foot slides backward at walking speed (so it
stays planted on the floor while the body moves forward), the swing foot moves forward on a raised arc,
and the body sways over the stance foot. Each leg's joints are solved with damped least squares on the
puppet FK (scripts/puppet.py) so the feet stay flat. Writes assets/duck_gait.json.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).parent))
from puppet import Puppet  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DUCK = ROOT / "assets/nvidia/Isaac/6.3/Isaac/IsaacLab/Robots/PollenRobotics/MicroDuck/microduck_walk.usd"

# Isaac Lab MICRODUCK_CFG standing pose
STAND = {"left_hip_yaw": 0.0, "right_hip_yaw": 0.0, "left_hip_roll": -0.0873, "right_hip_roll": 0.0873,
         "left_hip_pitch": -0.4579, "right_hip_pitch": 0.4579, "left_knee": -0.0049, "right_knee": 0.0049,
         "left_ankle": 0.4530, "right_ankle": -0.4530, "neck_pitch": 0.3491, "head_pitch": 0.3491,
         "head_yaw": 0.0, "head_roll": 0.0}
TRUNK = "Geometry/trunk_base"

N = 64            # samples per cycle
PERIOD = 0.50     # s, one full cycle (left step + right step)
SPEED = 0.12      # m/s
CROUCH = float(sys.argv[1]) if len(sys.argv) > 1 else 0.018  # m, trunk lowered while walking (bent knees)
LIFT = 0.022      # m swing-foot clearance
SWAY = 0.009      # m lateral trunk sway
BOB = 0.004       # m trunk bob
DUTY = 0.56       # stance fraction per foot (short double support)

pup = Puppet(Usd.Stage.CreateInMemory(), "/X", str(DUCK))
src = Usd.Stage.Open(str(DUCK))


def rel_to_trunk(W, link):
    return np.linalg.inv(W[TRUNK]) @ W[link]


def foot_link(side):
    return [b for b in pup.bodies if b.endswith(f"ankle_{side}")][0]


W0 = pup.fk(STAND)
legs = {}
for side in ("left", "right"):
    fl = foot_link(side)
    legs[side] = {"link": fl, "joints": [f"{side}_hip_yaw", f"{side}_hip_roll", f"{side}_hip_pitch",
                                         f"{side}_knee", f"{side}_ankle"], "T0": rel_to_trunk(W0, fl)}

# forward axis of the trunk: from the trunk towards the head (neck link), projected on the floor plane
neck = [b for b in pup.bodies if b.endswith("/neck")][0]
up = np.linalg.inv(W0[TRUNK])[:3, :3] @ np.array([0, 0, 1.0])     # world up in trunk frame
lat = legs["left"]["T0"][:3, 3] - legs["right"]["T0"][:3, 3]   # robot's left
lat -= up * (lat @ up)
lat /= np.linalg.norm(lat)
fwd = np.cross(lat, up)
if rel_to_trunk(W0, neck)[:3, 3] @ fwd < 0:   # the head is in front
    fwd = -fwd
print("trunk-frame up", up.round(3), "forward", fwd.round(3), "left", lat.round(3))
print("left foot", legs["left"]["T0"][:3, 3].round(4), "right foot", legs["right"]["T0"][:3, 3].round(4))
assert legs["left"]["T0"][:3, 3] @ lat > legs["right"]["T0"][:3, 3] @ lat, "left/right mix-up"


LIMITS = {}
for prim in src.Traverse():
    if prim.GetName() in STAND and prim.HasAttribute("physics:lowerLimit"):
        LIMITS[prim.GetName()] = (math.radians(prim.GetAttribute("physics:lowerLimit").Get()) * 0.95,
                                  math.radians(prim.GetAttribute("physics:upperLimit").Get()) * 0.95)


def rot_err(Rt, Rc):
    R = Rt @ Rc.T
    ang = math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2)))
    if ang < 1e-9:
        return np.zeros(3)
    v = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / (2 * math.sin(ang))
    return v * ang


def ik(side, target, q):
    leg = legs[side]
    q = dict(q)
    names = leg["joints"]
    for _ in range(60):
        W = pup.fk(q)
        T = rel_to_trunk(W, leg["link"])
        e = np.r_[target[:3, 3] - T[:3, 3], 0.05 * (P_ROT @ rot_err(target[:3, :3], T[:3, :3]))]
        if np.linalg.norm(e[:3]) < 2e-5 and np.linalg.norm(e[3:]) < 1e-4:
            break
        J = np.zeros((6, len(names)))
        for k, n in enumerate(names):
            qq = dict(q)
            qq[n] += 1e-5
            Tk = rel_to_trunk(pup.fk(qq), leg["link"])
            J[:3, k] = (Tk[:3, 3] - T[:3, 3]) / 1e-5
            J[3:, k] = 0.05 * (P_ROT @ rot_err(Tk[:3, :3], T[:3, :3])) / 1e-5
        lam = 1e-5
        dq = J.T @ np.linalg.solve(J @ J.T + lam * np.eye(6), e)
        for k, n in enumerate(names):
            q[n] = float(np.clip(q[n] + np.clip(dq[k], -0.08, 0.08), *LIMITS[n]))
    return q, float(np.linalg.norm(e[:3]))


# keep foot pitch (about `lat`) and yaw (about `up`) flat; foot roll follows the hip roll (no ankle roll)
P_ROT = np.outer(lat, lat) + np.outer(up, up)


def foot_offset(phase):
    """(forward, lift) displacement of a foot from its neutral spot, phase in [0,1); stance first."""
    stride = SPEED * PERIOD   # body travel per cycle = foot travel during stance
    if phase < DUTY:
        s = phase / DUTY
        return stride * (0.5 - s), 0.0
    s = (phase - DUTY) / (1 - DUTY)
    sm = 0.5 - 0.5 * math.cos(math.pi * s)
    return stride * (-0.5 + sm), LIFT * math.sin(math.pi * s)


table = []
q = dict(STAND)
worst = 0.0
for i in range(N):
    ph = i / N
    sway = SWAY * math.sin(2 * math.pi * ph + 0.5 * math.pi * DUTY)   # towards the left foot in its stance
    bob = BOB * math.cos(4 * math.pi * ph)
    row = {}
    for side, off in (("left", 0.0), ("right", 0.5)):
        f, lift = foot_offset((ph + off) % 1.0)
        T = legs[side]["T0"].copy()
        T[:3, 3] += fwd * f + up * (lift - bob + CROUCH) - lat * sway
        q, err = ik(side, T, q if i else STAND)
        worst = max(worst, err)
        if err > 1e-3:
            print(f"  phase {ph:.3f} {side} miss {err * 1000:.1f} mm", {n: round(q[n], 3) for n in legs[side]["joints"]})
        row.update({n: q[n] for n in legs[side]["joints"]})
    table.append(row)
print(f"IK worst position error {worst * 1000:.3f} mm over {N} samples")

# foot sole height: lowest geometry point of the ankle-link subtree, in the ankle-link frame
bbc = UsdGeom.BBoxCache(0, ["default", "render"])
soles = {}
for side in ("left", "right"):
    lp = src.GetDefaultPrim().GetPath().AppendPath(legs[side]["link"])
    soles[side] = bbc.ComputeRelativeBound(src.GetPrimAtPath(lp), src.GetPrimAtPath(lp)).ComputeAlignedRange()
# height of the trunk above the floor when standing: lowest sole corner in the trunk frame (along `up`)
low = 0.0
for side in ("left", "right"):
    r = soles[side]
    T = legs[side]["T0"]
    for cx in (r.GetMin()[0], r.GetMax()[0]):
        for cy in (r.GetMin()[1], r.GetMax()[1]):
            for cz in (r.GetMin()[2], r.GetMax()[2]):
                p = T @ np.array([cx, cy, cz, 1.0])
                low = min(low, float(p[:3] @ up))
print("trunk height above floor when standing", round(-low, 4))

out = {"crouch": CROUCH, "period": PERIOD, "speed": SPEED, "bob": BOB, "n": N, "stand": STAND, "trunk_height": -low,
       "forward_in_trunk": fwd.tolist(), "up_in_trunk": up.tolist(), "table": table}
(ROOT / "assets" / "duck_gait.json").write_text(json.dumps(out))
print("wrote assets/duck_gait.json")
