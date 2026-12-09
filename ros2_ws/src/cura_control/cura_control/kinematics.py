"""Forward and inverse kinematics for the Cura manipulator.

The arm is a 3-DOF serial chain defined in
``cura_description/urdf/joints.xacro``::

    base_link
      +-- arm_base_rotation  (revolute, yaw about +Z)
            +-- Shoulder_1
                  +-- shoulder_joint  (revolute, pitch)
                        +-- Arm_1
                              +-- elbow_joint  (revolute, pitch)
                                    +-- Forearm_1  -> tool point

The joint origins, roll-pitch-yaw offsets and axes below are copied verbatim
from the URDF so the model matches the Gazebo simulation exactly.  The chain
is solved both ways:

* :func:`forward_kinematics` - joint angles -> Cartesian tool position.
* :func:`inverse_kinematics` - Cartesian tool position -> joint angles
  (damped least-squares on the geometric Jacobian, which handles the real
  link offsets without any hand-simplification).

The module is dependency light (only numpy) and can be run directly to
sanity-check the pipeline::

    python3 -m cura_control.kinematics
"""

from __future__ import annotations

import math

import numpy as np

PI = math.pi

#: Arm joint names, in the order used by the controller / IK solution vector.
JOINT_NAMES = ("arm_base_rotation", "shoulder_joint", "elbow_joint")

#: Per-joint URDF data: (origin xyz, origin rpy, rotation axis).
#: Taken from cura_description/urdf/joints.xacro.
_ARM_JOINTS = (
    ((0.0, 0.0, 0.1538), (PI, 0.0, 0.0), (0.0, 0.0, 1.0)),
    ((0.0, 0.0306, -0.0625), (PI / 2.0, PI, -PI), (0.0, 0.0, 1.0)),
    ((0.0, 0.3546, -0.0267), (0.0, 0.0, PI), (0.0, 0.0, 1.0)),
)

#: Soft joint limits used for clamping IK solutions (radians).
JOINT_LIMITS = np.array(
    [
        [-PI, PI],      # arm_base_rotation (full yaw)
        [-2.6, 2.6],    # shoulder_joint
        [-2.8, 2.8],    # elbow_joint
    ],
    dtype=float,
)

#: TCP (Tool Center Point) expressed in the Forearm_1 frame (metres).
#: Points at the physical fore-arm tip (end of the forearm) so IK moves the
#: real end effector.  Matches ``tcp_joint`` in cura.xacro.
TOOL_OFFSET = np.array([0.0, -0.2385, -0.0057], dtype=float)


# ---------------------------------------------------------------------------
# Small homogeneous-transform helpers
# ---------------------------------------------------------------------------
def _rpy_matrix(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """URDF fixed-axis roll/pitch/yaw -> 3x3 rotation matrix."""
    cr, sr = math.cos(roll), math.sin(roll)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cr, -sr], [0.0, sr, cr]])
    ry = np.array([[cp, 0.0, sp], [0.0, 1.0, 0.0], [-sp, 0.0, cp]])
    rz = np.array([[cy, -sy, 0.0], [sy, cy, 0.0], [0.0, 0.0, 1.0]])
    return rz @ ry @ rx


def _transform(xyz, rpy) -> np.ndarray:
    m = np.eye(4)
    m[:3, :3] = _rpy_matrix(*rpy)
    m[:3, 3] = xyz
    return m


def _rot_axis(axis, theta: float) -> np.ndarray:
    """Rodrigues rotation about ``axis`` by ``theta`` as a 4x4 transform."""
    axis = np.asarray(axis, dtype=float)
    axis = axis / np.linalg.norm(axis)
    x, y, z = axis
    c, s = math.cos(theta), math.sin(theta)
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    r = np.eye(3) * c + s * k + (1.0 - c) * np.outer(axis, axis)
    m = np.eye(4)
    m[:3, :3] = r
    return m


def _tool_transform() -> np.ndarray:
    return _transform(TOOL_OFFSET, (0.0, 0.0, 0.0))


# ---------------------------------------------------------------------------
# Forward kinematics
# ---------------------------------------------------------------------------
def forward_kinematics(q) -> np.ndarray:
    """Return the Cartesian tool position (x, y, z) for joint angles ``q``."""
    m = np.eye(4)
    for (xyz, rpy, axis), theta in zip(_ARM_JOINTS, q):
        m = m @ _transform(xyz, rpy) @ _rot_axis(axis, theta)
    m = m @ _tool_transform()
    return m[:3, 3].copy()


def jacobian(q, eps: float = 1e-6) -> np.ndarray:
    """Numerical 3x3 geometric Jacobian of the tool position."""
    q = np.asarray(q, dtype=float)
    p0 = forward_kinematics(q)
    jac = np.zeros((3, 3))
    for i in range(3):
        dq = q.copy()
        dq[i] += eps
        jac[:, i] = (forward_kinematics(dq) - p0) / eps
    return jac


# ---------------------------------------------------------------------------
# Inverse kinematics
# ---------------------------------------------------------------------------
def _wrap(angle: float) -> float:
    return (angle + PI) % (2.0 * PI) - PI


def _clamp_joints(q: np.ndarray) -> np.ndarray:
    q = np.asarray(q, dtype=float).copy()
    q[0] = _wrap(q[0])
    q[1:] = np.clip(q[1:], JOINT_LIMITS[1:, 0], JOINT_LIMITS[1:, 1])
    return q


def _solve(target: np.ndarray, seed: np.ndarray, iters: int, tol: float):
    """Single damped least-squares IK solve started from ``seed``."""
    q = _clamp_joints(seed)
    for _ in range(iters):
        err = target - forward_kinematics(q)
        norm = float(np.linalg.norm(err))
        if norm < tol:
            break
        jac = jacobian(q)
        # Adaptive damping: large when far away (stable), small when close
        # (accurate).  This keeps the solve well behaved near singularities.
        lam = 0.05 + 0.25 * (norm > 0.05)
        step = jac.T @ np.linalg.solve(jac @ jac.T + lam * lam * np.eye(3), err)
        max_step = float(np.max(np.abs(step)))
        if max_step > 0.4:
            step *= 0.4 / max_step
        q = _clamp_joints(q + step)
    final_err = float(np.linalg.norm(target - forward_kinematics(q)))
    return q, final_err


def inverse_kinematics(target, seed=None, iters: int = 300, tol: float = 1e-4):
    """Solve IK for a Cartesian ``target`` (x, y, z).

    Returns ``(q, error)`` where ``q`` is the best joint vector found and
    ``error`` is the remaining Euclidean tool-position error in metres.
    A warm ``seed`` (e.g. the current joint state) gives smooth tracking;
    if it fails a small set of fallback seeds is tried.
    """
    target = np.asarray(target, dtype=float)

    best_q = None
    best_err = math.inf
    if seed is not None:
        # Warm start: small teleop steps from the measured pose should keep the
        # current arm posture.  Accept a decent local solution immediately so
        # the solver never jumps to a far-away IK branch.
        q, err = _solve(target, np.asarray(seed, dtype=float), iters, tol)
        best_q, best_err = q, err
        if err < 1e-2:
            return q, err

    for s in (
        np.array([0.0, -1.0, 1.0]),
        np.array([0.0, -0.5, 0.5]),
        np.array([0.0, -1.8, 1.6]),
        np.array([PI, -1.0, 1.0]),
        np.array([0.0, 0.0, 0.0]),
    ):
        q, err = _solve(target, s, iters, tol)
        if err < best_err:
            best_q, best_err = q, err
        if best_err < tol:
            break
    return best_q, best_err


# ---------------------------------------------------------------------------
# Stateful helper used by the teleop node
# ---------------------------------------------------------------------------
class CuraArmKinematics:
    """Convenience wrapper adding workspace limits and warm-started IK."""

    def __init__(self, max_radius: float = 0.58, z_min: float = 0.18, z_max: float = 0.74):
        self.joint_names = list(JOINT_NAMES)
        self.joint_limits = JOINT_LIMITS.copy()
        self.max_radius = max_radius
        self.z_min = z_min
        self.z_max = z_max
        # A comfortable "ready" pose: arm reaching forward at mid height.
        self.ready_q = np.array([0.0, -1.4, 1.0])
        self.q = self.ready_q.copy()
        self.tool = forward_kinematics(self.q)

    # -- workspace ---------------------------------------------------------
    def clamp_workspace(self, target) -> np.ndarray:
        """Clamp a Cartesian target to the reachable workspace box/cylinder."""
        target = np.asarray(target, dtype=float).copy()
        radius = math.hypot(target[0], target[1])
        if radius > self.max_radius:
            scale = self.max_radius / radius
            target[0] *= scale
            target[1] *= scale
        target[2] = min(max(target[2], self.z_min), self.z_max)
        return target

    # -- kinematics --------------------------------------------------------
    def forward(self, q) -> np.ndarray:
        return forward_kinematics(q)

    def jacobian(self, q) -> np.ndarray:
        return jacobian(q)

    def solve(self, target, seed=None):
        """IK for a clamped target.  Returns ``(q, error, success)``."""
        target = self.clamp_workspace(target)
        q, err = inverse_kinematics(target, seed if seed is not None else self.q)
        return q, err, err < 1e-2

    def move(self, delta, seed=None):
        """Move the tool by ``delta`` (metres) from the current target.

        The achieved (best-effort) pose is kept so repeated nudges at the
        workspace boundary stay smooth instead of snapping back.
        """
        target = self.clamp_workspace(self.tool + np.asarray(delta, dtype=float))
        q, err, ok = self.solve(target, seed)
        if err < 2e-2:
            self.q = q
            self.tool = forward_kinematics(q)
        return q, err, ok

    def move_from(self, base_q, delta):
        """Move the TCP by ``delta`` (metres, base frame) from ``base_q``.

        ``base_q`` is the *measured* joint state (or the commanded one before
        feedback arrives).  Solving from the real pose means every nudge moves
        the actual TCP by ``delta`` in the base frame, with the shoulder/elbow
        joints articulating to achieve it.
        """
        base_q = np.asarray(base_q, dtype=float)
        current_tcp = forward_kinematics(base_q)
        target = self.clamp_workspace(current_tcp + np.asarray(delta, dtype=float))
        q, err = inverse_kinematics(target, seed=base_q)
        if err < 2e-2:
            self.q = q
            self.tool = forward_kinematics(q)
        return q, err, err < 1e-2

    def reset(self):
        self.q = self.ready_q.copy()
        self.tool = forward_kinematics(self.q)
        return self.q


# ---------------------------------------------------------------------------
# Standalone self-test / demo
# ---------------------------------------------------------------------------
def _self_test() -> None:
    rng = np.random.default_rng(0)
    print("Cura arm kinematics self-test")
    print("joint order:", ", ".join(JOINT_NAMES))
    print("tool offset (Forearm_1 frame):", TOOL_OFFSET, "m")
    print()

    fk = forward_kinematics([0.0, 0.0, 0.0])
    print(f"FK(0,0,0) tool position = {np.round(fk, 4)}  (arm pointing up)")
    print()

    # Round-trip test: random joint config -> FK -> IK -> FK.
    max_err = 0.0
    for _ in range(200):
        q = np.array(
            [
                rng.uniform(*JOINT_LIMITS[0]),
                rng.uniform(*JOINT_LIMITS[1]),
                rng.uniform(*JOINT_LIMITS[2]),
            ]
        )
        target = forward_kinematics(q)
        if np.linalg.norm(target) > 0.95:  # skip extreme folded poses
            continue
        q_sol, err = inverse_kinematics(target, seed=q)
        max_err = max(max_err, err)
    print(f"IK round-trip max error over random reachable poses: {max_err:.5f} m")
    print()

    kin = CuraArmKinematics()
    print("ready pose q =", np.round(kin.q, 3), "tool =", np.round(kin.tool, 3))
    for label, delta in (
        ("forward", (0.05, 0.0, 0.0)),
        ("left", (0.0, 0.05, 0.0)),
        ("up", (0.0, 0.0, 0.05)),
    ):
        q, err, ok = kin.move(delta)
        print(
            f"move {label:8s} -> q={np.round(q, 3)} tool={np.round(kin.tool, 3)} "
            f"err={err:.5f} ok={ok}"
        )


if __name__ == "__main__":
    _self_test()
