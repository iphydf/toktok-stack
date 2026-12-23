"""Nix-backed Rust, cross-target rust-std, and bindgen toolchains for Bazel."""

load("@rules_nixpkgs_core//:nixpkgs.bzl", "nixpkgs_package")
load("@rules_nixpkgs_rust//:rust.bzl", "nixpkgs_rust_configure")

_IOS_BUILD = """
load("@rules_rust//rust:toolchain.bzl", "rust_stdlib_filegroup", "rust_toolchain")

rust_stdlib_filegroup(
    name = "rust_std",
    srcs = glob(["lib/rustlib/{triple}/lib/*.rlib"]),
)

rust_toolchain(
    name = "rust_impl",
    binary_ext = "",
    cargo = "@nixpkgs_rust//:cargo",
    clippy_driver = "@nixpkgs_rust//:clippy_driver",
    default_edition = "2021",
    dylib_ext = ".dylib",
    exec_triple = "aarch64-apple-darwin",
    rust_doc = "@nixpkgs_rust//:rust_doc",
    rust_std = ":rust_std",
    rustc = "@nixpkgs_rust//:rustc",
    rustc_lib = "@nixpkgs_rust//:rustc_lib",
    rustfmt = "@nixpkgs_rust//:rustfmt",
    staticlib_ext = ".a",
    stdlib_linkflags = [
        "-lSystem",
        "-lobjc",
    ],
    target_triple = "{triple}",
    visibility = ["//visibility:public"],
)
"""

def _nix_rust_impl(_ctx):
    nixpkgs_rust_configure(
        name = "nixpkgs_rust",
        repository = "@nixpkgs",
        default_edition = "2021",
        register = False,
    )

    # Cross-compilation Rust toolchains reusing nixpkgs' exact rustc (matching
    # host proc-macro ABI) paired with target rust-std built from rustLibSrc.
    nixpkgs_package(
        name = "nixpkgs_rust_android_arm64",
        build_file = "//third_party/rust:android_arm64.BUILD",
        nix_file = "//tools/workspace:rust_std.nix",
        nixopts = ["--argstr", "target", "aarch64-linux-android"],
        repository = "@nixpkgs",
    )

    for name, triple in {
        "ios_arm64": "aarch64-apple-ios",
        "ios_simulator_arm64": "aarch64-apple-ios-sim",
    }.items():
        nixpkgs_package(
            name = "nixpkgs_rust_" + name,
            build_file_content = _IOS_BUILD.format(triple = triple),
            nix_file = "//tools/workspace:rust_std.nix",
            nixopts = ["--argstr", "target", triple],
            repository = "@nixpkgs",
        )

    nixpkgs_package(
        name = "nixpkgs_rust_windows_x86_64",
        build_file = "//third_party/rust:windows_x86_64.BUILD",
        nix_file = "//tools/workspace:rust_std.nix",
        nixopts = ["--argstr", "target", "x86_64-pc-windows-gnu"],
        repository = "@nixpkgs",
    )

    nixpkgs_package(
        name = "nixpkgs_libclang",
        repository = "@nixpkgs",
        attribute_path = "rustc.llvmPackages.libclang.lib",
        build_file_content = """
load("@rules_cc//cc:defs.bzl", "cc_library")

cc_library(
    name = "libclang",
    srcs = glob(["lib/libclang.so*", "lib/libclang.dylib*"], allow_empty = True),
    visibility = ["//visibility:public"],
)
""",
    )

    # Tools built on the compiler (rustc_private) link against rustc's own
    # library and the LLVM that rustc was built with.
    nixpkgs_package(
        name = "nixpkgs_librustc_driver",
        repository = "@nixpkgs",
        attribute_path = "rustc.unwrapped",
        build_file_content = """
load("@rules_cc//cc:defs.bzl", "cc_library")

cc_library(
    name = "librustc_driver",
    srcs = glob(["lib/librustc_driver-*.so"]),
    target_compatible_with = [
        "@platforms//os:linux",
        "@platforms//cpu:x86_64",
    ],
    visibility = ["//visibility:public"],
)
""",
    )

    nixpkgs_package(
        name = "nixpkgs_libllvm",
        repository = "@nixpkgs",
        attribute_path = "rustc.llvmPackages.llvm.lib",
        build_file_content = """
load("@rules_cc//cc:defs.bzl", "cc_library")

cc_library(
    name = "libllvm",
    srcs = glob(["lib/libLLVM*.so*"]),
    target_compatible_with = [
        "@platforms//os:linux",
        "@platforms//cpu:x86_64",
    ],
    visibility = ["//visibility:public"],
)
""",
    )

    nixpkgs_package(
        name = "nixpkgs_bindgen",
        repository = "@nixpkgs",
        attribute_path = "rust-bindgen",
        build_file_content = """
load("@rules_rust_bindgen//:defs.bzl", "rust_bindgen_toolchain")

filegroup(
    name = "bindgen_bin",
    srcs = ["bin/bindgen"],
    visibility = ["//visibility:public"],
)

rust_bindgen_toolchain(
    name = "bindgen_toolchain",
    bindgen = ":bindgen_bin",
    libclang = "@nixpkgs_libclang//:libclang",
    visibility = ["//visibility:public"],
)

toolchain(
    name = "toolchain",
    toolchain = ":bindgen_toolchain",
    toolchain_type = "@rules_rust_bindgen//:toolchain_type",
)
""",
    )

nix_rust = module_extension(
    implementation = _nix_rust_impl,
)
