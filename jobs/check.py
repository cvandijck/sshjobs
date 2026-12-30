# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "torch"]
# ///
"""Check that the host receives files, uses its GPU if it has one, and sends results back."""

import platform
from pathlib import Path

import torch

if torch.backends.mps.is_available():
    device = 'mps'
elif torch.cuda.is_available():
    device = 'cuda'
else:
    device = 'cpu'
x = torch.rand(2000, 2000, device=device)
total = (x @ x).sum().item()

received = sorted(str(p) for p in Path('in').rglob('*') if p.is_file())
report = '\n'.join(
    [
        f'computer: {platform.node()} ({platform.machine()})',
        f'device: {device}',
        f'matrix test: {total:.3g}',
        f'files received: {received}',
    ]
)
print(report)
Path('out/report.txt').write_text(report + '\n')
