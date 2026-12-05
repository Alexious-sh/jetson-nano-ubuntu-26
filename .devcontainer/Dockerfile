FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bc \
        bison \
        binutils-aarch64-linux-gnu \
        ca-certificates \
        coreutils \
        cpp \
        findutils \
        flex \
        gcc \
        gcc-13 \
        gcc-13-aarch64-linux-gnu \
        git \
        kmod \
        libssl-dev \
        make \
        perl \
        python3 \
        xz-utils \
    && rm -rf /var/lib/apt/lists/*
