import os
import shutil

from conan import ConanFile
from conan.tools.apple import is_apple_os
from conan.tools.build import check_min_cppstd
from conan.tools.cmake import CMake, CMakeToolchain, cmake_layout
from conan.tools.files import collect_libs, copy, replace_in_file, rmdir
from conan.tools.scm import Git

required_conan_version = ">=2.1"


class FlatbuffersConan(ConanFile):
    name = "flatbuffers"
    version = "23.5.26.1"
    license = "Apache-2.0"
    url = "https://github.com/conan-io/conan-center-index"
    homepage = "http://google.github.io/flatbuffers"
    topics = ("serialization", "rpc", "json-parser")
    description = "Memory Efficient Serialization Library"
    exports = "LICENSE"

    settings = "os", "arch", "compiler", "build_type"
    package_type = "library"
    options = {
        "shared": [True, False],
        "fPIC": [True, False],
        "header_only": [True, False],
    }
    default_options = {
        "shared": False,
        "fPIC": True,
        "header_only": False,
    }
    extension_properties = {"compatibility_cppstd": False}

    def _has_flatc(self, info=False):
        # These targets cannot run the packaged compiler.
        host_os = self.info.settings.os if info else self.settings.os
        return host_os not in ["Android", "iOS", "watchOS", "tvOS", "Neutrino"]

    def export_sources(self):
        repository_root = os.path.join(self.recipe_folder, "..", "..")
        # The index excludes generated build trees and local checkout state.
        index_entries = Git(self, folder=repository_root).run(
            "ls-files --cached -s -z -- "
            "CMakeLists.txt CMake include src grpc/src/compiler LICENSE"
        )
        for entry in filter(None, index_entries.split("\0")):
            metadata, path = entry.split("\t", 1)
            if metadata.startswith("160000 "):
                continue
            destination = os.path.join(self.export_sources_folder, path)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copy2(os.path.join(repository_root, path), destination, follow_symlinks=False)
        copy(
            self, "FlatcTargets.cmake",
            src=self.recipe_folder, dst=self.export_sources_folder,
        )

    def config_options(self):
        if self.settings.os == "Windows":
            del self.options.fPIC

    def configure(self):
        self.settings.compiler.cppstd = "17"
        if self.options.shared or self.options.header_only:
            self.options.rm_safe("fPIC")
        if self.options.header_only:
            del self.options.shared

    def layout(self):
        cmake_layout(self)

    def package_id(self):
        if self.info.options.header_only and not self._has_flatc(info=True):
            self.info.clear()

    def validate(self):
        check_min_cppstd(self, 17)

    def source(self):
        # Upstream installs Windows shared-library runtimes alongside archives.
        replace_in_file(
            self, os.path.join(self.source_folder, "CMakeLists.txt"),
            "RUNTIME DESTINATION ${CMAKE_INSTALL_LIBDIR}",
            "RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR}",
            strict=True,
        )

    def generate(self):
        toolchain = CMakeToolchain(self)
        toolchain.variables["FLATBUFFERS_CPP_STD"] = 17
        toolchain.variables["FLATBUFFERS_BUILD_TESTS"] = False
        toolchain.variables["FLATBUFFERS_INSTALL"] = True
        toolchain.variables["FLATBUFFERS_BUILD_FLATLIB"] = (
            not self.options.header_only and not self.options.shared
        )
        toolchain.variables["FLATBUFFERS_BUILD_FLATC"] = self._has_flatc()
        toolchain.variables["FLATBUFFERS_STATIC_FLATC"] = False
        toolchain.variables["FLATBUFFERS_BUILD_FLATHASH"] = False
        toolchain.variables["FLATBUFFERS_BUILD_SHAREDLIB"] = (
            not self.options.header_only and self.options.shared
        )
        # The profile, rather than upstream's Clang default, selects the runtime.
        toolchain.variables["FLATBUFFERS_LIBCXX_WITH_CLANG"] = False
        toolchain.variables["CMAKE_WINDOWS_EXPORT_ALL_SYMBOLS"] = True
        toolchain.cache_variables["CMAKE_POLICY_DEFAULT_CMP0042"] = "NEW"
        if is_apple_os(self):
            toolchain.variables["CMAKE_MACOSX_BUNDLE"] = False
        toolchain.generate()

    def build(self):
        cmake = CMake(self)
        cmake.configure()
        cmake.build()

    def package(self):
        copy(
            self, "LICENSE*", src=self.source_folder,
            dst=os.path.join(self.package_folder, "licenses"),
        )
        cmake = CMake(self)
        cmake.install()
        rmdir(self, os.path.join(self.package_folder, "lib", "cmake"))
        rmdir(self, os.path.join(self.package_folder, "lib", "pkgconfig"))
        copy(
            self, "FlatcTargets.cmake", src=self.source_folder,
            dst=os.path.join(self.package_folder, self._module_path),
        )
        copy(
            self, "BuildFlatBuffers.cmake",
            src=os.path.join(self.source_folder, "CMake"),
            dst=os.path.join(self.package_folder, self._module_path),
        )

    @property
    def _module_path(self):
        return os.path.join("lib", "cmake")

    def package_info(self):
        self.cpp_info.set_property("cmake_find_mode", "both")
        self.cpp_info.set_property("cmake_module_file_name", "flatbuffers")
        self.cpp_info.set_property("cmake_file_name", "flatbuffers")
        cmake_target = "flatbuffers"
        if not self.options.header_only and self.options.shared:
            cmake_target += "_shared"
        self.cpp_info.set_property("cmake_target_name", f"flatbuffers::{cmake_target}")
        self.cpp_info.set_property("pkg_config_name", "flatbuffers")

        if not self.options.header_only:
            self.cpp_info.components["libflatbuffers"].includedirs = ["include"]
            self.cpp_info.components["libflatbuffers"].libs = collect_libs(self)
            if self.settings.os in ["Linux", "FreeBSD"]:
                self.cpp_info.components["libflatbuffers"].system_libs.append("m")

        build_modules = [
            os.path.join(self._module_path, "FlatcTargets.cmake"),
            os.path.join(self._module_path, "BuildFlatBuffers.cmake"),
        ]
        self.cpp_info.set_property("cmake_build_modules", build_modules)
