#!/usr/bin/env python3
"""Read actual device IPA metadata and optionally verify every Web resource."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import re
import struct
import zipfile


def arm64_slice(data):
    thin = {b"\xcf\xfa\xed\xfe": "<", b"\xfe\xed\xfa\xcf": ">"}
    fat = {b"\xca\xfe\xba\xbe": (">", 20), b"\xbe\xba\xfe\xca": ("<", 20),
           b"\xca\xfe\xba\xbf": (">", 32), b"\xbf\xba\xfe\xca": ("<", 32)}
    if data[:4] in thin:
        if struct.unpack_from(thin[data[:4]] + "I", data, 4)[0] == 0x0100000C:
            return data
    elif data[:4] in fat:
        endian, width = fat[data[:4]]
        count, = struct.unpack_from(endian + "I", data, 4)
        if count > 64 or 8 + count * width > len(data):
            raise ValueError("Invalid fat Mach-O architecture table")
        for i in range(count):
            off = 8 + i * width
            cpu, = struct.unpack_from(endian + "I", data, off)
            fmt = "QQ" if width == 32 else "II"
            start, size = struct.unpack_from(endian + fmt, data, off + 8)
            if cpu == 0x0100000C:
                if start + size > len(data):
                    raise ValueError("Truncated arm64 slice")
                return arm64_slice(data[start:start + size])
    raise ValueError("Executable has no supported arm64 Mach-O slice")


def verify_device_platform(binary):
    data = arm64_slice(binary)
    endian = "<" if data[:4] == b"\xcf\xfa\xed\xfe" else ">"
    count, size = struct.unpack_from(endian + "II", data, 16)
    end = 32 + size
    if count > 10000 or end > len(data):
        raise ValueError("Invalid Mach-O load commands")
    offset, platforms, legacy = 32, [], False
    for _ in range(count):
        command, length = struct.unpack_from(endian + "II", data, offset)
        if length < 8 or offset + length > end:
            raise ValueError("Invalid Mach-O load command length")
        if command == 0x32:
            if length < 24:
                raise ValueError("Truncated LC_BUILD_VERSION")
            platforms.append(struct.unpack_from(endian + "I", data, offset + 8)[0])
        if command == 0x25:
            legacy = True
        offset += length
    if offset != end or (platforms and any(p != 2 for p in platforms)) or not (platforms or legacy):
        raise ValueError("Mach-O does not establish an iOS device build (simulator is not accepted)")


def audit(path, bundle_id=None, version=None, build=None, web_root=None, require_selection_guard=False):
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate ZIP member names")
        infos = [n for n in names if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
        if len(infos) != 1:
            raise ValueError("Expected exactly one main app Info.plist")
        info = plistlib.loads(archive.read(infos[0]))
        for key, expected in [("CFBundleIdentifier", bundle_id), ("CFBundleShortVersionString", version), ("CFBundleVersion", build)]:
            if not info.get(key) or (expected is not None and str(info[key]) != str(expected)):
                raise ValueError(f"Unexpected or missing {key}: {info.get(key)!r}")
        if info.get("DTPlatformName") != "iphoneos":
            raise ValueError("Info.plist is not from an iphoneos device build")
        if not re.fullmatch(r"\d+(\.\d+)*", str(info.get("MinimumOSVersion", ""))):
            raise ValueError("Missing valid MinimumOSVersion")
        base = infos[0].removesuffix("Info.plist")
        executable = info.get("CFBundleExecutable", "")
        if not executable or "/" in executable:
            raise ValueError("Invalid main executable name")
        binary = archive.read(base + executable)
        verify_device_platform(binary)
        if require_selection_guard and b"setTextInteractionEnabled:" not in binary:
            raise ValueError("Required native text selection setter is absent")
        verified = {}
        if web_root is not None:
            root = Path(web_root)
            if not root.is_dir():
                raise ValueError("Local Web root is missing")
            paths = list(root.rglob("*"))
            if any(p.is_symlink() for p in paths):
                raise ValueError("Local Web resources must not contain symlinks")
            local = {p.relative_to(root).as_posix(): p for p in paths if p.is_file()}
            prefix = base + "Web/"
            shipped = {n[len(prefix):] for n in names if n.startswith(prefix) and not n.endswith("/")}
            if not local or set(local) != shipped:
                raise ValueError(f"Web member mismatch; missing={sorted(set(local)-shipped)}, extra={sorted(shipped-set(local))}")
            for name, file in sorted(local.items()):
                content = archive.read(prefix + name)
                if content != file.read_bytes():
                    raise ValueError(f"Shipped Web resource differs from verified candidate: {name}")
                verified[name] = {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        entitlements = set()
        for name in names:
            if name.startswith(base) and name.endswith((".xcent", ".entitlements")):
                entitlements.update(plistlib.loads(archive.read(name)).keys())
        return {"bundleIdentifier": info["CFBundleIdentifier"],
                "name": info.get("CFBundleDisplayName") or info.get("CFBundleName"),
                "version": str(info["CFBundleShortVersionString"]), "buildVersion": str(info["CFBundleVersion"]),
                "minOSVersion": str(info["MinimumOSVersion"]), "size": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "arm64": True, "machoPlatform": "iOS device",
                "appPermissions": {"privacy": {k: v for k, v in info.items() if k.startswith("NS") and k.endswith("UsageDescription")},
                                   "entitlements": sorted(entitlements - {"application-identifier", "com.apple.developer.team-identifier"})},
                "bundleCodeSignaturePresent": any(n.startswith(base + "_CodeSignature/") for n in names),
                "signatureAssessment": "not-verified; entitlement file inventory is not signature extraction",
                "verifiedWebFiles": verified}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa", type=Path)
    parser.add_argument("--bundle-id")
    parser.add_argument("--version")
    parser.add_argument("--build")
    parser.add_argument("--web-root", type=Path)
    parser.add_argument("--require-selection-guard", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        result = audit(args.ipa, args.bundle_id, args.version, args.build, args.web_root, args.require_selection_guard)
    except (ValueError, OSError, KeyError, struct.error, zipfile.BadZipFile, plistlib.InvalidFileException) as error:
        parser.exit(2, f"IPA verification failed: {error}\n")
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    print(text, end="")


if __name__ == "__main__":
    main()
