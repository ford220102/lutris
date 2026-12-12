from unittest import TestCase

from lutris.util.wine.log import find_missing_dll


class TestWineLog(TestCase):
    def test_explicit_error_independent_of_exit_code(self):
        for code in (0, 53):
            with self.subTest(code=code):
                log = (
                    "0138:err:module:import_dll Library mfc140.dll "
                    '(which is needed by L"S:\\Games\\M2EX.exe") not found\n'
                    f"Exit with return code {code}\n"
                )
                self.assertEqual(find_missing_dll(log), "mfc140.dll")

    def test_timestamp_process_thread_and_crlf(self):
        log = "45.123:0020:0034:err:module:import_dll Library VCRUNTIME140_1.DLL not found\r\n"
        self.assertEqual(find_missing_dll(log), "VCRUNTIME140_1.DLL")

    def test_no_diagnosis_without_explicit_wine_error(self):
        for log in (
            "",
            "Exit with return code 53",
            "0138:err:module:loader_init Importing dlls failed, status c0000135",
            "0138:trace:loaddll:build_module Loaded mfc140.dll",
            "Documentation: err:module:import_dll Library example.dll not found",
            "0138:err:module:import_dll Library mfc140.dll not found but substituted",
        ):
            with self.subTest(log=log):
                self.assertIsNone(find_missing_dll(log))
