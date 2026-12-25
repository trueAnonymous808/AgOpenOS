# The build tools. shim and GRUB come from here, signed by Microsoft and Debian.
FROM debian:trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    mmdebstrap curl ca-certificates debian-archive-keyring squashfs-tools dosfstools mtools fdisk gzip \
    binutils openssl python3 git zstd shim-signed grub-efi-amd64-signed grub-efi-ia32-bin grub-pc-bin grub-common \
    gcc libc6-dev librsvg2-bin netpbm
