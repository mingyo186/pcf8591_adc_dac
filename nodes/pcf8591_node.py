#!/usr/bin/env python3
# Copyright 2025 The pcf8591_adc_dac Authors
#
# Use of this source code is governed by an MIT-style
# license that can be found in the LICENSE file or at
# https://opensource.org/licenses/MIT.
"""ROS2 node for PCF8591 — publishes ADC channels, subscribes to DAC command."""

import time

from pcf8591_adc_dac.pcf8591_driver import FakePCF8591Driver
from pcf8591_adc_dac.pcf8591_driver import PCF8591Driver
from rcl_interfaces.msg import SetParametersResult
import rclpy
from rclpy.node import Node
from std_msgs.msg import Float32
from std_srvs.srv import Trigger


class PCF8591Node(Node):
    """ROS2 node for PCF8591 8-bit ADC/DAC."""

    def __init__(self):
        """Initialize PCF8591 node."""
        super().__init__('pcf8591_node')

        # ── Declare parameters ────────────────────────────────────
        self.declare_parameter('fake_mode', True)
        self.declare_parameter('i2c_bus', 1)
        self.declare_parameter('device_address', 0x48)
        self.declare_parameter('vref', 3.3)
        self.declare_parameter('publish_rate', 10.0)
        self.declare_parameter('active_channels', [0, 1, 2, 3])

        # ── Read parameters ───────────────────────────────────────
        self.fake_mode = self.get_parameter('fake_mode').value
        self.bus_num = self.get_parameter('i2c_bus').value
        self.address = self.get_parameter('device_address').value
        self.vref = self.get_parameter('vref').value
        rate = self.get_parameter('publish_rate').value
        self.channels = list(self.get_parameter('active_channels').value)

        # ── Voltage offset bias per channel (set by calibration) ──
        self.channel_bias = {ch: 0.0 for ch in range(4)}

        # ── Initialise driver ─────────────────────────────────────
        self._init_driver()

        # ── ADC publishers (one per active channel) ───────────────
        self.adc_pubs = {}
        for ch in self.channels:
            topic = f'adc/channel{ch}'
            self.adc_pubs[ch] = self.create_publisher(Float32, topic, 10)

        # ── DAC feedback publisher ────────────────────────────────
        self.dac_pub = self.create_publisher(Float32, 'dac/output', 10)

        # ── DAC command subscriber ────────────────────────────────
        self.create_subscription(Float32, 'dac/command', self._dac_cmd_cb, 10)

        self.timer = self.create_timer(1.0 / rate, self._timer_cb)
        ch_str = ', '.join(str(c) for c in self.channels)
        self.get_logger().info(
            f'ADC on adc/channel[{ch_str}], DAC on dac/output @ {rate} Hz')

        # ── Services ──────────────────────────────────────────────
        self.create_service(Trigger, 'pcf8591/calibrate', self._calibrate_cb)
        self.create_service(Trigger, 'pcf8591/reset', self._reset_cb)
        self.get_logger().info(
            'Services: "pcf8591/calibrate", "pcf8591/reset"')

        # ── Parameter change callback ─────────────────────────────
        self.add_on_set_parameters_callback(self._on_param_change)

    # ── Driver init helper ───────────────────────────────────────
    def _init_driver(self):
        """Initialize the PCF8591 driver based on fake_mode setting."""
        if self.fake_mode:
            self.driver = FakePCF8591Driver(vref=self.vref)
            self.get_logger().info(
                'FAKE MODE enabled — simulating ADC/DAC data')
        else:
            try:
                self.driver = PCF8591Driver(
                    bus=self.bus_num, address=self.address,
                    vref=self.vref)
                self.get_logger().info(
                    f'PCF8591 initialised  bus={self.bus_num}  '
                    f'addr=0x{self.address:02X}  Vref={self.vref}V')
            except Exception as e:
                self.get_logger().fatal(f'Failed to open PCF8591: {e}')
                raise

    # ── Timer callback ───────────────────────────────────────────
    def _timer_cb(self):
        """Read ADC channels and publish, also publish DAC feedback."""
        # Publish ADC channels
        for ch in self.channels:
            try:
                voltage = self.driver.read_channel(ch)
            except Exception as e:
                self.get_logger().warn(
                    f'I2C read error (ch{ch}): {e}',
                    throttle_duration_sec=2.0)
                continue

            voltage -= self.channel_bias.get(ch, 0.0)
            msg = Float32()
            msg.data = voltage
            self.adc_pubs[ch].publish(msg)

        # Publish DAC feedback
        try:
            dac_v = self.driver.read_dac_voltage()
            dac_msg = Float32()
            dac_msg.data = dac_v
            self.dac_pub.publish(dac_msg)
        except Exception:
            pass

    # ── DAC command callback ─────────────────────────────────────
    def _dac_cmd_cb(self, msg):
        """Set DAC output voltage from command topic."""
        try:
            self.driver.set_dac_voltage(msg.data)
        except Exception as e:
            self.get_logger().warn(
                f'I2C write error: {e}', throttle_duration_sec=2.0)

    # ── Service: /pcf8591/calibrate ──────────────────────────────
    def _calibrate_cb(self, request, response):
        """Handle calibrate service request."""
        if self.fake_mode:
            response.success = True
            response.message = 'Calibration complete (fake)'
            self.get_logger().info('Calibration requested in fake mode — skipped')
            return response

        self.get_logger().info(
            'Calibrating ADC — collecting data for 2 seconds...')
        samples = {ch: [] for ch in self.channels}
        end_time = time.monotonic() + 2.0
        while time.monotonic() < end_time:
            for ch in self.channels:
                try:
                    v = self.driver.read_channel(ch)
                    samples[ch].append(v)
                except Exception:
                    pass
            time.sleep(0.05)

        total = 0
        for ch in self.channels:
            if samples[ch]:
                self.channel_bias[ch] = sum(samples[ch]) / len(samples[ch])
                total += len(samples[ch])

        response.success = True
        bias_str = ', '.join(
            f'ch{ch}={self.channel_bias[ch]:.4f}V' for ch in self.channels)
        response.message = (
            f'Calibration complete — {total} samples, bias=[{bias_str}]')
        self.get_logger().info(response.message)
        return response

    # ── Service: /pcf8591/reset ──────────────────────────────────
    def _reset_cb(self, request, response):
        """Handle reset service request."""
        self.channel_bias = {ch: 0.0 for ch in range(4)}
        self.driver.close()
        self._init_driver()

        response.success = True
        response.message = 'Sensor reset complete'
        self.get_logger().info(response.message)
        return response

    # ── Runtime parameter change ─────────────────────────────────
    def _on_param_change(self, params):
        """Handle runtime parameter changes for publish_rate."""
        for param in params:
            if param.name == 'publish_rate':
                new_rate = param.value
                if new_rate <= 0.0:
                    return SetParametersResult(
                        successful=False,
                        reason='publish_rate must be > 0')
                self.timer.cancel()
                self.timer = self.create_timer(1.0 / new_rate, self._timer_cb)
                self.get_logger().info(f'publish_rate changed to {new_rate} Hz')
        return SetParametersResult(successful=True)


def main(args=None):
    """Entry point for the PCF8591 node."""
    rclpy.init(args=args)
    node = PCF8591Node()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.driver.close()
        node.destroy_node()
        try:
            rclpy.shutdown()
        except Exception:
            pass


if __name__ == '__main__':
    main()
