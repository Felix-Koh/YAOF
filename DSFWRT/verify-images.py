"""Check complete images, checksums and selected installed applications."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

output = Path(sys.argv[1])
images = sorted((output / 'images').glob('*combined*.img.gz'))
assert len(images) == 4, f'Expected BIOS/UEFI squashfs/ext4 images, got {images}'
result = []
for image in images:
    digest = hashlib.sha256()
    with image.open('rb') as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            digest.update(chunk)
    total = 0
    first = b''
    with gzip.open(image, 'rb') as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            if not first:
                first = chunk
            total += len(chunk)
    assert first[510:512] == b'\x55\xaa', f'Invalid disk boot signature: {image}'
    assert total >= 1024 * 1024 * 1024, f'Truncated rootfs disk: {image}'
    result.append({'name': image.name, 'sha256': digest.hexdigest(),
                   'compressed_bytes': image.stat().st_size, 'disk_bytes': total})
manifest = '\n'.join(p.read_text() for p in (output / 'images').glob('*.manifest'))
required = ['honk', 'luci-app-honk', 'kmod-igc', 'kmod-sched-bpf',
            'kmod-nfnetlink-queue', 'kmod-nft-queue', 'bpftool-full',
            'luci-app-samba4', 'node-homebridge', 'luci-theme-aurora',
            'luci-app-aurora-config', 'luci-app-ddns-go', 'luci-app-homeproxy']
installed = {line.split()[0] for line in manifest.splitlines() if line.strip()}
assert set(required) <= installed, f'Missing packages: {set(required) - installed}'
(output / 'SHA256SUMS').write_text(''.join(f"{r['sha256']}  images/{r['name']}\n" for r in result))
(output / 'image-validation.json').write_text(json.dumps(
    {'passed': True, 'images': result, 'required_packages': required}, indent=2) + '\n')
print(json.dumps(result, indent=2))
