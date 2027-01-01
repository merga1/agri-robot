"""LoRa physical transport adapters (USB/UART Serial and Raspberry Pi SPI SX127x)."""

from __future__ import annotations

from typing import Optional


class LoRaTransport:
    def open(self) -> None:
        raise NotImplementedError

    def read_frame(self, timeout_seconds: float = 0.2) -> Optional[bytes]:
        raise NotImplementedError

    def send_frame(self, data: bytes) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


class SerialLoRaTransport(LoRaTransport):
    """Reads newline JSON or length/magic-prefixed LoRa packets from a USB/UART bridge."""

    def __init__(self, port: str, baudrate: int = 115200) -> None:
        self._port = port
        self._baudrate = baudrate
        self._ser = None

    def open(self) -> None:
        import serial  # type: ignore

        self._ser = serial.Serial(self._port, self._baudrate, timeout=0.2)

    def read_frame(self, timeout_seconds: float = 0.2) -> Optional[bytes]:
        if self._ser is None:
            return None
        line = self._ser.readline()
        if not line:
            return None
        return bytes(line).rstrip(b"\r\n")

    def send_frame(self, data: bytes) -> None:
        if self._ser is not None:
            self._ser.write(data)
            self._ser.flush()

    def close(self) -> None:
        if self._ser is not None:
            self._ser.close()
            self._ser = None


class SpiSx127xTransport(LoRaTransport):
    """Minimal SX1276/SX1278 SPI packet receiver/transmitter for Raspberry Pi GPIO/SPI."""

    _REG_FIFO = 0x00
    _REG_OP_MODE = 0x01
    _REG_FRF_MSB = 0x06
    _REG_FIFO_ADDR_PTR = 0x0D
    _REG_FIFO_TX_BASE = 0x0E
    _REG_FIFO_RX_BASE = 0x0F
    _REG_FIFO_RX_CURRENT = 0x10
    _REG_IRQ_FLAGS = 0x12
    _REG_RX_NB_BYTES = 0x13
    _REG_MODEM_CONFIG_1 = 0x1D
    _REG_MODEM_CONFIG_2 = 0x1E
    _REG_PAYLOAD_LENGTH = 0x22
    _REG_VERSION = 0x42

    _MODE_LONG_RANGE = 0x80
    _MODE_SLEEP = 0x00
    _MODE_STDBY = 0x01
    _MODE_TX = 0x03
    _MODE_RX_CONTINUOUS = 0x05

    def __init__(self, bus: int = 0, device: int = 0, freq_mhz: float = 433.0) -> None:
        self._bus = bus
        self._device = device
        self._freq_mhz = freq_mhz
        self._spi = None

    def _read_reg(self, addr: int) -> int:
        resp = self._spi.xfer2([addr & 0x7F, 0x00])
        return resp[1]

    def _write_reg(self, addr: int, val: int) -> None:
        self._spi.xfer2([addr | 0x80, val & 0xFF])

    def open(self) -> None:
        import spidev  # type: ignore

        self._spi = spidev.SpiDev()
        self._spi.open(self._bus, self._device)
        self._spi.max_speed_hz = 500_000

        version = self._read_reg(self._REG_VERSION)
        if version != 0x12:
            raise RuntimeError(f"Unexpected SX127x silicon version: 0x{version:02x}")

        self._write_reg(self._REG_OP_MODE, self._MODE_LONG_RANGE | self._MODE_SLEEP)
        frf = int((self._freq_mhz * 1_000_000.0) / 61.03515625)
        self._write_reg(self._REG_FRF_MSB, (frf >> 16) & 0xFF)
        self._write_reg(self._REG_FRF_MSB + 1, (frf >> 8) & 0xFF)
        self._write_reg(self._REG_FRF_MSB + 2, frf & 0xFF)
        self._write_reg(self._REG_FIFO_TX_BASE, 0x80)
        self._write_reg(self._REG_FIFO_RX_BASE, 0x00)
        # BW=125kHz, CR=4/5, Explicit header; SF7, CRC enabled
        self._write_reg(self._REG_MODEM_CONFIG_1, 0x72)
        self._write_reg(self._REG_MODEM_CONFIG_2, 0x74)
        self._write_reg(self._REG_OP_MODE, self._MODE_LONG_RANGE | self._MODE_RX_CONTINUOUS)

    def read_frame(self, timeout_seconds: float = 0.2) -> Optional[bytes]:
        if self._spi is None:
            return None
        irq = self._read_reg(self._REG_IRQ_FLAGS)
        if not (irq & 0x40):  # RxDone
            return None
        self._write_reg(self._REG_IRQ_FLAGS, 0xFF)
        if irq & 0x20:  # PayloadCrcError
            return None
        nb = self._read_reg(self._REG_RX_NB_BYTES)
        rx_addr = self._read_reg(self._REG_FIFO_RX_CURRENT)
        self._write_reg(self._REG_FIFO_ADDR_PTR, rx_addr)
        payload = bytes(self._read_reg(self._REG_FIFO) for _ in range(nb))
        return payload

    def send_frame(self, data: bytes) -> None:
        if self._spi is None:
            return
        self._write_reg(self._REG_OP_MODE, self._MODE_LONG_RANGE | self._MODE_STDBY)
        self._write_reg(self._REG_FIFO_ADDR_PTR, 0x80)
        for byte in data[:255]:
            self._write_reg(self._REG_FIFO, byte)
        self._write_reg(self._REG_PAYLOAD_LENGTH, min(255, len(data)))
        self._write_reg(self._REG_IRQ_FLAGS, 0xFF)
        self._write_reg(self._REG_OP_MODE, self._MODE_LONG_RANGE | self._MODE_TX)
        while not (self._read_reg(self._REG_IRQ_FLAGS) & 0x08):  # TxDone
            pass
        self._write_reg(self._REG_IRQ_FLAGS, 0xFF)
        self._write_reg(self._REG_OP_MODE, self._MODE_LONG_RANGE | self._MODE_RX_CONTINUOUS)

    def close(self) -> None:
        if self._spi is not None:
            self._spi.close()
            self._spi = None
