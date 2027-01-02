#!/bin/bash
# Build AgOpenOS: the USB stick image and the update files. Runs as root on Debian 13, usually in
# a container (build/in-docker.sh, or the GitHub workflow).
#
#   build/build.sh --app DIR [--ask DIR] [--version V] [--repo OWNER/NAME] [--key FILE] [--snapshot STAMP]
#
#   --ask       AgOpenAI's checkout, for the "?" (without it there is none)
#   --app       published AgOpenWeb.Desktop (linux-x64, self-contained)
#   --version   default: YY.M.D-dev
#   --repo      GitHub repository whose releases the terminal looks at for updates
#   --key       Ed25519 private key that signs updates; default keys/update.key, made when missing
#   --snapshot  build from snapshot.debian.org at this time (20261222T000000Z): the same packages
#               every time
#
# Result in out/: agopenos-V.img.gz, agopenos-V.aowup, agopenos-program-V.aowapp, SHA256SUMS
set -euo pipefail
cd "$(dirname "$0")/.."
TOP=$PWD OUT=$TOP/out APP='' VERSION=$(date -u +%y.%-m.%-d)-dev REPO='' KEY=$TOP/keys/update.key SNAP='' ASK=''
while [ $# -gt 0 ]; do
	case $1 in
		--app) APP=$(realpath "$2");; --ask) ASK=$(realpath "$2");; --version) VERSION=${2#v};; --repo) REPO=$2;;
		--key) KEY=$(realpath "$2");; --snapshot) SNAP=$2;;
		*) sed -n '2,17p' "$0"; exit 2;;
	esac; shift 2
done
[ "$(id -u)" = 0 ] || { echo "run as root (in a container)" >&2; exit 1; }
[ -f "$APP/AgOpenWeb.Desktop" ] || { echo "--app: no AgOpenWeb.Desktop in '$APP'" >&2; exit 1; }
[[ $VERSION =~ ^[A-Za-z0-9][A-Za-z0-9._+-]{0,59}$ ]] || { echo "bad version" >&2; exit 1; }

# Always a new, empty directory: nothing that was there before is ever removed.
WORK=$(mktemp -d "${TMPDIR:-/var/tmp}/agopenos-XXXXXX")
R=$WORK/root P=$WORK/payload
mkdir -p "$P" "$OUT"
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(git -C "$TOP" log -1 --format=%ct 2>/dev/null || date +%s)}

if [ ! -f "$KEY" ]; then
	echo "==> No signing key: making keys/update.key. Keep it: installed terminals accept updates signed with it only."
	(umask 077; openssl genpkey -algorithm ed25519 -out "$KEY")
fi

echo "==> Debian packages"
mirror=https://deb.debian.org/debian security=https://security.debian.org/debian-security opt=''
[ -n "$SNAP" ] && { mirror=https://snapshot.debian.org/archive/debian/$SNAP
	security=https://snapshot.debian.org/archive/debian-security/$SNAP opt='[check-valid-until=no] '; }
comp="main contrib non-free-firmware"
cat >"$WORK/sources.list" <<S
deb $opt$mirror trixie $comp
deb $opt$mirror trixie-updates $comp
deb $opt$security trixie-security $comp
S
packages=$(sed 's/#.*//' build/packages.list | xargs | tr ' ' ,)
debian() {
	mmdebstrap --mode=root --variant=minbase --architectures=amd64 \
		--aptopt='Acquire::Retries "5"' --aptopt='APT::Install-Recommends "false"' \
		--dpkgopt='path-exclude=/usr/share/man/*' --dpkgopt='path-exclude=/usr/share/locale/*' \
		--dpkgopt='path-exclude=/usr/share/doc/*' --dpkgopt='path-include=/usr/share/doc/*/copyright' \
		--include="$packages" trixie "$R" "$WORK/sources.list"
}
# One lost connection among 400 packages is no reason to give up.
debian || { sleep 20; rm -rf --one-file-system "${R:?}"; debian; }

echo "==> AgOpenOS files"
cp -a --no-preserve=ownership rootfs/. "$R/"
if [ -n "$ASK" ]; then        # before the rights are set below
	cp -r --no-preserve=ownership "$ASK/service/aoa" "$R/usr/lib/aow/aoa"
	cp -r --no-preserve=ownership "$ASK/knowledge" "$R/usr/share/aow/aoa"
	cp --no-preserve=ownership "$ASK"/ui/{ask.js,ask.css,drive.js,mind.js,mind.bin,listen.js,agronika.json} "$R/usr/share/aow/ui/"
	rm -rf "$R/usr/lib/aow/aoa/__pycache__"
	install -D -m 0644 "$ASK/LICENSE.md" "$R/usr/share/doc/agopenai/copyright"
else
	rm "$R"/etc/systemd/system/aow-ask.{socket,service}
fi
cp --no-preserve=ownership reports/address.json "$R/usr/share/aow/reports.json"     # where fault data goes (docs/REPORTS.md)
find "$R/usr/share/aow" "$R/usr/lib/aow" "$R/etc/systemd/system" "$R/etc/polkit-1/rules.d" -type f -exec chmod 0644 {} +
find "$R/usr/share/aow" "$R/usr/lib/aow" -type d -exec chmod 0755 {} +
gcc -O2 -Wall -Werror -o "$R/usr/lib/aow/splash" build/splash.c
# The logo with the system's name under it, in the letters of the page.
cat >"$WORK/fonts.conf" <<-END
	<?xml version="1.0"?><fontconfig><dir>$R/usr/share/fonts</dir><cachedir>$WORK/fonts</cachedir></fontconfig>
END
name='<text x="72.76" y="174" text-anchor="middle" font-family="Noto Sans" font-weight="700" font-size="25" fill="#e7eef9">AgOpenOS</text>'
sed -e 's|viewBox="0 0 145.52083 145.52084"|viewBox="0 0 145.52 182"|' -e "s|</svg>|$name</svg>|" "$R/usr/share/aow/ui/logo.svg" >"$WORK/start.svg"
grep -q 'viewBox="0 0 145.52 182"' "$WORK/start.svg" && grep -q AgOpenOS "$WORK/start.svg"
FONTCONFIG_FILE=$WORK/fonts.conf rsvg-convert -w 480 -h 600 -b black "$WORK/start.svg" | pngtopnm >"$R/usr/share/aow/logo.ppm"
chmod 0755 "$R"/usr/lib/aow/{run-app,can,kiosk,browser,splash,screen-ready} "$R/etc/initramfs-tools/hooks/aow" \
	"$R/etc/initramfs-tools/scripts/init-top/aow-splash"
chmod 0644 "$R/usr/share/aow/logo.ppm"
chmod 0440 "$R/etc/sudoers.d/aow-service"
mkdir -p "$R/opt/agopenweb" "$R/data"
cp -r "$APP/." "$R/opt/agopenweb/"
chmod -R a+rX,go-w "$R/opt/agopenweb"; chmod 0755 "$R/opt/agopenweb/AgOpenWeb.Desktop"
openssl pkey -in "$KEY" -pubout -out "$R/usr/share/aow/update.pub"
app_version=$(strings -el "$APP/AgOpenWeb.Desktop.dll" | grep -E '^[0-9]+\.[0-9]+\.[0-9]+.*\+[0-9a-f]{7,40}$' | head -n1 || true)
printf '{"version":"%s","program":"%s","repo":"%s","built":%s}\n' \
	"$VERSION" "${app_version:?the program has no version}" "$REPO" "$SOURCE_DATE_EPOCH" >"$R/usr/share/aow/version.json"
touch -d "@$SOURCE_DATE_EPOCH" "$R/usr/share/aow/version.json"

echo "==> Drivers the kernel does not have"
# A small system of its own with the compiler and the headers of exactly this kernel.
kernel=$(ls "$R/lib/modules") && test "$(wc -w <<<"$kernel")" = 1
headers() {
	mmdebstrap --mode=root --variant=minbase --architectures=amd64 --aptopt='Acquire::Retries "5"' \
		--aptopt='APT::Install-Recommends "false"' --include="make,gcc,linux-headers-$kernel" trixie "$WORK/drivers" "$WORK/sources.list"
}
headers || { sleep 20; rm -rf --one-file-system "$WORK/drivers"; headers; }
cp -r build/toucan "$WORK/drivers/toucan"
echo 'obj-m := toucan.o' >"$WORK/drivers/toucan/Makefile"
chroot "$WORK/drivers" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C make -C "/lib/modules/$kernel/build" M=/toucan modules
install -Dm 0644 "$WORK/drivers/toucan/toucan.ko" "$R/lib/modules/$kernel/updates/toucan.ko"
rm -rf --one-file-system "$WORK/drivers"

echo "==> RustDesk (remote help), as its makers publish it"
rd=1.5.5 rd_sum=351ad84e10042e061170287ef5332c9fd8d2c8a41596441ea1fefbc452f4f26f
curl -fsSL --retry 5 -o "$WORK/rustdesk.deb" "https://github.com/rustdesk/rustdesk/releases/download/$rd/rustdesk-$rd-x86_64.deb"
echo "$rd_sum  $WORK/rustdesk.deb" | sha256sum -c -
cp "$WORK/rustdesk.deb" "$R/tmp/rustdesk.deb"

if [ -n "$ASK" ]; then
	echo "==> parakeet-cli (speech to text for the helper), as the makers of whisper.cpp publish it"
	# One library for each kind of processor, the program chooses. What it hears with is fetched by the driver (rootfs/usr/share/aow/speech.json).
	wh=b5907 wh_sum=a6199027fe5b4239c84171d2bca4c0ff44ec86a515494d5a39b237b212d429bd
	curl -fsSL --retry 5 -o "$WORK/whisper.tar.gz" "https://github.com/ggml-org/whisper.cpp/releases/download/$wh/whisper-bin-ubuntu-x64.tar.gz"
	echo "$wh_sum  $WORK/whisper.tar.gz" | sha256sum -c -
	mkdir "$WORK/whisper" "$R/usr/lib/aow/hear"
	tar -C "$WORK/whisper" --strip-components=1 --no-same-owner -xzf "$WORK/whisper.tar.gz"
	(cd "$WORK/whisper"; cp -P parakeet-cli libparakeet.so* libggml*.so* "$R/usr/lib/aow/hear/")
	install -D -m 0644 "$WORK/whisper/LICENSE" "$R/usr/share/doc/whisper.cpp/copyright"
fi

echo "==> aow-linkd (the implement's own screen on the CAN card), as its makers publish it"
link=0.1.4 link_sum=2b3890f65f02ab76d588f9821075b86b7191cc1925502edf94afbf9099119347
curl -fsSL --retry 5 -o "$WORK/aow-linkd.tar.gz" "https://github.com/chriskinal/SharpIsoTerm/releases/download/v$link/aow-linkd-linux-x64.tar.gz"
echo "$link_sum  $WORK/aow-linkd.tar.gz" | sha256sum -c -
mkdir "$WORK/aow-linkd" && tar -xzf "$WORK/aow-linkd.tar.gz" -C "$WORK/aow-linkd" --no-same-owner
install -m 0755 "$WORK/aow-linkd/aow-linkd/aow-linkd" "$R/usr/lib/aow/aow-linkd"
install -D -m 0644 "$WORK/aow-linkd/aow-linkd/LICENSE" "$R/usr/share/doc/aow-linkd/copyright"

echo "==> System set-up"
in_root() { chroot "$R" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LC_ALL=C.UTF-8 "$@"; }
mount -t proc proc "$R/proc"; trap 'umount "$R/proc" 2>/dev/null || true' EXIT
in_root sh -eux <<'S'
depmod "$(ls /lib/modules)"
modinfo -k "$(ls /lib/modules)" toucan gs_usb peak_usb kvaser_usb slcan >/dev/null
# Fixed ids: the files on /data keep their owner across updates.
groupadd -g 903 aowui
for u in agopenweb:900 kiosk:901 aowsys:902; do
	groupadd -g "${u#*:}" "${u%:*}"
	useradd -u "${u#*:}" -g "${u#*:}" -M -d "/data/${u%:*}" -s /usr/sbin/nologin "${u%:*}"
done
usermod -aG dialout agopenweb
usermod -aG aowui,video,input,render,audio kiosk
usermod -aG aowui,systemd-journal aowsys
useradd -u 1000 -m -s /bin/bash -G sudo,systemd-journal service
usermod -p '!' service
usermod -p '!' root
echo agopen >/etc/hostname
printf '127.0.0.1 localhost\n127.0.1.1 agopen\n::1 localhost\n' >/etc/hosts
echo 'LANG=C.UTF-8' >/etc/default/locale
: >/etc/fstab
systemctl set-default graphical.target
systemctl enable aow-boot aow-screen aow-readahead agopenweb aow-system aow-kiosk aow-health aow-watch aow-buttons aow-keep.timer aow-send.timer NetworkManager systemd-timesyncd
systemctl disable ssh.service nftables.service || true
[ ! -e /etc/systemd/system/aow-ask.socket ] || systemctl enable aow-ask.socket
# Only while other devices may come in: helper.py starts it (firewall).
systemctl disable avahi-daemon.service avahi-daemon.socket
# Only on a machine with a modem: 90-aow-modem.rules starts it.
systemctl disable ModemManager.service
ls /usr/lib/*/NetworkManager/*/libnm-device-plugin-wwan.so
# Some makers lock the radio until the machine it was built into asks for it. These are ModemManager's own answers to
# that, used only for a modem that refuses to start. The last is Dell's DW5811e, a Sierra EM7455 like the one before it.
mkdir -p /etc/ModemManager/fcc-unlock.d
for id in 105b:e0ab 105b:e0c3 03f0:4e1d 1199:9079 413c:81a3 413c:81a8 14c3:4d75 1eac:1001 1eac:1004 1eac:1007 2c7c:030a 2c7c:0313 2c7c:0314 2c7c:0801; do
	test -x "/usr/share/ModemManager/fcc-unlock.available.d/$id"
	ln -s "/usr/share/ModemManager/fcc-unlock.available.d/$id" "/etc/ModemManager/fcc-unlock.d/$id"
done
ln -s /usr/share/ModemManager/fcc-unlock.available.d/1199 /etc/ModemManager/fcc-unlock.d/413c:81b6
sed -i 's/^#\?host-name=.*/host-name=agopenos/; s/^#\?use-ipv6=.*/use-ipv6=no/; s/^#\?publish-workstation=.*/publish-workstation=no/; s/^#\?publish-hinfo=.*/publish-hinfo=no/' /etc/avahi/avahi-daemon.conf
grep -q '^host-name=agopenos$' /etc/avahi/avahi-daemon.conf
systemctl mask getty@tty1.service apt-daily.timer apt-daily-upgrade.timer dpkg-db-backup.timer \
	e2scrub_all.timer e2scrub_reap.service fstrim.timer systemd-networkd-wait-online.service \
	NetworkManager-wait-online.service sleep.target suspend.target hibernate.target hybrid-sleep.target
# The screen's session waits for this one, and this one for the network, which the screen does not need. "After" can
# not be taken back in a drop-in, so the whole unit is copied without it.
grep -q '^After=.*network\.target' /usr/lib/systemd/system/systemd-user-sessions.service
sed '/^After=/s/ *\bnetwork\.target//' /usr/lib/systemd/system/systemd-user-sessions.service >/etc/systemd/system/systemd-user-sessions.service
! grep -q '^After=.*network' /etc/systemd/system/systemd-user-sessions.service
# Never started by itself: aow-remote.service does, from the Service page.
dpkg -i /tmp/rustdesk.deb
rm -f /usr/lib/systemd/system/rustdesk.service /etc/systemd/system/multi-user.target.wants/rustdesk.service
ln -sf /usr/share/rustdesk/rustdesk /usr/bin/rustdesk
mkdir -p /root/.config
ln -s /data/rustdesk /root/.config/rustdesk
mkdir -p /etc/initramfs-tools/conf.d
printf 'MODULES=list\nBUSYBOX=y\nCOMPRESS=zstd\nCOMPRESSLEVEL=10\nRESUME=none\n' >/etc/initramfs-tools/conf.d/aow
# The boot script waits for its own disk; waiting for every other device costs time.
grep -q '^udevadm settle' /usr/share/initramfs-tools/scripts/init-top/udev
sed -i '/^udevadm settle/d' /usr/share/initramfs-tools/scripts/init-top/udev
update-initramfs -u -k all
S

echo "==> Checks"
in_root visudo -cq
# Whatever the stick can install to has to be found by the installed system, too.
in_root sh -c 'lsinitramfs /boot/initrd.img-*' >"$WORK/initrd.txt"
for m in ahci mmc_block nvme sd_mod sdhci-acpi sdhci-pci uas ufshcd-pci usb-storage vmd; do
	grep -q "/$m\.ko" "$WORK/initrd.txt" || { echo "the start has no driver $m"; exit 1; }
done
test "$(in_root /usr/lib/aow/aow-linkd --version)" = "aow-linkd $link"
in_root python3 -B -c 'import sys; sys.path.insert(0, "/usr/lib/aow"); import address, bios, buttons, canserial, common, helper, records, send, server, watch, dbus'
# Compiled here once, not on the tablet at every start. The root is read-only: nobody has to compare them with the source.
in_root python3 -m compileall -q --invalidation-mode unchecked-hash /usr/lib/aow
[ -z "$ASK" ] || in_root systemd-analyze verify --man=no aow-ask.socket aow-ask.service
if [ -n "$ASK" ]; then       # what the helper hears and speaks with is all there
	in_root ldd /usr/lib/aow/hear/parakeet-cli | tee "$WORK/hear.txt"
	if grep 'not found' "$WORK/hear.txt"; then exit 1; fi
	in_root sh -c 'cd /usr/lib/aow && python3 -B -c "import ctypes; from aoa import voice; voice.Runtime(voice.RUNTIME, 1); voice.Sounds(voice.ESPEAK, None, \"hu\")"'
fi
in_root systemd-analyze verify --man=no aow-boot.service aow-screen.service aow-readahead.service agopenweb.service aow-system.service \
	aow-kiosk.service aow-health.service aow-remote.service aow-watch.service aow-buttons.service aow-keep.service aow-keep.timer aow-send.service aow-send.timer aow-do@settings.service \
	aow-can@can0.service aow-link@can0.service aow-slcan@ttyACM0.service aow-canserial@ttyUSB0.service
missing=$(in_root sh -c 'find /opt/agopenweb -maxdepth 1 -name "*.so" -exec ldd {} + 2>/dev/null | grep "not found"' | sort -u || true)
[ -z "$missing" ] || printf 'note, libraries the program does not find:\n%s\n' "$missing"
in_root dpkg-query -W >"$OUT/packages-$VERSION.txt"
umount "$R/proc"; trap - EXIT

echo "==> Boot files"
efi=$R/usr/share/aow/efi; mkdir -p "$efi"
cp /usr/lib/shim/shimx64.efi.signed "$efi/shimx64.efi"
cp /usr/lib/shim/mmx64.efi.signed "$efi/mmx64.efi"
cp /usr/lib/grub/x86_64-efi-signed/grubx64.efi.signed "$efi/grubx64.efi"
# Older Atom tablets: a 64-bit processor behind 32-bit firmware. Not signed.
grub-mkimage -O i386-efi -p /EFI/debian -o "$efi/bootia32.efi" part_gpt part_msdos fat normal linux \
	loadenv test echo search search_label configfile efifwsetup efi_gop efi_uga all_video boot sleep minicmd reboot
# Machines without UEFI (bios.py puts it in front of the partitions).
cp /usr/lib/grub/i386-pc/boot.img "$efi/bios-boot.img"
grub-mkimage -O i386-pc -p '(,gpt1)/EFI/debian' -o "$efi/bios-core.img" biosdisk part_gpt part_msdos fat normal linux \
	loadenv test echo search search_label configfile all_video vbe boot sleep minicmd reboot
cp "$R"/boot/vmlinuz-* "$P/vmlinuz"
cp "$R"/boot/initrd.img-* "$P/initrd.img"
: >"$R/etc/machine-id"
mkdir -p "$R/var/log/journal" "$R/etc/NetworkManager/system-connections"

# Caches made in the image are up to date. Without these marks ldconfig and others run at every start.
touch -d "@$SOURCE_DATE_EPOCH" "$R/usr"
printf 'TIMESTAMP_NSEC=%s000000000\n' "$SOURCE_DATE_EPOCH" | tee "$R/etc/.updated" >"$R/var/.updated"
touch -d "@$SOURCE_DATE_EPOCH" "$R/etc/.updated" "$R/var/.updated"
ls -l "$P"

echo "==> Compressed system"
# Left out rather than removed: kernels (they are on the start partition), caches, logs, host keys.
mksquashfs "$R" "$P/rootfs.squashfs" -comp zstd -Xcompression-level 19 -b 256K -noappend -quiet -no-progress \
	-wildcards \
	-e 'boot/*' 'vmlinuz*' 'initrd.img*' 'proc/*' 'sys/*' 'dev/*' 'run/*' 'tmp/*' 'var/tmp/*' \
	'var/lib/apt/lists/*' 'var/cache/apt/*' 'var/log/*.log' 'var/log/apt' 'etc/ssh/ssh_host_*' \
	'etc/resolv.conf' 'var/lib/dbus/machine-id'
size=$(stat -c %s "$P/rootfs.squashfs")
[ "$size" -lt $((3072 * 1024 * 1024)) ] || { echo "rootfs too large for its slot: $size" >&2; exit 1; }

sign() { # directory, type, version, file...
	PROGRAM=${app_version:-unknown} python3 - "$@" <<'S'
import hashlib, json, os, sys
d, kind, version, *names = sys.argv[1:]
files = []
for n in names:
    with open(f"{d}/{n}", "rb") as f:
        files.append({"name": n, "size": os.path.getsize(f"{d}/{n}"), "sha256": hashlib.file_digest(f, "sha256").hexdigest()})
with open(f"{d}/manifest.json", "w") as f:
    json.dump({"type": kind, "version": version, "program": os.environ["PROGRAM"], "files": files}, f, indent=1)
S
	openssl pkeyutl -sign -inkey "$KEY" -rawin -in "$1/manifest.json" -out "$1/manifest.sig"
}
pack() { # directory, output, file...
	tar -C "$1" --format=gnu --owner=0 --group=0 --mtime="@$SOURCE_DATE_EPOCH" -cf "$2" manifest.json manifest.sig "${@:3}"
}

echo "==> Update files"
sign "$P" system "$VERSION" vmlinuz initrd.img rootfs.squashfs
pack "$P" "$OUT/agopenos-$VERSION.aowup" vmlinuz initrd.img rootfs.squashfs
mkdir -p "$WORK/app"
tar -C "$APP" --owner=0 --group=0 --sort=name --mtime="@$SOURCE_DATE_EPOCH" -cf - . | gzip -n >"$WORK/app/app.tar.gz"
sign "$WORK/app" app "$VERSION" app.tar.gz
pack "$WORK/app" "$OUT/agopenos-program-$VERSION.aowapp" app.tar.gz

echo "==> Stick image"
mib=$(($(du -sm "$P" | cut -f1) + 100))
stick=$WORK/stick.img fat=$WORK/fat.img
truncate -s ${mib}M "$fat"
mkfs.vfat -F 32 -n AGOPENOS "$fat" >/dev/null
mmd -i "$fat" ::/EFI ::/EFI/BOOT ::/EFI/debian ::/agopenos
mcopy -i "$fat" "$efi/shimx64.efi" ::/EFI/BOOT/BOOTX64.EFI
mcopy -i "$fat" "$efi/grubx64.efi" ::/EFI/BOOT/grubx64.efi
mcopy -i "$fat" "$efi/mmx64.efi" ::/EFI/BOOT/mmx64.efi
mcopy -i "$fat" "$efi/bootia32.efi" ::/EFI/BOOT/BOOTIA32.EFI
mcopy -i "$fat" build/grub-stick.cfg ::/EFI/debian/grub.cfg
mcopy -i "$fat" "$P"/* ::/agopenos/
truncate -s $((mib + 2))M "$stick"
sfdisk -q "$stick" <<S
label: gpt
start=1MiB, size=${mib}MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=AGOPENOS
S
dd if="$fat" of="$stick" bs=1M seek=1 conv=notrunc status=none
python3 -B rootfs/usr/lib/aow/bios.py "$stick" "$efi/bios-boot.img" "$efi/bios-core.img"
gzip -6 -n -c "$stick" >"$OUT/agopenos-$VERSION.img.gz"
(cd "$OUT" && sha256sum "agopenos-$VERSION.img.gz" "agopenos-$VERSION.aowup" "agopenos-program-$VERSION.aowapp" >SHA256SUMS)
ls -lh "$OUT"
echo "Scratch files are left in $WORK"
