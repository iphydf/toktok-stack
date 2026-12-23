# Most of Blinc's Swift code is only in its example app.
filegroup(
    name = "swift_srcs",
    srcs = glob([".tmp_git_root/mobile/example/platforms/ios/BlincApp/*.swift"]) + [
        "swift/BlincAccessibility.swift",
    ],
    visibility = ["//visibility:public"],
)

filegroup(
    name = "swift_bridging_header",
    srcs = [".tmp_git_root/mobile/example/platforms/ios/BlincApp/Blinc-Bridging-Header.h"],
    visibility = ["//visibility:public"],
)
