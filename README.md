# TWRP for davinci • PixelOS 17

Experimental recovery build for Redmi K20 / Mi 9T with retrofit dynamic partitions.
The build runner fetches the [dynamic device tree](https://github.com/adi8900/twrp_device_xiaomi_davinci/tree/f0ab6cd82e2f5f44bbf8ce14a2aa4ecf91e4e492) and applies the files under `device/xiaomi/davinci/`.
The [TWRP 12.1 manifest](https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp/tree/6dc117d9cbd08430daa16db2013560e1c4017fa8) supplies recovery and the Qualcomm decryption packages. The workflow records resolved revisions in manifest.xml.

The target PixelOS build reports Android 17, platform patch 2026-12-01 and vendor patch 2021-10-01. Recheck these values against the installed ROM before using a different release. The recovery base remains Android 12.1.
The overlay sets those version fields for Keymaster, specifies F2FS, FBE v2 and hardware-wrapped metadata encryption, and omits the upstream dummy-super installer from the product. It keeps the upstream recovery kernel and Qualcomm binaries. The existing recovery logged KEY_REQUIRES_UPGRADE followed by INVALID_ARGUMENT. Matching versions is an experiment, and compatibility with the device's hardware-backed keys requires a separate test.

## Build

Push to main or select **Actions → Build davinci recovery → Run workflow**.
The image artifact includes SHA256SUMS. The logs artifact contains build diagnostics and the device-tree diff. The build checks the 64 MiB limit, Android header, packaged properties and fstab. It runs entirely on GitHub's Ubuntu runner. Keep images private for testing on the target device.
