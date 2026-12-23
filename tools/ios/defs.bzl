"""Generic iOS app packaging rules."""

# The minimum version in .bazelrc (--ios_minimum_os).
MIN_OS = "15.0"

def _ios_app_impl(ctx):
    simulator = ctx.target_platform_has_constraint(
        ctx.attr._simulator[platform_common.ConstraintValueInfo],
    )
    out = ctx.actions.declare_file(
        ctx.label.name + ("-simulator.zip" if simulator else ".ipa"),
    )
    args = ctx.actions.args()
    args.add("--out", out)
    args.add("--binary", ctx.executable.binary)
    args.add("--infoplist", ctx.file.infoplist)
    args.add("--app-name", ctx.attr.app_name)
    args.add("--platform", "iPhoneSimulator" if simulator else "iPhoneOS")
    args.add("--min-os", MIN_OS)
    args.add_all(ctx.files.resources, before_each = "--resource")
    ctx.actions.run(
        executable = ctx.executable._package,
        outputs = [out],
        inputs = [ctx.executable.binary, ctx.file.infoplist] + ctx.files.resources,
        arguments = [args],
        mnemonic = "IosPackage",
        progress_message = "Packing %{output}",
    )
    launcher = ctx.actions.declare_file(ctx.label.name + "_install.sh")
    ctx.actions.write(
        launcher,
        "#!/bin/sh\nexec \"$PWD/{install}\" \"$PWD/{app}\" \"$@\"\n".format(
            app = out.short_path,
            install = ctx.executable._install.short_path,
        ),
        is_executable = True,
    )
    return [DefaultInfo(
        executable = launcher,
        files = depset([out]),
        runfiles = ctx.runfiles([out]).merge(ctx.attr._install[DefaultInfo].default_runfiles),
    )]

ios_app = rule(
    doc = """Packages an iOS app that isn't signed for devices.

For iPhones, this is an IPA. For the simulator, it's a zip of the app.
`bazel run` signs and installs it. See //tools/ios:install.
""",
    implementation = _ios_app_impl,
    executable = True,
    attrs = {
        "app_name": attr.string(
            doc = "Name of the app and its executable.",
            mandatory = True,
        ),
        "binary": attr.label(
            doc = "The executable, e.g. a swift_binary.",
            cfg = "target",
            executable = True,
            mandatory = True,
        ),
        "infoplist": attr.label(
            allow_single_file = [".plist"],
            mandatory = True,
        ),
        "resources": attr.label_list(
            doc = "Files for the top directory of the app.",
            allow_files = True,
        ),
        "_install": attr.label(
            default = "//tools/ios:install",
            cfg = "exec",
            executable = True,
        ),
        "_package": attr.label(
            default = "//tools/ios:package",
            cfg = "exec",
            executable = True,
        ),
        "_simulator": attr.label(default = "@apple_support//constraints:simulator"),
    },
)
