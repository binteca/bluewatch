"""Several SDRs with a job each, receive only (sdr.py)."""

import tempfile
import unittest
from pathlib import Path

from bluewatch import sdr


def fake_usb(root: Path, name: str, vid: str, pid: str, serial: str = "") -> None:
    d = root / name
    d.mkdir()
    (d / "idVendor").write_text(vid)
    (d / "idProduct").write_text(pid)
    if serial:
        (d / "serial").write_text(serial)


class ReceiveOnlyTest(unittest.TestCase):
    def test_transmit_tools_refused(self):
        for tool in ("hackrf_transfer", "/usr/bin/hackrf_transfer", "rtl_tcp", "bash", "python3"):
            with self.subTest(tool=tool):
                with self.assertRaises(sdr.TransmitRefused):
                    sdr.rx_command([tool, "-t", "x.iq"])
        self.assertEqual(sdr.rx_command(["rtl_433", "-F", "json"])[0], "rtl_433")


class DiscoverPlanTest(unittest.TestCase):
    def test_discover_and_default_roles(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            fake_usb(root, "1-1", "0bda", "2838", "00000001")
            fake_usb(root, "1-2", "1d50", "6089", "abcd")
            fake_usb(root, "1-3", "0bda", "2838", "00000002")
            fake_usb(root, "1-4", "303a", "4001", "x")
            devs = sdr.discover(str(root))
        self.assertEqual([d.key for d in devs], ["rtl:00000001", "hackrf:abcd", "rtl:00000002"])
        roles = dict((d.key, r) for d, r in sdr.plan(devs, {}))
        self.assertEqual(roles, {"rtl:00000001": "rtl433", "hackrf:abcd": "rtl433-868", "rtl:00000002": "rtl433-868"})
        roles = dict((d.key, r) for d, r in sdr.plan(devs, {"rtl:00000001": "sweep", "hackrf:abcd": "rtl433"}))
        self.assertEqual(roles["rtl:00000001"], "rtl433")     # an old saved "sweep" falls back
        self.assertEqual(roles["hackrf:abcd"], "rtl433")
        self.assertEqual(devs[1].rtl433_device_arg(), "driver=hackrf,serial=abcd")
        self.assertEqual(devs[0].rtl433_device_arg(), ":00000001")

    def test_sdrplay_and_other_soapy_radios(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            fake_usb(root, "1-1", "1df7", "3000", "RSP1A")       # SDRplay, any product id
            fake_usb(root, "1-2", "1df7", "9999")                # a model newer than this list
            fake_usb(root, "1-3", "1d50", "60a1", "A1")          # Airspy
            fake_usb(root, "1-4", "0456", "b673", "P1")          # Pluto
            devs = sdr.discover(str(root))
        self.assertEqual([d.kind for d in devs], ["sdrplay", "sdrplay", "airspy", "pluto"])
        self.assertEqual(devs[0].rtl433_device_arg(), "driver=sdrplay,serial=RSP1A")   # two plugged in
        self.assertEqual(devs[1].rtl433_device_arg(), "driver=sdrplay")
        self.assertEqual(devs[2].rtl433_device_arg(), "driver=airspy,serial=A1")
        self.assertEqual(devs[3].rtl433_device_arg(), "driver=plutosdr")
        self.assertEqual(devs[0].as_dict()["label"], "SDRplay RSP")
        self.assertEqual(devs[0].sample_rate("1200k"), "2000k")
        self.assertEqual(devs[0].sample_rate("1000k"), "1000k")
        self.assertEqual(devs[2].sample_rate("1000k"), "2500k")
        roles = dict((d.key, r) for d, r in sdr.plan(devs, {devs[2].key: "rtl433-915"}))
        self.assertEqual(roles[devs[0].key], "rtl433-868")
        self.assertEqual(roles[devs[2].key], "rtl433-915")
        self.assertEqual(set(sdr.FIXED_ROLE_FREQS), set(sdr.ROLES) - {"rtl433", "spectrum", "off"})

    def test_single_sdrplay_is_not_picked_by_serial(self):
        with tempfile.TemporaryDirectory() as t:
            fake_usb(Path(t), "1-1", "1df7", "3000", "RSP1A")
            devs = sdr.discover(t)
        self.assertEqual(devs[0].rtl433_device_arg(), "driver=sdrplay")

    def test_macos_ioreg(self):
        import plistlib
        tree = [{"idVendor": 0x05ac, "idProduct": 1, "IORegistryEntryChildren": [
            {"idVendor": 0x0bda, "idProduct": 0x2838, "USB Serial Number": "00000001",
             "USB Product Name": "RTL2838UHIDIR", "locationID": 0x01100000, "USB Address": 3},
            {"idVendor": 0x1df7, "idProduct": 0x3000, "locationID": 0x01200000, "USB Address": 4},
        ]}]
        devs = sdr.parse_ioreg(plistlib.dumps(tree))
        self.assertEqual([(d.kind, d.serial) for d in devs], [("rtl", "00000001"), ("sdrplay", None)])
        self.assertEqual(devs[0].rtl433_device_arg(), ":00000001")
        self.assertEqual(sdr.parse_ioreg(b""), [])
        self.assertEqual(sdr.parse_ioreg(b"not a plist"), [])


if __name__ == "__main__":
    unittest.main()
