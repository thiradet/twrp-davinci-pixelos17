"""Check the davinci source overlay and the Android recovery ramdisk."""
import gzip
from pathlib import Path
import struct
import subprocess
import sys

RELEASE = "17"
PATCH = "2026-12-01"
VENDOR_PATCH = "2021-10-01"
LIMIT = 67108864


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def check_fstab(text):
    rows = [line.split() for line in text.splitlines() if line.startswith("/dev/")]
    data = [row for row in rows if row[1] == "/data"]
    require(len(data) == 1 and data[0][2] == "f2fs", "Expected one F2FS data row")
    options = set(data[0][4].split(","))
    for flag in (
        "fileencryption=aes-256-xts:aes-256-cts:v2+inlinecrypt_optimized+wrappedkey_v0",
        "metadata_encryption=aes-256-xts:wrappedkey_v0",
        "keydirectory=/metadata/vold/metadata_encryption",
    ):
        require(flag in options, f"Missing {flag}")


def check_tree(tree):
    board = (tree / "BoardConfig.mk").read_text().splitlines()
    flags = {
        "PLATFORM_VERSION": RELEASE,
        "PLATFORM_SECURITY_PATCH": PATCH,
        "VENDOR_SECURITY_PATCH": VENDOR_PATCH,
        "BOARD_RECOVERYIMAGE_PARTITION_SIZE": str(LIMIT),
        "TW_USE_FSCRYPT_POLICY": "2",
        "TW_INCLUDE_FBE_METADATA_DECRYPT": "true",
    }
    for name, value in flags.items():
        require(f"{name} := {value}" in board, f"Check {name}")
    check_fstab((tree / "recovery/root/system/etc/recovery.fstab").read_text())
    require((tree / "prebuilt/Image.gz").stat().st_size > 1000000, "Missing kernel")
    print("Device configuration validated")


def ramdisk_files(data):
    offset = 0
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        require(header[:6] in (b"070701", b"070702"), "Invalid newc header")
        size = int(header[54:62], 16)
        name_size = int(header[94:102], 16)
        offset += 110
        name = data[offset:offset + name_size - 1].decode().lstrip("./")
        if name == "TRAILER!!!":
            return
        start = (offset + name_size + 3) & ~3
        require(start + size <= len(data), "Truncated ramdisk")
        if name.endswith(("prop.default", "default.prop", "recovery.fstab")) and size:
            if int(header[14:22], 16) & 0o170000 == 0o100000:
                yield name, data[start:start + size].decode()
        offset = (start + size + 3) & ~3
    raise SystemExit("Missing CPIO trailer")


def check_image(path):
    image = path.read_bytes()
    require(4096 < len(image) <= LIMIT and image[:8] == b"ANDROID!", "Invalid recovery size or magic")
    kernel, _, ramdisk, _, _, _, _, page, version, os_field = struct.unpack_from("<10I", image, 8)
    require(page == 4096 and version in (1, 2) and kernel and ramdisk, "Unexpected boot layout")
    print(f"Header v{version}, image {len(image)} bytes, OS field {os_field:#x}")
    start = page + ((kernel + page - 1) // page) * page
    raw = image[start:start + ramdisk]
    require(len(raw) == ramdisk, "Incomplete ramdisk")
    if raw.startswith(b"\x1f\x8b"):
        raw = gzip.decompress(raw)
    elif raw.startswith((b"\x02\x21\x4c\x18", b"\x04\x22\x4d\x18")):
        raw = subprocess.run(["lz4", "-dc"], input=raw, stdout=subprocess.PIPE, check=True).stdout
    files = dict(ramdisk_files(raw))
    print("Inspected", sorted(files))
    fstab = [value for key, value in files.items() if key.endswith("recovery.fstab")]
    require(bool(fstab), "No packaged recovery.fstab")
    check_fstab(fstab[0])
    for name, expected in {
        "ro.build.version.release": RELEASE,
        "ro.build.version.security_patch": PATCH,
        "ro.vendor.build.security_patch": VENDOR_PATCH,
    }.items():
        values = {line.split("=", 1)[1] for value in files.values()
                  for line in value.splitlines() if line.startswith(name + "=")}
        print(name, sorted(values))
        require(values == {expected}, f"Expected {name}={expected}")
    print("Static checks passed. Hardware decryption remains untested.")


if __name__ == "__main__":
    check_tree(Path(sys.argv[1]))
    if len(sys.argv) == 3:
        check_image(Path(sys.argv[2]))
