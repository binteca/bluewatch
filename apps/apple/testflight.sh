#!/usr/bin/env bash
# Archives the BlueWatch client for iOS and macOS and uploads both to App Store
# Connect for TestFlight (rules.md #69). Runs on the MacBook Pro build host.
#
#   ./testflight.sh <build-number> [ios|macos|all]
#
# The build number must be higher than every build App Store Connect already
# has for io.binteca.bluewatch. Upload uses the Apple account signed in to
# Xcode; this script handles no credential.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

build="${1:-}"; what="${2:-all}"
if ! [[ "${build}" =~ ^[0-9]+$ ]]; then
    echo "usage: ./testflight.sh <build-number> [ios|macos|all]" >&2
    exit 2
fi
if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "Apple builds run on the MacBook Pro build host." >&2
    exit 2
fi

out="build.noindex"   # .noindex keeps app bundles out of Spotlight (rules.md #29)
xcodegen generate >/dev/null

ship() {
    local platform="$1" archive="${out}/BlueWatch-$1.xcarchive"
    rm -rf "${archive}" "${out}/export-$1"
    xcodebuild -project BlueWatch.xcodeproj -scheme BlueWatch \
        -destination "generic/platform=${platform}" \
        -derivedDataPath "${out}/dd" -archivePath "${archive}" \
        -allowProvisioningUpdates CURRENT_PROJECT_VERSION="${build}" archive \
        | grep -E 'error|ARCHIVE' || true
    [[ -d "${archive}" ]] || { echo "archive failed for ${platform}" >&2; exit 1; }
    xcodebuild -exportArchive -archivePath "${archive}" \
        -exportOptionsPlist ExportOptions.plist -exportPath "${out}/export-$1" \
        -allowProvisioningUpdates
    echo "uploaded ${platform} build ${build} from $(git rev-parse --short HEAD)"
}

case "${what}" in
    ios)   ship iOS ;;
    macos) ship macOS ;;
    all)   ship iOS; ship macOS ;;
    *)     echo "unknown target: ${what}" >&2; exit 2 ;;
esac
