from launch import LaunchDescription
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def _spawner(controller, config, extra_args=None):
    args = [
        controller,
        "--controller-manager",
        "/controller_manager",
        "--param-file",
        config,
        "--controller-manager-timeout",
        "60",
    ]
    if extra_args:
        args.extend(extra_args)
    return Node(package="controller_manager", executable="spawner", arguments=args, output="screen")


def generate_launch_description():
    config = PathJoinSubstitution([FindPackageShare("cura_description"), "config", "controllers.yaml"])

    joint_state = _spawner("joint_state_broadcaster", config)
    diff_drive = _spawner(
        "diff_drive_controller",
        config,
        extra_args=[
            "--controller-ros-args",
            "-r /diff_drive_controller/cmd_vel:=/cmd_vel",
            "--controller-ros-args",
            "-r /diff_drive_controller/odom:=/odom",
        ],
    )
    arm = _spawner("arm_position_controller", config)
    arm_trajectory = _spawner(
        "arm_trajectory_controller", config, extra_args=["--inactive"]
    )

    return LaunchDescription([joint_state, diff_drive, arm, arm_trajectory])
