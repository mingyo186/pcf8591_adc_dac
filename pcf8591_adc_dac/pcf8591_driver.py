# Copyright 2025 The pcf8591_adc_dac Authors
#
# Use of this source code is governed by an MIT-style
# license that can be found in the LICENSE file or at
# https://opensource.org/licenses/MIT.
"""PCF8591 I2C Driver - 8-bit 4-channel ADC + 1-channel DAC (NXP)."""

import random


class FakePCF8591Driver:
    """Fake driver that simulates ADC/DAC without I2C hardware."""

    def __init__(self, **kwargs):
        """Initialize fake driver."""
        self._vref = kwargs.get('vref', 3.3)
        self._dac_raw = 0

    def read_channel(self, channel: int) -> float:
        """Return simulated ADC voltage for the given channel."""
        base = {0: 1.65, 1: 2.50, 2: 0.80, 3: 3.10}
        return base.get(channel, 1.0) + random.gauss(0.0, 0.02)

    def set_dac_voltage(self, voltage: float):
        """Set the DAC output voltage (fake)."""
        raw = int(voltage / self._vref * 255.0)
        self._dac_raw = max(0, min(255, raw))

    def read_dac_voltage(self) -> float:
        """Return the current DAC output voltage."""
        return self._dac_raw * self._vref / 255.0

    def close(self):
        """Close fake driver (no-op)."""


class PCF8591Driver:
    """Low-level I2C driver for NXP PCF8591 8-bit ADC/DAC."""

    def __init__(self, bus: int = 1, address: int = 0x48,
                 vref: float = 3.3):
        """Initialize PCF8591 driver over I2C."""
        from smbus2 import SMBus

        self.address = address
        self.bus = SMBus(bus)
        self._vref = vref
        self._dac_raw = 0

    def read_channel(self, channel: int) -> float:
        """Read single-ended ADC channel (0-3) and return voltage."""
        if channel < 0 or channel > 3:
            raise ValueError(f'Channel must be 0-3, got {channel}')

        # Control byte: DAC enable (bit 6) + channel select (bits 1:0)
        # Keep DAC enabled so analog output stays active
        control = 0x40 | (channel & 0x03)

        # Write control byte + current DAC value
        self.bus.write_i2c_block_data(
            self.address, control, [self._dac_raw])

        # First read after channel change is stale — discard it
        self.bus.read_byte(self.address)
        # Second read is the valid conversion
        raw = self.bus.read_byte(self.address)

        return raw * self._vref / 255.0

    def set_dac_voltage(self, voltage: float):
        """Set the DAC output voltage (0 to Vref)."""
        clamped = max(0.0, min(self._vref, voltage))
        raw = int(clamped / self._vref * 255.0)
        self._dac_raw = max(0, min(255, raw))

        # Control byte: DAC enable (bit 6), channel 0 (don't care)
        control = 0x40
        self.bus.write_i2c_block_data(
            self.address, control, [self._dac_raw])

    def read_dac_voltage(self) -> float:
        """Return the current DAC output voltage."""
        return self._dac_raw * self._vref / 255.0

    def close(self):
        """Disable DAC output and close the I2C bus."""
        try:
            # Control byte without DAC enable, output 0
            self.bus.write_i2c_block_data(self.address, 0x00, [0x00])
        except Exception:
            pass
        self.bus.close()
