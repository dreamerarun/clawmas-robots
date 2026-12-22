"""Kinematic puppet for USD robot articulations (no physics).

Reads the physics joints of a robot asset (body0/body1, localPos/Rot 0/1, axis) from its own USD,
computes forward kinematics for given joint values and writes every link's transform into the scene.
The robots are therefore animated exactly (no falling, no drift) and the scene needs no physics.

Joint convention = PhysX's: for a revolute joint with angle q about the joint-frame axis,
    W(body1) = W(body0) * L0 * Rot(axis, q) * inv(L1)
where L0/L1 are the joint frames in body0/body1. Prismatic joints translate along the axis.
"""
from __future__ import annotations

import math

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics


def _m(gf_matrix) -> np.ndarray:
    """Gf (row-vector) matrix -> numpy column-vector 4x4."""
    return np.array(gf_matrix, dtype=np.float64).T


def _frame(pos, rot) -> np.ndarray:
    q = Gf.Quatd(rot.GetReal(), Gf.Vec3d(rot.GetImaginary()))
    R = _m(Gf.Matrix4d().SetRotate(q))
    R[:3, 3] = [pos[0], pos[1], pos[2]]
    return R


def _axis_motion(axis: str, q: float, prismatic: bool) -> np.ndarray:
    T = np.eye(4)
    i = "XYZ".index(axis or "X")
    if prismatic:
        T[i, 3] = q
        return T
    c, s = math.cos(q), math.sin(q)
    j, k = (i + 1) % 3, (i + 2) % 3
    T[j, j], T[j, k], T[k, j], T[k, k] = c, -s, s, c
    return T


def _strip_scale(M: np.ndarray) -> np.ndarray:
    M = M.copy()
    for c in range(3):
        n = np.linalg.norm(M[:3, c])
        if n > 1e-9:
            M[:3, c] /= n
    return M


class Puppet:
    """Animate a referenced robot asset in `stage` under `root_path` by forward kinematics."""

    def __init__(self, stage: Usd.Stage, root_path: str, asset_usd: str, variants: dict | None = None):
        self.stage = stage
        self.root_path = root_path
        src = Usd.Stage.Open(str(asset_usd))
        dp = src.GetDefaultPrim()
        for k, v in (variants or {}).items():
            if dp.GetVariantSets().HasVariantSet(k):
                dp.GetVariantSet(k).SetVariantSelection(v)
        self.src_root = dp.GetPath()
        cache = UsdGeom.XformCache(0)
        root_inv = np.linalg.inv(_m(cache.GetLocalToWorldTransform(dp)))

        def rel(p: Sdf.Path) -> str:
            return str(p.MakeRelativePath(self.src_root))

        self.joints = []          # (name, parent_rel, child_rel, L0, inv(L1), axis, prismatic)
        children = set()
        bodies = set()
        for prim in Usd.PrimRange(dp):
            if not prim.IsA(UsdPhysics.Joint):
                continue
            j = UsdPhysics.Joint(prim)
            b0 = j.GetBody0Rel().GetTargets()
            b1 = j.GetBody1Rel().GetTargets()
            if not b0 or not b1:
                continue
            if prim.HasAttribute("physics:excludeFromArticulation") and prim.GetAttribute(
                    "physics:excludeFromArticulation").Get():
                continue
            L0 = _frame(j.GetLocalPos0Attr().Get(), j.GetLocalRot0Attr().Get())
            L1 = _frame(j.GetLocalPos1Attr().Get(), j.GetLocalRot1Attr().Get())
            # the joint frame positions are given in the bodies' (possibly scaled) local space
            s0 = np.linalg.norm(_m(cache.GetLocalToWorldTransform(src.GetPrimAtPath(b0[0])))[:3, :3], axis=0)
            s1 = np.linalg.norm(_m(cache.GetLocalToWorldTransform(src.GetPrimAtPath(b1[0])))[:3, :3], axis=0)
            L0[:3, 3] *= s0
            L1[:3, 3] *= s1
            ax = prim.GetAttribute("physics:axis").Get() if prim.HasAttribute("physics:axis") else None
            self.joints.append((prim.GetName(), rel(b0[0]), rel(b1[0]), L0, np.linalg.inv(L1), ax or "X",
                                prim.IsA(UsdPhysics.PrismaticJoint), prim.IsA(UsdPhysics.FixedJoint)))
            children.add(rel(b1[0]))
            bodies |= {rel(b0[0]), rel(b1[0])}
        self.roots = sorted(bodies - children)
        # authored poses (asset frame, scale stripped) for roots and for validation
        self.authored = {b: _strip_scale(root_inv @ _m(cache.GetLocalToWorldTransform(src.GetPrimAtPath(
            self.src_root.AppendPath(b))))) for b in bodies}
        self.scale = {b: np.linalg.norm((root_inv @ _m(cache.GetLocalToWorldTransform(src.GetPrimAtPath(
            self.src_root.AppendPath(b)))))[:3, :3], axis=0) for b in bodies}
        # order joints parent-before-child
        order, known = [], set(self.roots)
        pending = list(self.joints)
        while pending:
            progressed = False
            for jt in list(pending):
                if jt[1] in known:
                    order.append(jt)
                    known.add(jt[2])
                    pending.remove(jt)
                    progressed = True
            if not progressed:
                raise RuntimeError(f"{asset_usd}: joint loop or detached bodies: {[j[0] for j in pending]}")
        self.joints = order
        self.dof_names = [j[0] for j in self.joints if not j[7]]
        self.bodies = sorted(bodies)
        # parent prim of each link in the asset (for nested layouts)
        self.link_parent = {}
        for b in bodies:
            parent = self.src_root.AppendPath(b).GetParentPath()
            self.link_parent[b] = rel(parent) if parent != self.src_root else None
        self.parent_authored = {}
        for b, par in self.link_parent.items():
            if par is not None and par not in bodies:
                self.parent_authored[b] = root_inv @ _m(cache.GetLocalToWorldTransform(src.GetPrimAtPath(
                    self.src_root.AppendPath(par))))
        self._ops = {}

    # ------------------------------------------------------------------ kinematics
    def fk(self, q: dict[str, float]) -> dict[str, np.ndarray]:
        """Link poses in the robot's asset frame (scale stripped) for joint values q (rad / m)."""
        W = {r: self.authored[r] for r in self.roots}
        for name, b0, b1, L0, L1inv, ax, prismatic, fixed in self.joints:
            m = np.eye(4) if fixed else _axis_motion(ax, float(q.get(name, 0.0)), prismatic)
            W[b1] = W[b0] @ L0 @ m @ L1inv
        return W

    def check_zero_pose(self) -> float:
        """Max position error (m) of FK(q=0) against the authored link poses."""
        W = self.fk({})
        return max(float(np.linalg.norm(W[b][:3, 3] - self.authored[b][:3, 3])) for b in W)

    # ------------------------------------------------------------------ scene write-back
    def _op(self, b: str):
        op = self._ops.get(b)
        if op is None:
            prim = self.stage.GetPrimAtPath(f"{self.root_path}/{b}")
            if not prim.IsValid():
                self._ops[b] = False
                return False
            xf = UsdGeom.Xformable(prim)
            xf.ClearXformOpOrder()
            op = xf.AddTransformOp(UsdGeom.XformOp.PrecisionDouble, "puppet")
            self._ops[b] = op
        return op

    def apply(self, q: dict[str, float]) -> dict[str, np.ndarray]:
        W = self.fk(q)
        for b in W:          # create the ops (and the links' prim specs) first: that can't be done in a ChangeBlock
            self._op(b)
        with Sdf.ChangeBlock():
            for b, M in W.items():
                par = self.link_parent[b]
                if par is None:
                    local = M
                elif par in W:
                    local = np.linalg.inv(W[par]) @ M
                else:
                    local = np.linalg.inv(self.parent_authored[b]) @ M
                S = np.diag([*self.scale[b], 1.0])
                op = self._op(b)
                if op:
                    op.Set(Gf.Matrix4d((local @ S).T.tolist()))
        return W


def set_root_pose(stage, path: str, xyz, yaw: float, scale: float = 1.0, roll: float = 0.0, pitch: float = 0.0):
    """Place a robot root prim (translate + rotate ZYX in degrees + uniform scale) with one matrix op."""
    prim = stage.GetPrimAtPath(path)
    xf = UsdGeom.Xformable(prim)
    ops = xf.GetOrderedXformOps()
    if len(ops) != 1 or ops[0].GetOpName() != "xformOp:transform:root":
        xf.ClearXformOpOrder()
        op = xf.AddTransformOp(UsdGeom.XformOp.PrecisionDouble, "root")
    else:
        op = ops[0]
    # Gf is row-vector: scale, then roll (X), pitch (Y), yaw (Z), then translate
    m = (Gf.Matrix4d().SetScale(scale) *
         Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(1, 0, 0), roll)) *
         Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 1, 0), pitch)) *
         Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), yaw)) *
         Gf.Matrix4d().SetTranslate(Gf.Vec3d(*map(float, xyz))))
    op.Set(m)
