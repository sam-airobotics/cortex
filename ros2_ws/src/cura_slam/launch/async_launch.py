import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import LifecycleNode, Node


def generate_launch_description():
    pkg_share = get_package_share_directory('cura_slam')
    slam_params_file = LaunchConfiguration('slam_params_file')
    ekf_params_file = LaunchConfiguration('ekf_params_file')
    use_sim_time = LaunchConfiguration('use_sim_time')
    use_ekf = LaunchConfiguration('use_ekf')

    declare_slam_params = DeclareLaunchArgument(
        'slam_params_file',
        default_value=os.path.join(pkg_share, 'config', 'mapper_params_online_async.yaml'),
        description='Path to slam_toolbox parameters file.')
    declare_ekf_params = DeclareLaunchArgument(
        'ekf_params_file',
        default_value=os.path.join(pkg_share, 'config', 'ekf.yaml'),
        description='Path to EKF parameters file.')
    declare_use_sim_time = DeclareLaunchArgument(
        'use_sim_time',
        default_value='true',
        description='Use simulation clock if true.')
    declare_use_ekf = DeclareLaunchArgument(
        'use_ekf',
        default_value='true',
        description='Launch robot_localization EKF for odom->base_footprint TF.')

    ekf_node = Node(
        package='robot_localization',
        executable='ekf_node',
        name='ekf_filter_node',
        output='screen',
        parameters=[ekf_params_file, {'use_sim_time': use_sim_time}],
        condition=IfCondition(use_ekf),
    )

    slam_node = LifecycleNode(
        package='slam_toolbox',
        executable='async_slam_toolbox_node',
        name='slam_toolbox',
        namespace='',
        output='screen',
        parameters=[slam_params_file, {'use_sim_time': use_sim_time}],
        autostart=True,
    )

    return LaunchDescription([
        declare_slam_params,
        declare_ekf_params,
        declare_use_sim_time,
        declare_use_ekf,
        ekf_node,
        slam_node,
    ])
