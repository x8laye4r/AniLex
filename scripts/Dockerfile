FROM debian:stable

ARG ARCH=x86_64
ARG QT_VERSION=6.10.1
ARG QTKEYCHAIN_VERSION=0.18.0
ARG QT_ROOT=/opt/Qt/current

ENV DEBIAN_FRONTEND=noninteractive \
    QT_ROOT=${QT_ROOT} \
    PATH=${QT_ROOT}/bin:/opt/tools/bin:${PATH} \
    LD_LIBRARY_PATH=${QT_ROOT}/lib \
    CMAKE_PREFIX_PATH=${QT_ROOT} \
    APPIMAGE_EXTRACT_AND_RUN=1

# install all dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        ca-certificates \
        cmake \
        desktop-file-utils \
        file \
        git \
        gpg \
        libdbus-1-dev \
        libdrm-dev \
        libegl1-mesa-dev \
        libfontconfig1-dev \
        libfreetype-dev \
        libgbm-dev \
        libgl1-mesa-dev \
        libice-dev \
        libsecret-1-dev \
        libsm-dev \
        libssl-dev \
        libwayland-dev \
        libx11-dev \
        libx11-xcb-dev \
        libxcb-cursor-dev \
        libxcb-dri3-dev \
        libxcb-glx0-dev \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-present-dev \
        libxcb-randr0-dev \
        libxcb-render-util0 \
        libxcb-shape0 \
        libxcb-shm0-dev \
        libxcb-sync-dev \
        libxcb-util-dev \
        libxcb-xfixes0-dev \
        libxcb-xinerama0 \
        libxcb-xinerama0-dev \
        libxcb-xinput-dev \
        libxcb-xkb1 \
        libxext-dev \
        libxi-dev \
        libxkbcommon-dev \
        libxkbcommon-x11-0 \
        libxrender-dev \
        libxtst-dev \
        ninja-build \
        patchelf \
        python3 \
        python3-pip \
        python3-venv \
        wget \
        xz-utils \
    && rm -rf /var/lib/apt/lists/*

# install python tools (grpahql-core)
RUN python3 -m venv /opt/tools \
    && /opt/tools/bin/pip install --no-cache-dir aqtinstall graphql-core

RUN case "${ARCH}" in \
        x86_64) \
            /opt/tools/bin/aqt install-qt linux desktop "${QT_VERSION}" linux_gcc_64 --outputdir /opt/Qt \
            && ln -s "/opt/Qt/${QT_VERSION}/gcc_64" /opt/Qt/current \
            ;; \
        aarch64) \
            /opt/tools/bin/aqt install-qt linux_arm64 desktop "${QT_VERSION}" linux_gcc_arm64 --outputdir /opt/Qt \
            && ln -s "/opt/Qt/${QT_VERSION}/gcc_arm64" /opt/Qt/current \
            ;; \
        *) \
            echo "Unsupported ARCH: ${ARCH}" >&2; exit 1 \
            ;; \
    esac

# build qt6keychain
RUN git clone --depth 1 --branch "${QTKEYCHAIN_VERSION}" \
        https://github.com/frankosterfeld/qtkeychain.git /tmp/qtkeychain \
    && cmake -S /tmp/qtkeychain -B /tmp/qtkeychain/build -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="${QT_ROOT}" \
        -DCMAKE_PREFIX_PATH="${QT_ROOT}" \
        -DBUILD_WITH_QT6=ON \
        -DBUILD_TEST_APPLICATION=OFF \
        -DBUILD_TRANSLATIONS=OFF \
    && cmake --build /tmp/qtkeychain/build \
    && cmake --install /tmp/qtkeychain/build \
    && rm -rf /tmp/qtkeychain \
    && ldconfig

WORKDIR /src
COPY . .

RUN /opt/tools/bin/python codegen/main.py

RUN ARCH="${ARCH}" bash scripts/build_appimage.sh
