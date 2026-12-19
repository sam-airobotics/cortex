"""Keyboard teleoperation for Cura: mobile base + 3-DOF arm.

Controls
--------
Mobile base (``geometry_msgs/TwistStamped`` on ``/cmd_vel`` for
``diff_drive_controller``)::

    w  forward          s  backward
    a  turn left        d  turn right

Manipulator (moves the TCP at the end of the forearm in Cartesian space; the
shoulder and forearm follow via inverse kinematics).  Commands are published
to both ``/arm_position_controller/commands`` (active position controller) and
``/arm_trajectory_controller/joint_trajectory`` (loaded, inactive joint
trajectory controller that can be activated with ``ros2 control
switch_controllers``)::

    i  forward (+X)     k  backward (-X)
    j  left    (+Y)     l  right    (-Y)
    m  up      (+Z)     n  down     (-Z)

    h  go to ready pose
    (space) stop the base
    q  or Ctrl-C quit

Hold a key (terminal auto-repeat) to move continuously.  Base velocity is
zeroed automatically a short moment after the last base keystroke so a
forgotten key cannot drive the robot forever.
"""

from __future__ import annotations

import os
import select
import signal
import sys
import termios
import time
import tty

import numpy as np
import rclpy
from geometry_msgs.msg import TwistStamped
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64MultiArray
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

from .kinematics import CuraArmKinematics

BASE_KEYMAP = {
    "w": 1.0,
    "s": -1.0,
}

TURN_KEYMAP = {
    "a": 1.0,
    "d": -1.0,
}

ARM_KEYMAP = {
    "i": (1.0, 0.0, 0.0),   # forward  (+X)
    "k": (-1.0, 0.0, 0.0),  # backward (-X)
    "j": (0.0, 1.0, 0.0),   # left     (+Y)
    "l": (0.0, -1.0, 0.0),  # right    (-Y)
    "m": (0.0, 0.0, 1.0),   # up       (+Z)
    "n": (0.0, 0.0, -1.0),  # down     (-Z)
}


class CuraTeleop(Node):
    """Combined base + arm keyboard teleoperation node."""

    def __init__(self):
        super().__init__("cura_teleop")

        self.declare_parameter("base_speed", 0.30)
        self.declare_parameter("turn_speed", 1.00)
        self.declare_parameter("arm_step", 0.02)
        self.declare_parameter("publish_rate", 50.0)
        self.declare_parameter("cmd_vel_timeout", 0.30)
        self.declare_parameter("cmd_vel_topic", "/cmd_vel")
        self.declare_parameter(
            "arm_command_topic", "/arm_position_controller/commands"
        )
        self.declare_parameter(
            "arm_trajectory_topic", "/arm_trajectory_controller/joint_trajectory"
        )
        self.declare_parameter("arm_trajectory_duration", 0.05)
        self.declare_parameter("joint_states_topic", "/joint_states")

        self.base_speed = self.get_parameter("base_speed").value
        self.turn_speed = self.get_parameter("turn_speed").value
        self.arm_step = self.get_parameter("arm_step").value
        self.rate_hz = self.get_parameter("publish_rate").value
        self.cmd_timeout = self.get_parameter("cmd_vel_timeout").value

        self.cmd_vel_pub = self.create_publisher(
            TwistStamped, self.get_parameter("cmd_vel_topic").value, 10
        )
        self.arm_pub = self.create_publisher(
            Float64MultiArray, self.get_parameter("arm_command_topic").value, 10
        )
        self.arm_traj_pub = self.create_publisher(
            JointTrajectory,
            self.get_parameter("arm_trajectory_topic").value,
            10,
        )
        self.trajectory_duration = Duration(
            seconds=float(self.get_parameter("arm_trajectory_duration").value)
        )
        self.create_subscription(
            JointState,
            self.get_parameter("joint_states_topic").value,
            self._joint_state_cb,
            10,
        )

        self.kin = CuraArmKinematics()
        self.joint_names = self.kin.joint_names
        self.q_cmd = self.kin.q.copy()
        self.measured = None

        self.linear = 0.0
        self.angular = 0.0
        self._last_base_key = 0.0

        self._fd = None
        self._termios = None
        self._opened_tty = False

    # -- ROS callbacks -----------------------------------------------------
    def _joint_state_cb(self, msg: JointState) -> None:
        positions = {}
        for name, pos in zip(msg.name, msg.position):
            positions[name] = pos
        if all(name in positions for name in self.joint_names):
            self.measured = np.array([positions[n] for n in self.joint_names])

    # -- keyboard ----------------------------------------------------------
    def _enable_keyboard(self) -> bool:
        # Prefer the controlling terminal (/dev/tty) so keyboard input also
        # works when the node is started by `ros2 launch`, where stdin is
        # frequently not a TTY but a controlling terminal is still available.
        self._opened_tty = False
        try:
            self._fd = os.open("/dev/tty", os.O_RDONLY | os.O_NONBLOCK)
            self._opened_tty = True
        except OSError:
            if sys.stdin.isatty():
                self._fd = sys.stdin.fileno()
            else:
                self.get_logger().warn(
                    "No controlling terminal available; keyboard input "
                    "disabled. Run this from an interactive terminal."
                )
                return False
        self._termios = termios.tcgetattr(self._fd)
        tty.setcbreak(self._fd)  # keep ISIG so Ctrl-C still works
        return True

    def _restore_keyboard(self) -> None:
        if self._termios is not None and self._fd is not None:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._termios)
            self._termios = None
        if getattr(self, "_opened_tty", False) and self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
            self._opened_tty = False

    def _print_banner(self) -> None:
        self.get_logger().info(
            "\n"
            "  Cura teleop ready\n"
            "  ----------------------------\n"
            "  Chassis :  W fwd  S back  A left  D right\n"
            "  Arm     :  I fwd  K back  J left  L right  M up  N down\n"
            "  Other   :  H ready pose   SPACE stop base   Q quit\n"
        )

    def _process_key(self, key: str) -> bool:
        """Handle one keypress.  Returns False to request shutdown."""
        if key in BASE_KEYMAP:
            self.linear = BASE_KEYMAP[key] * self.base_speed
            self.angular = 0.0
            self._last_base_key = time.monotonic()
        elif key in TURN_KEYMAP:
            self.linear = 0.0
            self.angular = TURN_KEYMAP[key] * self.turn_speed
            self._last_base_key = time.monotonic()
        elif key in ARM_KEYMAP:
            delta = np.array(ARM_KEYMAP[key], dtype=float) * self.arm_step
            base_q = self.measured if self.measured is not None else self.q_cmd
            q, err, ok = self.kin.move_from(base_q, delta)
            self.q_cmd = q
            if not ok:
                self.get_logger().debug(
                    f"IK best-effort error {err:.4f} m at TCP {self.kin.tool}"
                )
        elif key == "h":
            self.q_cmd = self.kin.reset()
            self.get_logger().info("Arm moved to ready pose")
        elif key == " ":
            self.linear = 0.0
            self.angular = 0.0
        elif key in ("q", "\x03"):
            return False
        return True

    # -- main loop ---------------------------------------------------------
    def spin(self) -> None:
        period = 1.0 / self.rate_hz
        has_kb = self._enable_keyboard()
        if has_kb:
            self._print_banner()
        try:
            while rclpy.ok():
                if has_kb:
                    ready, _, _ = select.select([self._fd], [], [], period)
                    if ready:
                        data = os.read(self._fd, 16)
                        for byte in data:
                            try:
                                key = byte.to_bytes(1, "little").decode()
                            except UnicodeDecodeError:
                                continue
                            if not self._process_key(key):
                                return
                else:
                    time.sleep(period)

                try:
                    rclpy.spin_once(self, timeout_sec=0.0)
                except (KeyboardInterrupt, ExternalShutdownException):
                    break
                except Exception:  # noqa: BLE001 - context shut down mid-wait
                    if not rclpy.ok():
                        break
                    raise

                # Auto-stop the base a moment after the last base keystroke.
                if (self.linear or self.angular) and (
                    time.monotonic() - self._last_base_key > self.cmd_timeout
                ):
                    self.linear = 0.0
                    self.angular = 0.0

                self._publish()
        finally:
            self._restore_keyboard()
            self._stop_base()

    def _publish(self) -> None:
        twist = TwistStamped()
        twist.header.stamp = self.get_clock().now().to_msg()
        twist.twist.linear.x = self.linear
        twist.twist.angular.z = self.angular
        self.cmd_vel_pub.publish(twist)

        positions = [float(v) for v in self.q_cmd]
        arm_msg = Float64MultiArray()
        arm_msg.data = positions
        self.arm_pub.publish(arm_msg)

        traj = JointTrajectory()
        traj.header.stamp = self.get_clock().now().to_msg()
        traj.joint_names = self.joint_names
        point = JointTrajectoryPoint()
        point.positions = positions
        point.time_from_start = self.trajectory_duration.to_msg()
        traj.points = [point]
        self.arm_traj_pub.publish(traj)

    def _stop_base(self) -> None:
        try:
            twist = TwistStamped()
            twist.header.stamp = self.get_clock().now().to_msg()
            self.cmd_vel_pub.publish(twist)
        except Exception:  # noqa: BLE001 - best effort on shutdown
            pass


def main(args=None) -> None:
    rclpy.init(args=args)
    node = CuraTeleop()
    signal.signal(signal.SIGTERM, lambda *_: rclpy.try_shutdown())
    try:
        node.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
