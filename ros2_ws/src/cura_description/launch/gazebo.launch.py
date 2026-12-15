import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import Command, FindExecutable, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare

pkg_share = get_package_share_directory("cura_description")

gz_resource_path = SetEnvironmentVariable(
    name="GZ_SIM_RESOURCE_PATH",
    value=":".join(
        filter(
            None,
            [
                os.path.dirname(pkg_share),
                os.path.join(pkg_share, "models"),
                os.environ.get("GZ_SIM_RESOURCE_PATH", ""),
            ],
        )
    ),
)


def generate_launch_description():
    share = FindPackageShare("cura_description")
    description_file = PathJoinSubstitution([share, "urdf", "cura.xacro"])
    world_file = PathJoinSubstitution([share, "worlds", "hospital.world"])

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            [get_package_share_directory("ros_gz_sim"), "/launch/gz_sim.launch.py"]
        ),
        launch_arguments={"gz_args": ["-r ", world_file]}.items(),
    )

    robot_description = ParameterValue(
        Command([FindExecutable(name="xacro"), " ", description_file]),
        value_type=str,
    )

    rsp = Node(
        package="robot_state_publisher",
        executable="robot_state_publisher",
        output="screen",
        parameters=[{"robot_description": robot_description, "use_sim_time": True}],
    )

    spawn = Node(
        package="ros_gz_sim",
        executable="create",
        arguments=[
            "-topic", "robot_description",
            "-name", "cura",
            "-allow_renaming", "true",
            "-x", "0.0",
            "-y", "+2.5",
            "-z", "0.1",
        ],
        output="screen",
    )

    bridge = Node(
        package="ros_gz_bridge",
        executable="parameter_bridge",
        arguments=[
            "--ros-args",
            "-p",
            f"config_file:={os.path.join(pkg_share, 'config', 'bridge_config.yaml')}",
        ],
        output="screen",
    )

    controllers = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([share, "launch", "controllers.launch.py"])
        )
    )

    return LaunchDescription([
        gz_resource_path,
        gazebo,
        rsp,
        spawn,
        bridge,
        controllers,
    ])
