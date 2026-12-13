from unittest import TestCase

from lutris.util.wine.log import find_missing_dlls, identify_log_hints


class TestWineLog(TestCase):
    def test_explicit_error_independent_of_exit_code(self):
        for code in (0, 53):
            with self.subTest(code=code):
                log = (
                    "0138:err:module:import_dll Library mfc140.dll "
                    '(which is needed by L"S:\\Games\\M2EX.exe") not found\n'
                    f"Exit with return code {code}\n"
                )
                self.assertEqual(find_missing_dlls(log), ["mfc140.dll"])

    def test_timestamp_process_thread_and_crlf(self):
        log = "45.123:0020:0034:err:module:import_dll Library VCRUNTIME140_1.DLL not found\r\n"
        self.assertEqual(find_missing_dlls(log), ["VCRUNTIME140_1.DLL"])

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
                self.assertEqual(find_missing_dlls(log), [])

    def test_multiple_dlls_preserve_order_and_ignore_case_duplicates(self):
        log = "\n".join(
            f"0138:err:module:import_dll Library {dll} not found"
            for dll in ("MFC140.dll", "vcruntime140_1.dll", "mfc140.DLL", "d3dx9_43.dll")
        )
        self.assertEqual(find_missing_dlls(log), ["MFC140.dll", "vcruntime140_1.dll", "d3dx9_43.dll"])

    def test_reported_dependency_families_are_deduplicated(self):
        log = "\n".join(
            f"0138:err:module:import_dll Library {dll} not found"
            for dll in ("MSVCP140.dll", "mfc140.dll", "d3dx9_43.dll", "D3DX9_42.DLL", "unknown.dll")
        )
        self.assertEqual(identify_log_hints(log, find_missing_dlls(log)), ["vc_runtime", "d3dx9"])

    def test_vulkan_memory_mapping_error_without_dll_failure(self):
        self.assertEqual(identify_log_hints("err: VK_ERROR_MEMORY_MAP_FAILED", []), ["vulkan_map"])
        self.assertEqual(identify_log_hints("VK_ERROR_MEMORY_MAP_FAILED_OTHER", []), [])

    def test_shader_noise_threshold_and_unrelated_output(self):
        line = "0138:fixme:d3dcompiler:compile shader\n"
        self.assertEqual(identify_log_hints(line * 999, []), [])
        self.assertEqual(identify_log_hints(line * 18000, []), ["shader_noise"])
        self.assertEqual(identify_log_hints("[script.err] repeated\n" * 1000, []), [])
        self.assertEqual(identify_log_hints("Exit with return code 53\nMSVCP140.dll", []), [])
