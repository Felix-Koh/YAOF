"""Reject a defconfig or compiled kernel that silently drops required support."""
from pathlib import Path
import json
import sys

path = Path(sys.argv[1])
kernel = len(sys.argv) > 2 and sys.argv[2] == '--kernel'
values = dict(line.split('=', 1) for line in path.read_text().splitlines()
              if line.startswith('CONFIG_') and '=' in line)
required = (
    ['BPF', 'BPF_SYSCALL', 'BPF_JIT', 'BPF_EVENTS', 'DEBUG_INFO_BTF',
     'FUNCTION_TRACER', 'DYNAMIC_FTRACE', 'DYNAMIC_FTRACE_WITH_REGS',
     'FTRACE_MCOUNT_RECORD', 'BPF_TRAMPOLINE', 'NET_NS', 'IKCONFIG_PROC']
    if kernel else
    ['TARGET_x86_64', 'KERNEL_FUNCTION_TRACER', 'KERNEL_DYNAMIC_FTRACE',
     'KERNEL_DEBUG_INFO_BTF', 'KERNEL_BPF_EVENTS', 'PACKAGE_honk',
     'PACKAGE_luci-app-honk', 'PACKAGE_vmlinux-btf-builtin',
     'PACKAGE_kmod-igc', 'PACKAGE_kmod-veth', 'PACKAGE_kmod-nft-queue',
     'PACKAGE_kmod-nfnetlink-queue', 'PACKAGE_luci-app-samba4',
     'PACKAGE_node-homebridge', 'PACKAGE_luci-theme-aurora', 'PACKAGE_bpftool-full']
)
missing = [name for name in required if values.get('CONFIG_' + name) != 'y']
report = {'file': str(path), 'kind': 'kernel' if kernel else 'buildroot',
          'required': required, 'missing': missing, 'passed': not missing}
print(json.dumps(report, indent=2))
if missing:
    raise SystemExit('Missing required options: ' + ', '.join(missing))
