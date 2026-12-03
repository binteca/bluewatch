#!/usr/bin/env bash
# Builds the BlueWatch Android client. Runs only as a GitLab CI job on the
# estate Arch Linux build VM (rules.md #52/#60); it is not a workstation build.
# Toolchain lives in the job's own .runtime/ and is fetched at pinned versions.
set -euo pipefail

if [[ -z "${CI:-}" ]]; then
    echo "ci/android.sh runs in GitLab CI on the Arch build VM, not on a workstation." >&2
    exit 2
fi
if [[ "$(uname -s)" != "Linux" ]] || ! grep -q '^ID=arch$' /etc/os-release; then
    echo "Refusing: this job is routed to the Arch Linux build VM (found $(uname -s))." >&2
    exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="${ROOT}/.runtime/android"
GRADLE_VERSION="8.10.2"
CMDLINE_TOOLS_ZIP="commandlinetools-linux-11076708_latest.zip"
CMDLINE_TOOLS_SHA256="2d2d50857e4eb553af5a6dc3ad507a17adf43d115264b1afc116f95c92e5e258"
JDK_URL="https://api.adoptium.net/v3/binary/latest/17/ga/linux/x64/jdk/hotspot/normal/eclipse"
mkdir -p "${RUNTIME}"

# JDK 17: use the VM's when it has one, otherwise a private Temurin.
java_major() { "$1" -version 2>&1 | sed -n 's/.*version "\([0-9]*\).*/\1/p' | head -1; }
if command -v java >/dev/null && [[ "$(java_major java)" == "17" ]]; then
    JAVA_HOME="$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")"
else
    if [[ ! -x "${RUNTIME}/jdk/bin/java" ]]; then
        curl -fsSL --retry 3 -o "${RUNTIME}/jdk.tar.gz" "${JDK_URL}"
        mkdir -p "${RUNTIME}/jdk"
        tar -xzf "${RUNTIME}/jdk.tar.gz" -C "${RUNTIME}/jdk" --strip-components=1
        rm -f "${RUNTIME}/jdk.tar.gz"
    fi
    JAVA_HOME="${RUNTIME}/jdk"
fi
export JAVA_HOME PATH="${JAVA_HOME}/bin:${PATH}"
java -version 2>&1 | head -1

# Android SDK.
export ANDROID_HOME="${RUNTIME}/sdk" ANDROID_SDK_ROOT="${RUNTIME}/sdk"
SDKMANAGER="${ANDROID_HOME}/cmdline-tools/latest/bin/sdkmanager"
if [[ ! -x "${SDKMANAGER}" ]]; then
    curl -fsSL --retry 3 -o "${RUNTIME}/cmdline-tools.zip" "https://dl.google.com/android/repository/${CMDLINE_TOOLS_ZIP}"
    echo "${CMDLINE_TOOLS_SHA256}  ${RUNTIME}/cmdline-tools.zip" | sha256sum -c -
    rm -rf "${RUNTIME}/cmdline-unpack" && mkdir -p "${RUNTIME}/cmdline-unpack" "${ANDROID_HOME}/cmdline-tools"
    (cd "${RUNTIME}/cmdline-unpack" && python3 -m zipfile -e "${RUNTIME}/cmdline-tools.zip" .)
    rm -rf "${ANDROID_HOME}/cmdline-tools/latest"
    mv "${RUNTIME}/cmdline-unpack/cmdline-tools" "${ANDROID_HOME}/cmdline-tools/latest"
    chmod +x "${ANDROID_HOME}/cmdline-tools/latest/bin/"*
    rm -rf "${RUNTIME}/cmdline-unpack" "${RUNTIME}/cmdline-tools.zip"
fi
set +o pipefail
yes | "${SDKMANAGER}" --licenses >/dev/null
set -o pipefail
"${SDKMANAGER}" "platforms;android-34" "build-tools;34.0.0" "platform-tools" >/dev/null

# Gradle, verified against the checksum Gradle publishes for the release.
GRADLE_HOME="${RUNTIME}/gradle-${GRADLE_VERSION}"
if [[ ! -x "${GRADLE_HOME}/bin/gradle" ]]; then
    base="https://services.gradle.org/distributions/gradle-${GRADLE_VERSION}-bin.zip"
    curl -fsSL --retry 3 -o "${RUNTIME}/gradle.zip" "${base}"
    echo "$(curl -fsSL --retry 3 "${base}.sha256")  ${RUNTIME}/gradle.zip" | sha256sum -c -
    (cd "${RUNTIME}" && python3 -m zipfile -e gradle.zip .)
    chmod +x "${GRADLE_HOME}/bin/gradle"
    rm -f "${RUNTIME}/gradle.zip"
fi

export GRADLE_USER_HOME="${RUNTIME}/gradle-home"
cd "${ROOT}/apps/android"

# A release build needs the project's own signing environment. Without it the
# job still proves the build, and says plainly that the result is debug-signed.
if [[ -n "${BLUEWATCH_ANDROID_KEYSTORE:-}" ]]; then
    variant="release"; task="assembleRelease"
else
    variant="debug"; task="assembleDebug"
    echo "NOTE: no signing environment; building the DEBUG variant (debug key, not for distribution)."
fi
"${GRADLE_HOME}/bin/gradle" --no-daemon --console=plain "${task}"

OUT="${ROOT}/dist/android"
rm -rf "${OUT}" && mkdir -p "${OUT}"
apk="$(find app/build/outputs/apk/${variant} -name '*.apk' | head -1)"
name="BlueWatch-1.0.0-${variant}.apk"
cp "${apk}" "${OUT}/${name}"
"${ANDROID_HOME}/build-tools/34.0.0/apksigner" verify --print-certs "${OUT}/${name}" | grep -E 'SHA-256|DN' || true
"${ANDROID_HOME}/build-tools/34.0.0/aapt2" dump badging "${OUT}/${name}" | grep -E "^package:|^sdkVersion|^targetSdkVersion|native-code" || true
(cd "${OUT}" && sha256sum "${name}" | tee SHA256SUMS)
echo "source ${CI_COMMIT_SHA:-unknown} · job ${CI_JOB_ID:-unknown} · runner ${CI_RUNNER_ID:-unknown} ${CI_RUNNER_DESCRIPTION:-} · $(uname -m)"
