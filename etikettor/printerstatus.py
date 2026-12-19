# SPDX-License-Identifier: GPL-3.0-or-later
"""Read the loaded tape from a Brother P-touch printer (PT-P700 class, USB printer class device), no Qt.

Implemented from the status layout Brother publishes in the "Raster Command Reference" for P-touch printers
(e.g. the PT-P700/P750W reference). No Brother code is used.

Query sequence (sent to the USB printer device, e.g. ``/dev/usb/lp0``):

    invalidate        100 × 0x00
    initialize        ESC @           1B 40
    status request    ESC i S         1B 69 53

The printer answers with a 32-byte status block, parsed by :func:`parse_status` (byte offsets there).
Nothing is ever printed: the sequence contains no raster data and no print command.

Safety: before the device is opened, CUPS is asked for jobs on the queue (``lpstat -o <queue>``); while a job is
waiting or printing the query is refused (:class:`PrinterBusy`), so it never interferes with a print.

Device discovery: ``ETIKETTOR_PRINTER_DEV`` or an explicit path wins; otherwise every
``/sys/class/usbmisc/lp*`` whose IEEE-1284 device ID (sysfs attribute ``device/ieee1284_id``, fallback: ioctl
``LPIOC_GET_DEVICE_ID`` on the device) names a Brother ``PT-`` model is used as ``/dev/usb/lp*``.

Command line (prints the parsed status, sends only the status request)::

    python3 -m etikettor.printerstatus [--dev /dev/usb/lp0] [--queue PT-P700] [--timeout 3]
"""
from __future__ import annotations

import argparse
import errno
import fcntl
import os
import select
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .i18n import N_, _

STATUS_SIZE = 32
INVALIDATE = b"\x00" * 100
INITIALIZE = b"\x1b@"
STATUS_REQUEST = b"\x1biS"
QUERY = INVALIDATE + INITIALIZE + STATUS_REQUEST
DEFAULT_TIMEOUT = 3.0
ENV_DEVICE = "ETIKETTOR_PRINTER_DEV"
SYSFS_USBMISC = "/sys/class/usbmisc"
DEV_USB = "/dev/usb"

# Byte 4: model code (only models from the public references; others are shown as hex)
MODELS = {0x64: "PT-H500", 0x65: "PT-E500", 0x67: "PT-P700", 0x68: "PT-P750W",
          0x69: "PT-P900W", 0x70: "PT-P950NW"}

# Byte 8: error information 1, byte 9: error information 2 (bit -> key, English text)
ERROR1_BITS = {0x01: ("no_media", N_("no tape")),
               0x02: ("end_of_media", N_("end of tape")),
               0x04: ("cutter_jam", N_("cutter jam")),
               0x08: ("weak_batteries", N_("weak batteries")),
               0x10: ("printer_in_use", N_("printer in use")),
               0x20: ("turned_off", N_("printer turned off")),
               0x40: ("high_voltage_adapter", N_("high-voltage adapter")),
               0x80: ("fan_error", N_("fan motor error"))}
ERROR2_BITS = {0x01: ("wrong_media", N_("wrong tape (replace media)")),
               0x02: ("expansion_buffer_full", N_("expansion buffer full")),
               0x04: ("communication_error", N_("communication error")),
               0x08: ("communication_buffer_full", N_("communication buffer full")),
               0x10: ("cover_open", N_("cover open")),
               0x20: ("overheating", N_("overheating")),
               0x40: ("black_mark_missing", N_("black marking not detected")),
               0x80: ("system_error", N_("system error"))}

# Byte 11: media type
MEDIA_TYPES = {0x00: "none", 0x01: "laminated", 0x03: "non_laminated", 0x11: "heat_shrink",
               0x17: "heat_shrink_3_1", 0xFF: "incompatible"}
MEDIA_TYPE_NAMES = {"none": N_("no tape"), "laminated": N_("laminated tape"),
                    "non_laminated": N_("non-laminated tape"), "heat_shrink": N_("heat-shrink tube"),
                    "heat_shrink_3_1": N_("heat-shrink tube 3:1"), "incompatible": N_("incompatible tape"),
                    "unknown": N_("unknown tape type")}

# Byte 18: status type, byte 19: phase type
STATUS_TYPES = {0x00: "reply", 0x01: "printing_completed", 0x02: "error", 0x04: "turned_off",
                0x05: "notification", 0x06: "phase_change"}
PHASES = {0x00: "editing", 0x01: "printing"}
# Byte 22: notification number
NOTIFICATIONS = {0x00: None, 0x01: "cover_open", 0x02: "cover_closed"}

# Byte 24: tape colour, byte 25: text colour (subset; unknown codes are kept as numbers)
TAPE_COLOURS = {0x01: "white", 0x02: "other", 0x03: "clear", 0x04: "red", 0x05: "blue", 0x06: "yellow",
                0x07: "green", 0x08: "black", 0x09: "clear (white text)", 0x20: "matte white",
                0x21: "matte clear", 0x22: "matte silver", 0x23: "satin gold", 0x24: "satin silver",
                0x40: "fluorescent orange", 0x41: "fluorescent yellow", 0x70: "white (heat-shrink tube)",
                0xF0: "cleaning", 0xF1: "stencil", 0xFF: "incompatible"}
TEXT_COLOURS = {0x01: "white", 0x02: "other", 0x04: "red", 0x05: "blue", 0x08: "black", 0x0A: "gold",
                0xF0: "cleaning", 0xF1: "stencil", 0xFF: "incompatible"}


# ---------------------------------------------------------------------------------------------- errors

class PrinterStatusError(Exception):
    """Base class; str(e) is a translated, user-readable message."""


class DeviceNotFound(PrinterStatusError):
    pass


class PermissionDenied(PrinterStatusError):
    """The device exists but may not be opened (user not in group ``lp``)."""

    hint = N_("To let Etikettor ask the printer, add your user to the group \"lp\" "
              "(sudo usermod -aG lp $USER) and log out and in again.")


class PrinterBusy(PrinterStatusError):
    """A CUPS job is active on the queue, or the device is opened by another program."""


class StatusTimeout(PrinterStatusError):
    pass


class BadStatus(PrinterStatusError, ValueError):
    """The reply is not a valid 32-byte P-touch status block."""


# ---------------------------------------------------------------------------------------------- parser

@dataclass
class PrinterStatus:
    model_code: int
    error1: int
    error2: int
    media_width_mm: int
    media_type_code: int
    mode: int
    status_type_code: int
    phase_type_code: int
    phase_number: int
    notification_code: int
    tape_colour_code: int
    text_colour_code: int
    raw: bytes = field(repr=False, default=b"")
    device: Optional[str] = None

    @property
    def model(self) -> str:
        return MODELS.get(self.model_code, f"P-touch 0x{self.model_code:02X}")

    @property
    def errors(self) -> list[str]:
        """Keys of all set error bits, e.g. ["no_media", "cover_open"]."""
        out = [key for bit, (key, _t) in ERROR1_BITS.items() if self.error1 & bit]
        out += [key for bit, (key, _t) in ERROR2_BITS.items() if self.error2 & bit]
        return out

    @property
    def error_texts(self) -> list[str]:
        out = [_(t) for bit, (_k, t) in ERROR1_BITS.items() if self.error1 & bit]
        out += [_(t) for bit, (_k, t) in ERROR2_BITS.items() if self.error2 & bit]
        return out

    @property
    def media_type(self) -> str:
        return MEDIA_TYPES.get(self.media_type_code, "unknown")

    @property
    def status_type(self) -> str:
        return STATUS_TYPES.get(self.status_type_code, f"0x{self.status_type_code:02X}")

    @property
    def phase(self) -> str:
        return PHASES.get(self.phase_type_code, f"0x{self.phase_type_code:02X}")

    @property
    def notification(self) -> Optional[str]:
        return NOTIFICATIONS.get(self.notification_code, f"0x{self.notification_code:02X}")

    @property
    def tape_colour(self) -> Optional[str]:
        if not self.tape_colour_code:
            return None
        return TAPE_COLOURS.get(self.tape_colour_code, f"0x{self.tape_colour_code:02X}")

    @property
    def text_colour(self) -> Optional[str]:
        if not self.text_colour_code:
            return None
        return TEXT_COLOURS.get(self.text_colour_code, f"0x{self.text_colour_code:02X}")

    @property
    def has_media(self) -> bool:
        return (self.media_width_mm > 0 and self.media_type not in ("none", "incompatible")
                and not self.error1 & 0x01)

    @property
    def ok(self) -> bool:
        """No error bit set and a usable tape loaded."""
        return not self.error1 and not self.error2 and self.has_media

    @property
    def tape_mm(self) -> Optional[int]:
        """Loaded tape width in mm, or None if no usable tape is reported."""
        return self.media_width_mm if self.has_media else None

    def summary(self) -> str:
        """One translated line for the status bar, e.g. "PT-P700: 12 mm tape loaded"."""
        if self.has_media:
            text = _("{model}: {mm} mm tape loaded").format(model=self.model, mm=self.media_width_mm)
            if self.media_type not in ("laminated", "non_laminated"):
                text += " ({})".format(_(MEDIA_TYPE_NAMES[self.media_type]))
        else:
            text = _("{model}: no tape loaded").format(model=self.model)
        errs = [t for k, t in zip(self.errors, self.error_texts) if k != "no_media" or self.has_media]
        if errs:
            text += " – " + _("printer reports: {errors}").format(errors=", ".join(errs))
        return text


def parse_status(data: bytes) -> PrinterStatus:
    """Parse the 32-byte status reply (layout from Brother's public raster command reference).

    ====  ==============================  =====================================================
    Byte  Field                           Values
    ====  ==============================  =====================================================
     0    print head mark                 0x80
     1    size                            0x20 (32)
     2    Brother code                    0x42 ('B')
     3    series code                     0x30 ('0')
     4    model code                      0x67 PT-P700, 0x68 PT-P750W, … (``MODELS``)
     5    country code                    0x30
     6-7  reserved
     8    error information 1             bit 0 no media, 1 end of media, 2 cutter jam, 3 weak batteries,
                                          4 printer in use, 5 turned off, 6 high-voltage adapter, 7 fan
     9    error information 2             bit 0 replace media (wrong media), 1 expansion buffer full,
                                          2 communication error, 3 communication buffer full,
                                          4 cover open, 5 overheating, 6 black mark not detected, 7 system
    10    media width                     mm (0 = no tape)
    11    media type                      0x00 none, 0x01 laminated, 0x03 non-laminated,
                                          0x11 heat-shrink 2:1, 0x17 heat-shrink 3:1, 0xFF incompatible
    12-14 number of colours, fonts, Japanese fonts (0)
    15    mode                            various mode settings
    16    density (0)
    17    media length (0 for continuous tape)
    18    status type                     0x00 reply to status request, 0x01 printing completed,
                                          0x02 error, 0x04 turned off, 0x05 notification, 0x06 phase change
    19    phase type                      0x00 editing (ready to receive), 0x01 printing
    20-21 phase number                    big endian
    22    notification number             0x00 none, 0x01 cover open, 0x02 cover closed
    23    expansion area
    24    tape colour                     0x01 white, 0x03 clear, 0x04 red, … (``TAPE_COLOURS``)
    25    text colour                     0x01 white, 0x04 red, 0x05 blue, 0x08 black, … (``TEXT_COLOURS``)
    26-29 hardware settings
    30-31 reserved
    ====  ==============================  =====================================================
    """
    data = bytes(data)
    if len(data) < STATUS_SIZE:
        raise BadStatus(_("Incomplete status reply ({n} of 32 bytes).").format(n=len(data)))
    data = data[:STATUS_SIZE]
    if data[0] != 0x80 or data[1] != 0x20 or data[2] != 0x42:
        raise BadStatus(_("Not a P-touch status reply (starts with {head}).").format(head=data[:3].hex(" ")))
    return PrinterStatus(
        model_code=data[4], error1=data[8], error2=data[9], media_width_mm=data[10], media_type_code=data[11],
        mode=data[15], status_type_code=data[18], phase_type_code=data[19],
        phase_number=(data[20] << 8) | data[21], notification_code=data[22],
        tape_colour_code=data[24], text_colour_code=data[25], raw=data)


def build_status(model: int = 0x67, width: int = 12, media: int = 0x01, error1: int = 0, error2: int = 0,
                 status_type: int = 0, phase: int = 0, tape_colour: int = 0x01, text_colour: int = 0x08) -> bytes:
    """Synthetic status block (for tests and demos), same layout as :func:`parse_status`."""
    b = bytearray(STATUS_SIZE)
    b[0:6] = bytes([0x80, 0x20, 0x42, 0x30, model, 0x30])
    b[8], b[9], b[10], b[11] = error1, error2, width, media
    b[18], b[19] = status_type, phase
    b[24], b[25] = tape_colour, text_colour
    return bytes(b)


# ---------------------------------------------------------------------------------------------- discovery

def parse_device_id(text: str) -> dict[str, str]:
    """IEEE-1284 device ID "MFG:Brother;CMD:PT-CBP;MDL:PT-P700;CLS:PRINTER;" -> {"MFG": "Brother", …}."""
    out: dict[str, str] = {}
    for part in text.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().upper()] = v.strip()
    return out


def is_ptouch(device_id: str) -> bool:
    d = parse_device_id(device_id)
    mfg = d.get("MFG") or d.get("MANUFACTURER") or ""
    mdl = d.get("MDL") or d.get("MODEL") or ""
    return "brother" in mfg.lower() and (mdl.upper().startswith("PT-") or "P-TOUCH" in mdl.upper())


def _ioc_read(type_: str, nr: int, size: int) -> int:
    # Linux _IOC(_IOC_READ, type, nr, size): dir << 30 | size << 16 | type << 8 | nr
    return (2 << 30) | (size << 16) | (ord(type_) << 8) | nr


def read_device_id_ioctl(path: str) -> str:
    """IEEE-1284 ID via ioctl LPIOC_GET_DEVICE_ID (first two bytes: big-endian length incl. themselves)."""
    size = 1024
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        buf = bytearray(size)
        fcntl.ioctl(fd, _ioc_read("P", 1, size), buf, True)
    finally:
        os.close(fd)
    n = max(0, min(size, (buf[0] << 8 | buf[1]))) - 2
    return bytes(buf[2:2 + n]).decode("latin-1", "replace") if n > 0 else ""


def device_id(name: str, sysfs_root: str = SYSFS_USBMISC, dev_root: str = DEV_USB,
              use_ioctl: bool = True) -> str:
    p = Path(sysfs_root) / name / "device" / "ieee1284_id"
    try:
        return p.read_text(encoding="latin-1").strip()
    except OSError:
        pass
    if use_ioctl:
        try:
            return read_device_id_ioctl(os.path.join(dev_root, name))
        except OSError:
            pass
    return ""


def find_devices(sysfs_root: str = SYSFS_USBMISC, dev_root: str = DEV_USB,
                 use_ioctl: bool = True) -> list[tuple[str, str]]:
    """[(device path, IEEE-1284 ID)] of all USB printer devices that are Brother P-touch printers."""
    root = Path(sysfs_root)
    if not root.is_dir():
        return []
    out = []
    for entry in sorted(root.glob("lp*")):
        did = device_id(entry.name, sysfs_root, dev_root, use_ioctl)
        if did and is_ptouch(did):
            out.append((os.path.join(dev_root, entry.name), did))
    return out


def resolve_device(path: Optional[str] = None, sysfs_root: str = SYSFS_USBMISC, dev_root: str = DEV_USB,
                   use_ioctl: bool = True) -> str:
    """Explicit path > ETIKETTOR_PRINTER_DEV > first discovered P-touch device; else DeviceNotFound."""
    path = path or os.environ.get(ENV_DEVICE) or None
    if path:
        if not os.path.exists(path):
            raise DeviceNotFound(_("Printer device {path} does not exist.").format(path=path))
        return path
    found = find_devices(sysfs_root, dev_root, use_ioctl)
    if not found:
        raise DeviceNotFound(_("No Brother P-touch printer found on USB (/dev/usb/lp*)."))
    return found[0][0]


# ---------------------------------------------------------------------------------------------- CUPS guard

def active_jobs(queue: Optional[str] = None, run: Callable = subprocess.run) -> list[str]:
    """Lines of ``lpstat -o [queue]`` (waiting or printing jobs). Without CUPS: []. If the queue is
    unknown to CUPS, all jobs are checked (conservative)."""
    def lpstat(args):
        return run(["lpstat", "-o", *args], capture_output=True, text=True, timeout=5)
    try:
        r = lpstat([queue] if queue else [])
        if queue and r.returncode != 0:
            r = lpstat([])
    except FileNotFoundError:
        return []                               # no CUPS client tools: nothing can be printing via CUPS
    except subprocess.TimeoutExpired:
        raise PrinterBusy(_("CUPS does not answer; not asking the printer."))
    return [ln for ln in (r.stdout or "").splitlines() if ln.strip()]


def ensure_idle(queue: Optional[str] = None, run: Callable = subprocess.run) -> None:
    jobs = active_jobs(queue, run)
    if jobs:
        raise PrinterBusy(_("A print job is active ({job}); the printer is not asked while printing.")
                          .format(job=jobs[0].split()[0]))


# ---------------------------------------------------------------------------------------------- query

def _open(path: str) -> int:
    try:
        return os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    except OSError as e:
        if e.errno in (errno.EACCES, errno.EPERM):
            raise PermissionDenied(_("No permission to open {path}.").format(path=path)) from e
        if e.errno == errno.EBUSY:
            raise PrinterBusy(_("{path} is in use by another program.").format(path=path)) from e
        if e.errno in (errno.ENOENT, errno.ENODEV, errno.ENXIO):
            raise DeviceNotFound(_("Printer device {path} does not exist.").format(path=path)) from e
        raise PrinterStatusError(_("Cannot open {path}: {error}").format(path=path, error=e.strerror)) from e


def _write_all(fd: int, data: bytes, deadline: float, path: str) -> None:
    view = memoryview(data)
    while view:
        left = deadline - time.monotonic()
        if left <= 0:
            raise StatusTimeout(_("The printer at {path} does not accept data (timeout).").format(path=path))
        _r, w, _x = select.select([], [fd], [], left)
        if not w:
            continue
        try:
            n = os.write(fd, view)
        except BlockingIOError:
            continue
        view = view[n:]


def _read_status(fd: int, deadline: float, path: str) -> bytes:
    buf = b""
    while len(buf) < STATUS_SIZE:
        left = deadline - time.monotonic()
        if left <= 0:
            raise StatusTimeout(_("The printer at {path} did not answer in time.").format(path=path))
        r, _w, _x = select.select([fd], [], [], min(left, 0.1))
        if not r:
            continue
        try:
            chunk = os.read(fd, STATUS_SIZE - len(buf))
        except BlockingIOError:
            continue
        if chunk:
            buf += chunk
        else:
            time.sleep(0.02)                    # usblp may return 0 bytes before the reply is there
    return buf


def query_status(dev: Optional[str] = None, queue: Optional[str] = None, timeout: float = DEFAULT_TIMEOUT,
                 run: Callable = subprocess.run, sysfs_root: str = SYSFS_USBMISC,
                 dev_root: str = DEV_USB) -> PrinterStatus:
    """Ask the printer for its status. Refuses while a CUPS job is active (PrinterBusy).

    Raises DeviceNotFound, PermissionDenied, PrinterBusy, StatusTimeout or BadStatus (all PrinterStatusError).
    """
    ensure_idle(queue, run)
    path = resolve_device(dev, sysfs_root, dev_root)
    fd = _open(path)
    try:
        deadline = time.monotonic() + timeout
        _write_all(fd, QUERY, deadline, path)
        reply = _read_status(fd, deadline, path)
    except OSError as e:
        if e.errno == errno.EBUSY:
            raise PrinterBusy(_("{path} is in use by another program.").format(path=path)) from e
        raise PrinterStatusError(_("Error talking to {path}: {error}").format(path=path, error=e.strerror)) from e
    finally:
        os.close(fd)
    st = parse_status(reply)
    st.device = path
    return st


# ---------------------------------------------------------------------------------------------- CLI

def describe(st: PrinterStatus) -> str:
    lines = [st.summary(),
             f"  device:        {st.device or '-'}",
             f"  model:         {st.model} (0x{st.model_code:02X})",
             f"  media width:   {st.media_width_mm} mm",
             f"  media type:    {st.media_type} (0x{st.media_type_code:02X})",
             f"  tape colour:   {st.tape_colour or '-'} (0x{st.tape_colour_code:02X})",
             f"  text colour:   {st.text_colour or '-'} (0x{st.text_colour_code:02X})",
             f"  errors:        {', '.join(st.errors) or 'none'} (0x{st.error1:02X} 0x{st.error2:02X})",
             f"  status type:   {st.status_type}",
             f"  phase:         {st.phase} (number {st.phase_number})",
             f"  notification:  {st.notification or '-'}",
             f"  raw:           {st.raw.hex(' ')}"]
    return "\n".join(lines)


def main(argv: Optional[list[str]] = None) -> int:
    from .i18n import set_language
    set_language()
    ap = argparse.ArgumentParser(prog="python3 -m etikettor.printerstatus",
                                 description="Ask a Brother P-touch printer (USB) which tape is loaded. "
                                             "Sends only a status request, never prints.")
    ap.add_argument("--dev", help=f"printer device (default: ${ENV_DEVICE} or auto-detect /dev/usb/lp*)")
    ap.add_argument("--queue", help="CUPS queue to check for active jobs (default: all jobs)")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds to wait for the reply")
    ap.add_argument("--list", action="store_true", help="only list detected P-touch devices")
    args = ap.parse_args(argv)
    if args.list:
        found = find_devices()
        for path, did in found:
            print(f"{path}\t{did}")
        if not found:
            print(_("No Brother P-touch printer found on USB (/dev/usb/lp*)."), file=sys.stderr)
        return 0 if found else 1
    try:
        st = query_status(args.dev, args.queue, args.timeout)
    except PermissionDenied as e:
        print(f"{e}\n{_(PermissionDenied.hint)}", file=sys.stderr)
        return 2
    except PrinterStatusError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(describe(st))
    return 0


if __name__ == "__main__":
    sys.exit(main())
