from launch import LaunchDescription
from launch.actions import RegisterEventHandler
from launch.event_handlers import OnProcessExit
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
        "--switch-timeout",
        "20",
    ]
    if extra_args:
        args.extend(extra_args)
    return Node(
        package="controller_manager",
        executable="spawner",
        arguments=args,
        output="screen",
        parameters=[{"use_sim_time": True}],
    )


def generate_launch_description():
    config = PathJoinSubstitution(
        [FindPackageShare("cura_description"), "config", "controllers.yaml"]
    )

    joint_state_broadcaster = _spawner("joint_state_broadcaster", config)
    diff_drive_controller = _spawner(
        "diff_drive_controller",
        config,
        extra_args=[
            "--controller-ros-args",
            "--ros-args -r /diff_drive_controller/cmd_vel:=/cmd_vel -r /diff_drive_controller/odom:=/odom",
        ],
    )
    arm_position_controller = _spawner("arm_position_controller", config)
    arm_trajectory_controller = _spawner(
        "arm_trajectory_controller", config, extra_args=["--inactive"]
    )

    return LaunchDescription([
        joint_state_broadcaster,
        RegisterEventHandler(OnProcessExit(target_action=joint_state_broadcaster, on_exit=[diff_drive_controller])),
        RegisterEventHandler(OnProcessExit(target_action=diff_drive_controller, on_exit=[arm_position_controller])),
        RegisterEventHandler(OnProcessExit(target_action=arm_position_controller, on_exit=[arm_trajectory_controller])),
    ])
