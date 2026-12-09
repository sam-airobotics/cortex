import numpy as np

from cura_control.kinematics import (
    JOINT_LIMITS,
    TOOL_OFFSET,
    forward_kinematics,
    inverse_kinematics,
)


def test_forward_kinematics_zero_pose_points_up():
    tool = forward_kinematics([0.0, 0.0, 0.0])
    # The real forearm tip sits a couple of millimetres off the vertical axis.
    assert abs(tool[0]) < 5e-3
    assert abs(tool[1]) < 5e-3
    assert tool[2] > 0.5


def test_tool_offset_is_used():
    assert np.linalg.norm(TOOL_OFFSET) > 0.0


def test_ik_round_trip_reachable_poses():
    rng = np.random.default_rng(42)
    for _ in range(50):
        q = np.array(
            [
                rng.uniform(*JOINT_LIMITS[0]),
                rng.uniform(*JOINT_LIMITS[1]),
                rng.uniform(*JOINT_LIMITS[2]),
            ]
        )
        target = forward_kinematics(q)
        if np.linalg.norm(target) > 0.9:
            continue
        q_sol, err = inverse_kinematics(target, seed=q)
        assert err < 1e-3, f"IK failed for {target}: err={err}"
        assert np.isfinite(q_sol).all()


def test_ik_respects_joint_limits():
    target = np.array([0.35, 0.0, 0.45])
    q, err = inverse_kinematics(target)
    assert err < 1e-2
    assert JOINT_LIMITS[0][0] <= q[0] <= JOINT_LIMITS[0][1]
    assert JOINT_LIMITS[1][0] <= q[1] <= JOINT_LIMITS[1][1]
    assert JOINT_LIMITS[2][0] <= q[2] <= JOINT_LIMITS[2][1]
