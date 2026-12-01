"""Boot a copy of the final UEFI image and verify real hooks, not mock eBPF."""
import gzip
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import time

output = Path(sys.argv[1]).resolve()
image, = (output / 'images').glob('*squashfs-combined-efi.img.gz')
disk = output.parent / 'dsfwrt-boot-test.img'
with gzip.open(image, 'rb') as src, disk.open('wb') as dst:
    shutil.copyfileobj(src, dst)
ovmf = Path('/usr/share/OVMF')
vars_disk = output.parent / 'dsfwrt-OVMF_VARS.fd'
shutil.copyfile(ovmf / 'OVMF_VARS_4M.fd', vars_disk)
accel = 'kvm' if os.access('/dev/kvm', os.R_OK | os.W_OK) else 'tcg'
command = [
    'qemu-system-x86_64', '-machine', f'pc,accel={accel}',
    '-m', '2048', '-smp', '2', '-cpu', 'host' if accel == 'kvm' else 'max',
    '-nographic', '-monitor', 'none', '-no-reboot', '-snapshot',
    '-drive', f'file={disk},format=raw,if=virtio',
    '-drive', f'if=pflash,format=raw,readonly=on,file={ovmf / "OVMF_CODE_4M.fd"}',
    '-drive', f'if=pflash,format=raw,file={vars_disk}',
    '-netdev', 'user,id=wan,restrict=on', '-device', 'e1000e,netdev=wan',
    '-netdev', 'hubport,id=lan,hubid=0', '-device', 'e1000e,netdev=lan',
]
commands = [
    'for n in $(seq 1 90); do /etc/init.d/uhttpd running && /etc/init.d/dnsmasq running && break; sleep 1; done',
    'echo DSFWRT_CHECK_START',
    'test -d /sys/firmware/efi && echo UEFI_OK',
    'test "$(uci -q get network.lan.ipaddr)" = 192.168.8.1 && echo ADDRESS_OK',
    'zcat /proc/config.gz | grep -E "CONFIG_(FUNCTION_TRACER|DYNAMIC_FTRACE|BPF_TRAMPOLINE|DEBUG_INFO_BTF)="',
    'dsfwrt-check && echo BASE_HEALTH_OK',
    "{ printf 'GET /cgi-bin/luci/admin/status/overview HTTP/1.0\\r\\nHost: 192.168.8.1\\r\\n\\r\\n'; sleep 10; } | nc 192.168.8.1 80 > /tmp/luci-test",
    'grep -q luci_username /tmp/luci-test && grep -q luci_password /tmp/luci-test && echo LUCI_HTTP_OK',
    'nslookup localhost 127.0.0.1 >/dev/null 2>&1 && echo DNS_QUERY_OK',
    "bpftool feature probe kernel > /tmp/bpf-features; grep -q 'program_type tracing is available' /tmp/bpf-features && echo BPF_TRACING_OK",
    "uci set honk.config.enabled=1; uci commit honk; /etc/init.d/honk start",
    'sleep 30',
    '/etc/init.d/honk running && echo HONK_RUNNING_OK',
    "bpftool prog show > /tmp/bpf-programs; cat /tmp/bpf-programs",
    "awk '/^[0-9]+: tracing/ && /name honk_udp/ {n++} END {exit !(n>=5)}' /tmp/bpf-programs && echo HONK_UDP_HOOKS_OK",
    "logread > /tmp/honk-test-log; ! grep -E 'UDP receive trace unavailable|kernel UDP trace attach unavailable|attach honk_udp.*busy' /tmp/honk-test-log && echo NO_TRACE_ERROR_OK",
    "{ printf 'GET /ui/ HTTP/1.0\\r\\nHost: 192.168.8.1:9527\\r\\n\\r\\n'; sleep 3; } | nc 192.168.8.1 9527 > /tmp/doona-test",
    'grep -q "HTTP/1.[01] 200" /tmp/doona-test && echo DOONA_HTTP_OK',
    'dsfwrt-check && echo HONK_HEALTH_OK',
    'tail -80 /tmp/honk-test-log',
    'echo DSFWRT_CHECK_DONE',
]
assert all(len(c) < 400 for c in commands)
proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
data = bytearray()
sent = False
deadline = time.monotonic() + 480
try:
    while time.monotonic() < deadline and proc.poll() is None:
        if select.select([proc.stdout], [], [], 1)[0]:
            data.extend(os.read(proc.stdout.fileno(), 65536))
        if not sent and b'Please press Enter to activate this console' in data:
            proc.stdin.write(b'\n')
            proc.stdin.flush()
            time.sleep(5)
            proc.stdin.write(('\n'.join(commands) + '\n').encode())
            proc.stdin.flush()
            sent = True
        if re.search(rb'\r?\nDSFWRT_CHECK_DONE\r?\n', data):
            break
finally:
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    (output / 'boot-uefi-serial.log').write_bytes(data)
    disk.unlink(missing_ok=True)
    vars_disk.unlink(missing_ok=True)
text = data.decode(errors='replace')
keys = ['UEFI_OK', 'ADDRESS_OK', 'BASE_HEALTH_OK', 'LUCI_HTTP_OK', 'DNS_QUERY_OK',
        'BPF_TRACING_OK', 'HONK_RUNNING_OK', 'HONK_UDP_HOOKS_OK', 'NO_TRACE_ERROR_OK',
        'DOONA_HTTP_OK', 'HONK_HEALTH_OK', 'DSFWRT_CHECK_DONE']
checks = {key: bool(re.search(r'\n' + key + r'\r?\n', text)) for key in keys}
report = {'passed': all(checks.values()), 'image': image.name, 'acceleration': accel,
          'checks': checks, 'physical_n150_tested': False,
          'method': 'UEFI boot of final squashfs image; real Honk, native UI and at least five tracing programs; isolated LAN and restricted WAN'}
(output / 'boot-validation.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
if not report['passed']:
    print(text[-24000:])
    raise SystemExit('UEFI/Honk runtime verification failed; inspect serial log')
