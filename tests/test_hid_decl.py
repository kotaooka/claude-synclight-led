"""#10 HID API の戻り値の型が Windows SDK の宣言どおりであること。"""
import ctypes
import unittest

from helpers import C  # noqa: F401
import synclight_led as L


class HidDeclarationTest(unittest.TestCase):
    def test_restypes_match_sdk(self):
        # BOOLEAN HidD_GetPreparsedData(...) / NTSTATUS HidP_GetCaps(...)
        self.assertIs(L.hid.HidD_GetPreparsedData.restype, ctypes.c_ubyte)
        self.assertIs(L.hid.HidP_GetCaps.restype, ctypes.c_long)
        self.assertEqual(L.HIDP_STATUS_SUCCESS, 0x00110000)


if __name__ == "__main__":
    unittest.main()
