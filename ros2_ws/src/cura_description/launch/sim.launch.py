import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    pkg_share = get_package_share_directory("cura_description")
    pkg_parent_share = os.path.dirname(pkg_share)
    existing_gz_path = os.environ.get("GZ_SIM_RESOURCE_PATH", "")
    rviz_file = PathJoinSubstitution([
        FindPackageShare("cura_description"),
        "rviz",
        "cura.rviz",
    ])
    
    gz_resource_path_value = (
        f"{pkg_parent_share}:{existing_gz_path}"
        if existing_gz_path
        else pkg_parent_share
    )

    set_gz_resource_path = SetEnvironmentVariable(
        name="GZ_SIM_RESOURCE_PATH",
        value=gz_resource_path_value,
    )

    gazebo_launch = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([
                FindPackageShare("cura_description"),
                "launch",
                "gazebo.launch.py",
            ])
        )
    )
    
    rviz = Node(package="rviz2", executable="rviz2", output="screen", arguments=["-d", rviz_file])

    return LaunchDescription([
        set_gz_resource_path,
        gazebo_launch,
        rviz,
    ])
