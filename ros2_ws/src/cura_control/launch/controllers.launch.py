"""Load the Cura chassis + arm controllers and start interactive teleop.

Usage
-----
Terminal 1::

    ros2 launch cura_description sim.launch.py

Terminal 2::

    ros2 launch cura_control controllers.launch.py

This single launch file spawns the ros2_control controllers for **both** the
differential-drive chassis and the manipulator, then drops you straight into
the keyboard teleop running in this terminal:

    Chassis :  W forward   S backward   A turn-left   D turn-right
    Arm     :  I forward   K backward   J left        L right   M up   N down
    Other   :  H ready pose   SPACE stop base   Q quit
"""

from launch import LaunchDescription
from launch.actions import TimerAction
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def _spawner(controller, controllers_yaml, extra_args=None):
    """Build a controller_manager spawner node for a single controller."""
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

    # State feedback for every joint (wheels + arm) is provided by the
    # joint_state_broadcaster; the Gazebo joint-state publisher was removed.
    spawn_jsb = _spawner("joint_state_broadcaster", controllers_yaml)

    # Chassis controller: differential drive. Remap its private topics onto the
    # conventional /cmd_vel and /odom so teleop and nav2 can find them.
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

    # Manipulator controller: joint group position.
    spawn_arm = _spawner("arm_position_controller", controllers_yaml)

    # Keyboard teleoperation node, attached to the controlling terminal so the
    # keys work even though `ros2 launch` does not give it a TTY on stdin.
    teleop = Node(
        package="cura_control",
        executable="teleop",
        name="cura_teleop",
        output="screen",
        emulate_tty=True,
        parameters=[{"use_sim_time": True}],
    )
    delayed_teleop = TimerAction(period=4.0, actions=[teleop])

    return LaunchDescription([spawn_jsb, spawn_diff_drive, spawn_arm, delayed_teleop])
