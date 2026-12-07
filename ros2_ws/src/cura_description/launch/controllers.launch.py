"""Spawn ros2_control controllers for cura."""

from launch import LaunchDescription
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
from launch.substitutions import PathJoinSubstitution


def generate_launch_description():
    config = PathJoinSubstitution([FindPackageShare("cura_description"), "config", "controllers.yaml"])
    joint_state = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["joint_state_broadcaster", "--param-file", config, "--controller-manager", "/controller_manager"],
        output="screen",
    )
    trajectory = Node(
        package="controller_manager",
        executable="spawner",
        arguments=["joint_trajectory_controller", "--param-file", config, "--controller-manager", "/controller_manager"],
        output="screen",
    )
    return LaunchDescription([joint_state, trajectory])
