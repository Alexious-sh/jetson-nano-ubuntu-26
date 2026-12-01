#!/usr/bin/env python3
"""Host test: nano26-convert --release-image builds a release image, and a
release card's first start (nano26-setup) runs in a chroot of it
(docs/RELEASE_IMAGE.md). Run on a PC, no Nano.

Usage: sudo python3 tests/convert/test_release_image.py [--keep] [--no-xz]

Needs what test_convert_image.py needs (root, the network to Ubuntu's
servers, sfdisk, mke2fs, debugfs, losetup, unshare, and on a PC that is not
arm64, qemu-user-static registered with binfmt_misc), xz, and about 25 GB of
disk (estimate). The source is that test's stand-in JetPack 4.6.6 card and
tree; the kernel is test_nano26_convert.py's stand-in, its banner naming
the release builder. The converter builds the image: Ubuntu's packages
installed under emulation by nano26-first-boot, which takes long; the test
checks its table, boot partitions, cut and outputs (SHA256SUMS, manifest,
NVIDIA's licence, audit, xz), and in APP what a release image holds and what
it must not: no account, password, host key, machine ID, network profile,
NVIDIA package or package cache, with nano26-setup enabled and stage 2 not.
Then it grows the image as a card and runs nano26-setup in a chroot twice:
headless (no answer: the account nano with an expired password, the GPU
stack left for later), then answered (an account, its password, hostname,
time zone, NVIDIA's terms accepted: stage 2 enabled as that account), and
checks that the log leaves out the password; last, stage 2 in the chroot,
with no network, must stop at its first step, NVIDIA's download. This shows
the logic only: under emulation on the PC's kernel, not the Nano's 5.10.
The last line is NANO26_RELEASE_TEST=PASS or FAIL.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_convert_image as image_test  # noqa: E402
import test_nano26_convert as fixture  # noqa: E402

TOOL = fixture.TOOL
check, sh, read, failures = image_test.check, image_test.sh, image_test.read, image_test.failures
SETUP = os.path.join(os.path.dirname(TOOL), 'nano26-setup')
WORDS = ['StandInWifi', 'nano-test', 'notarealhash']   # from the stand-in JetPack 4 tree


def sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


class Chroot:
    """The image's APP mounted, with /proc, /sys, /dev and an empty /run (no DNS)."""
    def __init__(self, tmp, image, app):
        self.loop = sh('losetup', '--find', '--show', '--offset', str(app['start'] * 512), '--sizelimit',
                       str(app['size'] * 512), image).stdout.strip()
        self.mnt = os.path.join(tmp, 'app')
        os.makedirs(self.mnt, exist_ok=True)
        sh('mount', '-t', 'ext4', self.loop, self.mnt)
        self.mounts = []
        for args in (('-t', 'proc', 'proc', 'proc'), ('--rbind', '/sys', 'sys'), ('--rbind', '/dev', 'dev'),
                     ('-t', 'tmpfs', '-o', 'mode=0755', 'tmpfs', 'run')):
            target = self.a(args[-1])
            sh('mount', *(args[:-1] + (target,)))
            self.mounts.append(target)

    def a(self, p):
        return os.path.join(self.mnt, p)

    def run(self, *cmd, stdin='', env=()):
        base = ['PATH=/usr/sbin:/usr/bin:/sbin:/bin', 'HOME=/root', 'TERM=dumb'] + list(env)
        return sh('chroot', self.mnt, '/usr/bin/env', '-i', *base, *cmd, input=stdin)

    def out(self, *cmd):
        return self.run(*cmd).stdout.strip()

    def close(self):
        for m in reversed(self.mounts):
            if sh('umount', '--recursive', m).returncode:
                sh('umount', '--recursive', '--lazy', m)
        sh('umount', self.mnt)
        sh('losetup', '--detach', self.loop)


def check_outputs(tmp, source, image, out, xz):
    mod = fixture.load_tool()
    with open(source, 'rb') as f:
        sinfo, sparts = mod.read_gpt(f)
    with open(image, 'rb') as f:
        info, parts = mod.read_gpt(f)
    check('14 partitions', sorted(parts) == list(range(1, 15)), sorted(parts))
    with open(source, 'rb') as s, open(image, 'rb') as t:
        equal = all(parts[n] == sparts[n] for n in range(2, 15))
        for n in range(2, 15):
            s.seek(sparts[n]['start'] * 512)
            t.seek(parts[n]['start'] * 512)
            equal = equal and s.read(sparts[n]['size'] * 512) == t.read(sparts[n]['size'] * 512)
    check('boot partitions copied', equal)
    size = os.path.getsize(image)
    print('    image cut to %s' % fixture.human_bytes(size))
    check('image cut after APP, backup GPT last', info['backup'] == size // 512 - 1 == info['last'] + 33, info)
    verify = sh('sfdisk', '--verify', image)
    check('table verifies', verify.returncode == 0 and 'No errors detected' in verify.stdout, verify.stdout)
    folder = os.path.dirname(image)
    names = ['release.img', 'release.manifest.txt', 'release.nvidia-licence.txt', 'release.audit.txt']
    names += ['release.img.xz'] if xz else []
    sums = read(os.path.join(folder, 'SHA256SUMS'))
    check('SHA256SUMS lists the outputs', [line.split('  ')[1] for line in sums.splitlines()] == names, sums)
    check('SHA256SUMS matches', all(sha256(os.path.join(folder, line.split('  ')[1])) == line.split('  ')[0]
                                    for line in sums.splitlines()))
    check('outputs readable by anyone', all(os.stat(os.path.join(folder, n)).st_mode & 0o777 == 0o644
                                            for n in names + ['SHA256SUMS']))
    manifest = read(os.path.join(folder, 'release.manifest.txt')).splitlines()
    check('manifest: package, version, source', any(line.startswith('systemd\t259') for line in manifest)
          and all(len(line.split('\t')) == 4 for line in manifest), len(manifest))
    check('NVIDIA licence beside it', read(os.path.join(folder, 'release.nvidia-licence.txt')) == 'stand-in licence\n')
    audit = read(os.path.join(folder, 'release.audit.txt'))
    check('audit passed', audit.endswith('RELEASE_AUDIT=PASS\n') and 'StandInWifi' not in audit, audit)
    if xz:
        unpacked = sh('sh', '-c', 'xz -dc "$1" | sha256sum', 'sh', image + '.xz').stdout.split()[0]
        check('xz holds the image', unpacked == sha256(image))
        print('    compressed: %s' % fixture.human_bytes(os.path.getsize(image + '.xz')))
    check('release message', 'STEP 7/7 the image cut to its contents' in out and 'NANO26_RELEASE=DONE' in out)
    for word in WORDS:
        check('output leaves out %s' % word, word not in out)
    return parts[1]


def check_app(c, kernel):
    a = c.a
    check('Ubuntu 26.04', 'VERSION_ID="26.04"' in read(a('etc/os-release')))
    check('systemd 259 installed', c.out('dpkg-query', '-W', '-f', '${Version}', 'systemd').startswith('259'))
    check('dpkg audit clean', c.out('dpkg', '--audit') == '')
    installed = c.out('dpkg-query', '-W', '-f', '${Package}\\n', 'lightdm', 'unity-session', 'g++-11', 'gpg',
                      'gstreamer1.0-tools', 'mesa-utils').split()
    check('desktops and tools installed', len(installed) == 6, installed)
    people = [line.split(':')[0] for line in read(a('etc/passwd')).splitlines()
              if 1000 <= int(line.split(':')[2]) < 60000]
    check('no account', people == [], people)
    check('no password', not any(line.split(':')[1].startswith('$') for line in read(a('etc/shadow')).splitlines()))
    check('no home', os.listdir(a('home')) == [])
    check('machine ID empty', os.path.getsize(a('etc/machine-id')) == 0)
    check('no SSH host key', not [n for n in os.listdir(a('etc/ssh')) if n.startswith('ssh_host_')])
    check('no network profile', os.listdir(a('etc/NetworkManager/system-connections')) == []
          if os.path.isdir(a('etc/NetworkManager/system-connections')) else True)
    check('no package cache or lists', not [n for n in os.listdir(a('var/cache/apt/archives'))
                                            if n.endswith('.deb')] and
          [n for n in os.listdir(a('var/lib/apt/lists')) if os.path.isfile(a('var/lib/apt/lists/' + n))] == [])
    check('no NVIDIA copy', not os.path.exists(a('var/lib/nano26/mirror')))
    check('no staged identity or firmware', not os.path.exists(a('var/lib/nano26/identity'))
          and not os.path.exists(a('var/lib/nano26/firmware')))
    check('no logs', not [f for t, d, fs in os.walk(a('var/log')) for f in fs])
    check('hostname nano26', read(a('etc/hostname')) == 'nano26\n')
    check('settings', read(a('var/lib/nano26/settings')) == 'release=1\nzone=Etc/UTC\nowner=\ncard-min=30000000000\n',
          read(a('var/lib/nano26/settings')))
    conf = read(a('boot/extlinux/extlinux.conf'))
    check('everyday boot entry', 'DEFAULT u26' in conf and 'init=' not in conf)
    check('kernel Image', read(a('boot/jp5/Image'), 'rb') == read(os.path.join(kernel, 'Image'), 'rb'))
    enabled = c.out('systemctl', 'is-enabled', 'nano26-setup.service', 'nano26-stage2.service',
                    'systemd-firstboot.service', 'NetworkManager.service', 'ssh.socket').split()
    check('setup enabled, stage 2 not, firstboot masked', enabled == ['enabled', 'disabled', 'masked', 'enabled',
                                                                     'enabled'], enabled)
    check('setup script', read(a('usr/lib/nano26/setup')) == read(SETUP)
          and os.stat(a('usr/lib/nano26/setup')).st_mode & 0o777 == 0o755)
    check('gpu setup command', os.stat(a('usr/sbin/nano26-gpu-setup')).st_mode & 0o777 == 0o755)
    unit = c.run('systemd-analyze', 'verify', '--man=no', '/etc/systemd/system/nano26-setup.service')
    check('setup unit verifies', 'nano26-setup.service' not in unit.stdout, unit.stdout)
    mod = fixture.load_tool()
    repo = sh('sh', '-c', 'cd "$1" && sha256sum -c --quiet SHA256SUMS && wc -l < SHA256SUMS', 'sh',
              a('usr/lib/nano26/repo'))
    check('stage 2 repository files with the converter', repo.returncode == 0 and repo.stdout.strip()
          == str(len(mod.REPO_FILES) + len(mod.RELEASE_REPO_FILES))
          and os.path.isfile(a('usr/lib/nano26/repo/scripts/jetson/convert/nano26-convert')), repo.stdout)
    check('NVIDIA key for stage 2', read(a(mod.RELEASE_KEY), 'rb')
          == read(os.path.join(image_test_root, fixture.KEY.lstrip('/')), 'rb'))
    check('NVIDIA licence in the image', read(a(mod.RELEASE_LICENCE)) == 'stand-in licence\n')
    check('multi-user target', os.readlink(a('etc/systemd/system/default.target')).endswith('multi-user.target'))


def first_start(tmp, image, app):
    c = Chroot(tmp, image, app)
    a = c.a
    try:
        p = c.run('/usr/lib/nano26/setup', env=['NANO26_SETUP_WAIT=1'])
        print('    ' + p.stdout.strip().replace('\n', '\n    '))
        check('headless start finished', p.returncode == 0 and 'NANO26_SETUP=DONE' in p.stdout, p.returncode)
        check('host keys made', len([n for n in os.listdir(a('etc/ssh')) if n.startswith('ssh_host_')
                                     and n.endswith('_key')]) >= 2)
        shadow = c.out('getent', 'shadow', 'nano').split(':')
        check('account nano, password expired', len(shadow) > 2 and shadow[1].startswith('$') and shadow[2] == '0',
              shadow[:3])
        check('nano in sudo and video', {'sudo', 'video', 'render'} <= set(c.out('id', '-nG', 'nano').split()))
        settings = read(a('var/lib/nano26/settings'))
        check('owner nano, terms not accepted', 'owner=nano\n' in settings and 'nvidia-terms' not in settings,
              settings)
        check('stage 2 left for later', c.out('systemctl', 'is-enabled', 'nano26-stage2.service') == 'disabled'
              and 'nano26-gpu-setup' in read(a('etc/motd.d/nano26-gpu-setup')))

        os.unlink(a('var/lib/nano26/setup.done'))
        answers = 'ada\nstand-in secret\nstand-in secret\nnano-ada\nEurope/Paris\n\nyes\n'
        p = c.run('/usr/lib/nano26/setup', stdin=answers, env=['NANO26_SETUP_WAIT=30'])
        print('    ' + p.stdout.strip().replace('\n', '\n    '))
        check('answered start finished', p.returncode == 0 and 'NANO26_SETUP=DONE' in p.stdout, p.returncode)
        shadow = c.out('getent', 'shadow', 'ada').split(':')
        check('account ada with a password', len(shadow) > 1 and shadow[1].startswith('$'))
        check('ada in sudo, video and render', {'sudo', 'video', 'render', 'adm'} <= set(c.out('id', '-nG', 'ada').split()))
        check('hostname', read(a('etc/hostname')) == 'nano-ada\n' and '127.0.1.1 nano-ada' in read(a('etc/hosts')))
        check('time zone', os.readlink(a('etc/localtime')) == '/usr/share/zoneinfo/Europe/Paris'
              and read(a('etc/timezone')) == 'Europe/Paris\n')
        settings = read(a('var/lib/nano26/settings'))
        check('owner ada, terms accepted', 'owner=ada\n' in settings and 'nvidia-terms=accepted by ada ' in settings
              and settings.count('owner=') == 1, settings)
        check('stage 2 enabled', c.out('systemctl', 'is-enabled', 'nano26-stage2.service') == 'enabled')
        log = read(a('var/log/nano26/setup.log'))
        check('setup log leaves out the password', 'stand-in secret' not in log and 'chpasswd (ada)' in log)

        p = c.run('/usr/lib/nano26/stage2')
        print('    ' + p.stdout.strip().replace('\n', '\n    '))
        report = read(a('var/log/nano26/report.txt')) if os.path.exists(a('var/log/nano26/report.txt')) else ''
        check('stage 2 starts with NVIDIA\'s download', p.returncode == 1 and 'nvidia-download: downloading' in p.stdout
              and 'FAILED: nvidia-download' in p.stdout and 'owner ada' in report, report)
    finally:
        c.close()


image_test_root = None


def main():
    global image_test_root
    if os.geteuid() != 0:
        raise SystemExit('run as root: the test uses loop devices, mounts and a chroot')
    if os.environ.get('NANO26_TEST_NS') != '1':
        os.environ['NANO26_TEST_NS'] = '1'
        os.execvp('unshare', ['unshare', '--mount', '--propagation', 'private', sys.executable,
                              os.path.abspath(__file__)] + sys.argv[1:])
    keep = '--keep' in sys.argv
    xz = '--no-xz' not in sys.argv
    tmp = tempfile.mkdtemp(prefix='nano26-release-')
    try:
        os.makedirs(os.path.join(tmp, 'home'))
        source = image_test.make_source(tmp)
        root = image_test.make_root(tmp)
        image_test_root = root
        fixture.make_stand_ins(tmp, root)
        mod = fixture.load_tool()
        kernel = os.path.join(tmp, 'kernel')
        fixture.make_kernel(kernel, builder=mod.RELEASE_KERNEL_BUILDER)
        fixture.write(tmp, 'licence.txt', 'stand-in licence\n')
        fixture.write(tmp, 'words.txt', ''.join(w + '\n' for w in WORDS))
        out_dir = os.path.join(tmp, 'out')
        os.makedirs(out_dir)
        image = os.path.join(out_dir, 'release.img')
        print('building the release image (downloads from Ubuntu, installs under emulation: a long while)',
              flush=True)
        env = dict(os.environ, HOME=os.path.join(tmp, 'home'))
        for key in ('NANO26_NS', 'SUDO_USER', 'SUDO_UID', 'SUDO_GID'):
            env.pop(key, None)
        cmd = [sys.executable, TOOL, '--root', root, '--source-disk', source, '--release-image', image,
               '--kernel', kernel, '--nvidia-licence', os.path.join(tmp, 'licence.txt'),
               '--audit-strings', os.path.join(tmp, 'words.txt'), '--skip-network-check', '--confirm',
               'release.img', '--nvidia-test-plan', fixture.PLAN] + (['--xz'] if xz else [])
        p = sh(*cmd, env=env)
        print('    ' + p.stdout.strip().replace('\n', '\n    '))
        if not check('release image built', p.returncode == 0 and 'NANO26_RELEASE=DONE' in p.stdout, p.returncode):
            return 1
        app = check_outputs(tmp, source, image, p.stdout, xz)
        c = Chroot(tmp, image, app)
        try:
            check_app(c, kernel)
        finally:
            c.close()
        app = image_test.grow_like_a_card(image, app)
        first_start(tmp, image, app)
    finally:
        if keep:
            print('kept: ' + tmp)
        else:
            shutil.rmtree(tmp)
    print('NANO26_RELEASE_TEST=%s%s' % ('FAIL ' if failures else 'PASS', ', '.join(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
