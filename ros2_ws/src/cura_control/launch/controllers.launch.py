from launch import LaunchDescription
from launch.actions import TimerAction
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def _spawner(controller, controllers_yaml, extra_args=None):
    arguments = [
        controller,
        "--controller-manager",
        "/controller_manager",
        "--param-file",
        controllers_yaml,
        "--controller-manager-timeout",
        "60",
        "--switch-timeout",
        "20",
    ]
    if extra_args:
        arguments.extend(extra_args)
    return Node(
        package="controller_manager",
        executable="spawner",
        arguments=arguments,
        output="screen",
    )


def generate_launch_description():
    controllers_yaml = PathJoinSubstitution(
        [FindPackageShare("cura_control"), "config", "controllers.yaml"]
    )

    spawn_jsb = _spawner("joint_state_broadcaster", controllers_yaml)
    spawn_diff_drive = _spawner(
        "diff_drive_controller",
        controllers_yaml,
        extra_args=[
            "--controller-ros-args",
            "-r /diff_drive_controller/cmd_vel:=/cmd_vel",
            "--controller-ros-args",
            "-r /diff_drive_controller/odom:=/odom",
        ],
    )
    spawn_arm = _spawner("arm_position_controller", controllers_yaml)
    spawn_arm_trajectory = _spawner(
        "arm_trajectory_controller", controllers_yaml, extra_args=["--inactive"]
    )

    teleop = Node(
        package="cura_control",
        executable="teleop",
        name="cura_teleop",
        output="screen",
        emulate_tty=True,
        parameters=[{"use_sim_time": True}],
    )
    delayed_teleop = TimerAction(period=4.0, actions=[teleop])

    return LaunchDescription([
        spawn_jsb,
        spawn_diff_drive,
        spawn_arm,
        spawn_arm_trajectory,
        delayed_teleop,
    ])
