from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, TimerAction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    # Delegate controller spawning to cura_description to avoid duplicate spawner definitions.
    controllers = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("cura_description"), "launch", "controllers.launch.py"]
            )
        )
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
        controllers,
        delayed_teleop,
    ])
