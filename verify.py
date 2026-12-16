"""Check the davinci source overlay and the Android recovery ramdisk."""
import gzip
import hashlib
from pathlib import Path
import struct
import subprocess
import sys

RELEASE = "17"
PATCH = "2026-12-01"
VENDOR_PATCH = "2021-10-01"
LIMIT = 67108864
PREBUILTS = {
    "Image.gz": "538af8f16e0b9a78b57a85f9f8fde25fd00c1bc5dbdcdde9ce0903ad7bddeeb0",
    "dtbo.img": "fba31ce408920bafcaedddc9bef45ce7d908381ebc5130baa65ab766dcc65550",
    "dtb/davinci.dtb": "fb7cbb256235704bbd2bf4c0cae1af4bd534303932c0230a1f76830221312fb8",
}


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
        "BOARD_BOOTIMG_HEADER_VERSION": "2",
        "BOARD_INCLUDE_RECOVERY_DTBO": "true",
        "BOARD_INCLUDE_DTB_IN_BOOTIMG": "true",
        "TW_USE_FSCRYPT_POLICY": "2",
        "TW_INCLUDE_FBE_METADATA_DECRYPT": "true",
    }
    for name, value in flags.items():
        require(f"{name} := {value}" in board, f"Check {name}")
    check_fstab((tree / "recovery/root/system/etc/recovery.fstab").read_text())
    for name, digest in PREBUILTS.items():
        data = (tree / "prebuilt" / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"Unexpected {name}")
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


def check_layout(image):
    def align(size):
        return (size + 4095) // 4096 * 4096

    kernel, ka, ramdisk, ra, second, _, tags, page, version = struct.unpack_from("<9I", image, 8)
    overlay, offset, header, dtb, addr = struct.unpack_from("<IQIIQ", image, 1632)
    require((version, header, page, second) == (2, 1660, 4096, 0), "Expected davinci v2 layout")
    require((ka, ra, tags, addr) == (0x8000, 0x1000000, 0x100, 0x1f00000), "Wrong load addresses")
    start = page + align(kernel)
    require(ramdisk and offset == start + align(ramdisk), "Wrong recovery DTBO offset")
    base = offset + align(overlay)
    parts = {
        "Image.gz": image[page:page + kernel],
        "dtbo.img": image[offset:offset + overlay],
        "dtb/davinci.dtb": image[base:base + dtb],
    }
    for name, data in parts.items():
        require(hashlib.sha256(data).hexdigest() == PREBUILTS[name], f"Wrong packaged {name}")
        print(name, len(data), "bytes, matched original")
    require(image[-64:-60] == b"AVBf", "Missing AVB footer")
    return start, ramdisk


def check_image(path):
    image = path.read_bytes()
    require(4096 < len(image) <= LIMIT and image[:8] == b"ANDROID!", "Invalid recovery size or magic")
    start, ramdisk = check_layout(image)
    version, os_field = struct.unpack_from("<II", image, 40)
    print(f"Header v{version}, image {len(image)} bytes, OS field {os_field:#x}")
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
