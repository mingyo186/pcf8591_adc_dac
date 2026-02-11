# Copyright 2025 The pcf8591_adc_dac Authors
#
# Use of this source code is governed by an MIT-style
# license that can be found in the LICENSE file or at
# https://opensource.org/licenses/MIT.
"""Launch file for pcf8591_adc_dac package."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    """Generate launch description for PCF8591 node."""
    pkg_dir = get_package_share_directory('pcf8591_adc_dac')
    default_params = os.path.join(pkg_dir, 'config', 'pcf8591_params.yaml')

    return LaunchDescription([
        # ── Launch arguments (override on CLI) ────────
        DeclareLaunchArgument(
            'params_file',
            default_value=default_params,
            description='Full path to the parameter YAML file',
        ),

        # ── PCF8591 ADC/DAC Node ─────────────────────
        Node(
            package='pcf8591_adc_dac',
            executable='pcf8591_node.py',
            name='pcf8591_node',
            output='screen',
            parameters=[LaunchConfiguration('params_file')],
        ),
    ])
