import statistics
import time
import torch
from torch import nn

channels = 32  # 修改这一处（如改为 16）观察两类卷积开销变化
torch.manual_seed(0)
torch.set_num_threads(1)
feat = torch.randn(1, channels, 32, 32)
std_conv = nn.Conv2d(channels, channels, 3, padding=1, bias=False).eval()
dw_conv = nn.Conv2d(
    channels, channels, 3, padding=1, groups=channels, bias=False
).eval()
def costs(op, x):
    y = op(x)
    kh, kw = op.kernel_size
    mac = y.numel() * (op.in_channels // op.groups) * kh * kw
    q = sum(t.numel() * t.element_size() for t in (x, op.weight, y))
    return mac, q
def bench_us(op, x, warmups=30, repeats=300):
    with torch.inference_mode():
        for _ in range(warmups): op(x)
        ts = []
        for _ in range(repeats):
            t0 = time.perf_counter(); op(x)
            ts.append((time.perf_counter() - t0) * 1e6)
    return statistics.median(ts)

with torch.inference_mode():
    mac_std, q_std = costs(std_conv, feat)
    mac_dw, q_dw = costs(dw_conv, feat)
t_std, t_dw = bench_us(std_conv, feat), bench_us(dw_conv, feat)
print(f"通道数 = {channels}（输入 1x{channels}x32x32，3x3 核，无偏置）")
print(f"普通卷积  : MAC={mac_std:>9,}, 理想流量={q_std:>7,} B, "
      f"中位={t_std:.1f} us")
print(f"逐通道卷积: MAC={mac_dw:>9,}, 理想流量={q_dw:>7,} B, "
      f"中位={t_dw:.1f} us")
print(f"MAC 之比 = {mac_std / mac_dw:.1f}x, "
      f"流量比例 = {q_dw / q_std * 100:.1f}%, "
      f"中位耗时比 = {t_std / t_dw:.2f}x")
