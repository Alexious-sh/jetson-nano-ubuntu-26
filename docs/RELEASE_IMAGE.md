# The ready-made image

Status, 2026-12-01: built from the reference card's backup on an x86 PC
(10 to 11 minutes a build) and tested on the project's Nano. Written to a
blank 32 GB card, it grew to the card, asked its questions on the HDMI
screen, connected to Wi-Fi through a USB adapter, downloaded NVIDIA's
packages (83, 3.6 GiB), built and checked the GPU stack with every check
passing (1 h 40 min) and restarted into the desktop. Not yet tested: the
headless start over SSH, Ethernet, and any Nano but the project's.

The first real builds and starts found four faults. All four are fixed;
the first three were tested again on the Nano, the fourth on the PC only
(its test serves a download that stops halfway):

- A build started from a terminal stopped for hours in step 5: apt-get,
  under emulation, was suspended reading the terminal. Every command the
  converter runs now reads `/dev/null`.
- The audit found the builder's home folder in both device trees: NVIDIA's
  device tree source records its own path (`nvidia,dtsfilename`).
  `build-jp5-kernel.sh` now maps the paths to relative ones and fails if
  any output names the build folder.
- The first start's questions went to the serial console, not the HDMI
  screen. `nano26-setup.service` now sends them to the screen.
- One stalled read failed the 3.6 GiB download, and a retry started it
  over. Each download now tries again (6 times, resuming where the server
  allows), and a retry keeps the packages already downloaded and checked.

How to use it: [README.md](../README.md#the-ready-made-image).

The converter ([CONVERTER.md](CONVERTER.md)) turns someone's own JetPack
4.6.6 card into this system. A release image skips that: the person writes
one image to a card with balenaEtcher and starts the Nano. It is built by the
same code, `nano26-convert --release-image`, on a PC.

## What the image holds, and what it does not

NVIDIA's licences, as read on 2026-10-20 (not legal advice),
let the driver package's files be redistributed unmodified with the licence
attached, but CUDA's and TensorRT's only as listed runtime parts inside an
application, with tools such as nvcc for internal use. So the GPU stack is
not in the image: each Nano downloads it from NVIDIA after its owner accepts
NVIDIA's terms, and builds it there, as the converter's stage 2 does.

| Part | In the image | Why |
| --- | --- | --- |
| Ubuntu 26.04: systemd 259, NetworkManager, OpenSSH, Xfce, Unity, LightDM, GCC 11 | Yes, installed | Ubuntu's packages, unmodified |
| The 5.10 kernel, its modules and device tree | Yes | GPL, this repository's patches; its release must be public with its source |
| The 13 boot partitions (R32.7.6 boot loader and firmware) | Yes, byte for byte | NVIDIA's driver package files, unmodified, with NVIDIA's licence on the card and beside the image |
| NVIDIA's public apt key | Yes | For stage 2's downloads |
| Stage 2, its repository files, nano26-setup | Yes | This repository's |
| CUDA 11.4 and 12.6, cuDNN, TensorRT, the JetPack 5 driver set, the nano-l4t packages | No | Downloaded from NVIDIA by stage 2 on the person's Nano |
| Accounts, passwords, SSH keys, network profiles, machine ID | No | Made on the first start |

A modified Ubuntu has to drop Ubuntu's trademarks or have Canonical's
approval. The image is named nano26 and called
"based on Ubuntu 26.04"; its boot menu and hostname say nano26. Ubuntu's
wallpaper, used by LightDM's greeter and Unity, is an open question.

## Building it (on a PC)

Inputs:

- A JetPack 4.6.6 card image: a full backup of a card made with
  [BACKUP.md](BACKUP.md)'s tools right after NVIDIA's R32.7.6 apt update
  (the project uses its own reference card's, from 2026-10-11). Its 13 boot partitions are copied; from its
  APP, mounted read-only, the converter reads `/etc/nv_tegra_release` and
  dpkg's status (the L4T check), JetPack 4's USB 3 firmware, NVIDIA's apt key
  and the boot loader package's licence. Nothing else of it is copied, so its
  accounts and Wi-Fi never reach the image.
- A kernel built by the current `scripts/host/build-jp5-kernel.sh`,
  which sets `KBUILD_BUILD_USER=nano26`, `KBUILD_BUILD_HOST=build` and
  `TZ=UTC`. The converter refuses a kernel whose banner names another
  builder (build #35's names the PC it was built on).
- A words file for the audit (`--audit-strings`): names, places, the
  hostnames and Wi-Fi network names the image must not hold, one a line.
  It stays outside the repository, which is public.
- Root, `sfdisk`, `debugfs`, `losetup`, `xz`, about 40 GB free (estimate),
  Ubuntu's servers, and on an x86 PC QEMU's arm64 emulator registered with
  binfmt_misc (with the `F` flag): Ubuntu's packages are installed in an
  arm64 chroot. On Ubuntu 26.04 the package is `qemu-user-binfmt`
  (`qemu-user-static` on older releases);
  `cat /proc/sys/fs/binfmt_misc/qemu-aarch64` shows `enabled` and its flags.

```bash
sudo ./scripts/jetson/convert/nano26-convert --release-image OUT/nano26-2026.12.img \
  --source-disk BACKUP_DIRECTORY/card.img --kernel KERNEL_OUT \
  --audit-strings ~/nano26-audit-words.txt --xz --dry-run
# then the same without --dry-run; it asks for the image's name to go ahead
```

Its steps, each in the record (`/var/log/nano26-convert/<stamp>`):

1. The image's GPT: the 13 boot partitions copied from the card image and
   read back, APP formatted with the card's ext4 features.
2. Ubuntu Base 26.04.1, checked against its pinned SHA-256.
3. Ubuntu's packages downloaded in the chroot: the converter's boot set and
   stage 2's (desktops, GCC 11, the GPU stack's Ubuntu dependencies).
4. The kernel and boot entries, stage 2 with its repository files and
   `nano26-convert` itself (stage 2 downloads NVIDIA's packages with its
   code), `nano26-setup` and its unit, `nano26-gpu-setup`, NVIDIA's key and
   licence, the hostname nano26 and `release=1` in `/var/lib/nano26/settings`.
5. `nano26-first-boot` run in the chroot: it installs the packages, creates
   no account, leaves the machine ID empty, enables `nano26-setup.service`,
   masks `systemd-firstboot.service` and switches to the everyday boot entry.
6. Cleaned: machine ID emptied; SSH host keys, ssl-cert's snakeoil key,
   systemd's random seed, logs, apt's cache and lists, `/tmp`, crash dumps
   and root's files beyond `.bashrc` and `.profile` removed. Then the audit,
   which fails the build on any: an account from uid 1000, a password hash,
   anything in `/home`, a network or VPN profile, a host key, a machine ID,
   NVIDIA's copy or any `.deb`, a private key under `/etc`, `/root`, `/home`,
   `/var`, `/boot`, `/usr/local` or `/usr/lib/nano26`, or a word from the
   words file anywhere in APP (contents and file names). Its report goes
   beside the image without the words.
7. APP cut to its contents, the GPT written again, and beside the image:
   `.sha256`, `.manifest.txt` (each package, version and source package, for
   the GPL source offer), `.nvidia-licence.txt`, `.audit.txt`, with `--xz`
   the compressed image, and `SHA256SUMS` of them all.

## The person's first start

They need an original Jetson Nano 4GB developer kit on the B01 carrier, a
card of 32 GB or more, and the board's boot firmware (QSPI) from JetPack
4.6.x. A Nano that last ran an older JetPack may not start this card: they
write NVIDIA's JetPack 4.6.1 image once, start it and run NVIDIA's apt
update, which updates the firmware. This project never writes QSPI.

Then, with an HDMI screen, a keyboard and Ethernet or Wi-Fi:

1. `nano26-setup.service`, before the login prompt, on the screen: APP grown
   to the card's end, new SSH host keys, then questions: account and
   password, hostname, time zone, a Wi-Fi network, and NVIDIA's terms with
   their link.
2. If they accept, stage 2 starts as that account: its first step,
   `nvidia-download`, waits for the network time, then runs
   `nano26-convert --fetch-nvidia-mirror /`, which downloads NVIDIA's
   packages into `/var/lib/nano26/mirror` with the converter's checks
   (signed indexes, NVIDIA's key checked against fetch-r35-cuda.py's
   fingerprint, each package against its index and the repository's pins).
   Then the converter's stage 2 steps, and a restart into the desktop:
   1 h 40 min in all on the project's Nano over Wi-Fi (2026-12-01), the
   download included. A download that stalls is tried again; a step that
   still fails is named on the screen, and
   `sudo systemctl start nano26-stage2` (or a restart) carries on from it,
   keeping what was downloaded.
3. If they skip the terms, the card stays at the text login with SSH, and
   `sudo nano26-gpu-setup` does step 2 later.

With no answer to the first question for 5 minutes (a Nano with no
keyboard), it starts headless: the account `nano` with the password `nano`,
expired so the first login (SSH works) must change it, and the GPU stack
left for `sudo nano26-gpu-setup`.

## Hosting

GitHub Releases on the public repository take files up to 2 GiB each. The
image built on 2026-12-01 (803 Ubuntu packages and the real kernel) was cut
to 2.8 GiB, and xz compressed it to 385 MiB. Beside it go `SHA256SUMS`, the
manifest, NVIDIA's licence for the boot partitions and the audit report.

## Testing

On the PC: `tests/convert/test_nano26_convert.py` runs `--release-image`'s
checks and plan (the builder in the kernel's banner, NVIDIA's licence, the
words file), `--fetch-nvidia-mirror` against the stand-ins for NVIDIA's
servers (and again after an interrupted run; another key refused), and the
audit on a clean tree and on one with each kind of personal data planted.
`tests/convert/test_release_image.py` (root) builds a release image from the
stand-in JetPack card with Ubuntu's real packages under emulation, checks
its table, boot partitions, outputs and what APP holds and does not, grows
it as a 32 GB card and runs `nano26-setup` in its chroot, headless and then
answered, and stage 2's first step without network. That is the logic only.

On the Nano (2026-12-01), from the reference card's backup: a 32 GB card
written with balenaEtcher, the setup answered on the screen, stage 2 to the
desktop with every check in `/var/log/nano26/report.txt` passing; then,
after the fixes above, the questions seen on the screen. Still to do: the
download retry on the Nano, and once headless over SSH.
