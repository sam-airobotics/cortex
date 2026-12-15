from launch import LaunchDescription
from launch.substitutions import Command, FindExecutable, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    share = FindPackageShare("cura_description")
    description_file = PathJoinSubstitution([share, "urdf", "cura.xacro"])
    rviz_file = PathJoinSubstitution([share, "rviz", "cura.rviz"])
    robot_description = ParameterValue(
        Command([FindExecutable(name="xacro"), " ", description_file]), value_type=str
    )
    rsp = Node(
        package="robot_state_publisher", executable="robot_state_publisher", output="screen",
        parameters=[{"robot_description": robot_description, "use_sim_time": False}],
    )
    jsp = Node(package="joint_state_publisher", executable="joint_state_publisher", output="screen")
    rviz = Node(package="rviz2", executable="rviz2", output="screen", arguments=["-d", rviz_file])
    return LaunchDescription([rsp, jsp, rviz])
