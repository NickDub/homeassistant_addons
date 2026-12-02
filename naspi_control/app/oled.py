"""SSD1306 128x64 OLED over I2C (smbus2)"""

import logging

from PIL import Image
from smbus2 import i2c_msg

log = logging.getLogger("oled")

WIDTH = 128
HEIGHT = 64
PAGES = HEIGHT // 8
ADDRESSES = (0x3C, 0x3D)

CMD = 0x00
DATA = 0x40


class SSD1306:
    def __init__(self, bus, addr, flip=False, contrast=0x8F):
        self._bus = bus
        self._addr = addr
        self._last = None
        self.width = WIDTH
        self.height = HEIGHT
        self._init_display(flip, contrast)

    def _command(self, *commands):
        self._bus.i2c_rdwr(i2c_msg.write(self._addr, [CMD, *commands]))

    def _init_display(self, flip, contrast):
        self._command(0xAE)  # display off
        self._command(0xD5, 0x80)  # clock divide
        self._command(0xA8, HEIGHT - 1)  # multiplex ratio
        self._command(0xD3, 0x00)  # display offset
        self._command(0x40)  # start line
        self._command(0x8D, 0x14)  # internal charge pump
        self._command(0x20, 0x00)  # horizontal addressing
        self._command(0xA0 if flip else 0xA1)  # segment remap
        self._command(0xC0 if flip else 0xC8)  # COM scan direction
        self._command(0xDA, 0x12)  # COM pins
        self._command(0x81, contrast)
        self._command(0xD9, 0xF1)  # pre-charge
        self._command(0xDB, 0x40)  # VCOM detect
        self._command(0xA4)  # follow RAM
        self._command(0xA6)  # non-inverted
        self._command(0xAF)  # display on

    def show(self, image):
        """Send the frame, skipping the bus entirely when nothing changed"""
        data = pack_image(image)
        if data == self._last:
            return False
        self._command(0x21, 0, WIDTH - 1)
        self._command(0x22, 0, PAGES - 1)
        for page in range(PAGES):
            chunk = data[page * WIDTH:(page + 1) * WIDTH]
            self._bus.i2c_rdwr(i2c_msg.write(self._addr, [DATA, *chunk]))
        self._last = data
        return True

    def clear(self):
        self.show(Image.new("1", (WIDTH, HEIGHT)))

    def power(self, on):
        self._command(0xAF if on else 0xAE)


def pack_image(image):
    """Convert a 1-bit PIL image into SSD1306 page-ordered bytes"""
    width, height = image.size
    pixels = image.convert("L").tobytes()
    data = bytearray(width * height // 8)
    for page in range(height // 8):
        base = page * 8 * width
        for x in range(width):
            value = 0
            for bit in range(8):
                if pixels[base + bit * width + x]:
                    value |= 1 << bit
            data[page * width + x] = value
    return bytes(data)


def find_display_address(bus):
    """First address answering on the bus; the primary one if none does, since
    some panels do not acknowledge the probing read"""
    for addr in ADDRESSES:
        try:
            bus.read_byte(addr)
            return addr
        except OSError:
            continue
    return ADDRESSES[0]
