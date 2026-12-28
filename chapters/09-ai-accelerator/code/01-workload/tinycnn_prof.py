import statistics
import time
import torch
from torch import nn
from torch.profiler import ProfilerActivity, profile, record_function

class TinyCNN(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.Conv2d(1, 8, kernel_size=3, stride=1, padding=1)
        self.conv2 = nn.Conv2d(8, 16, kernel_size=3, stride=1, padding=1)
        self.pool = nn.AvgPool2d(kernel_size=2, stride=2)
        self.fc = nn.Linear(16 * 7 * 7, 10)
    def forward(self, x):
        with record_function("TinyCNN::Conv1"):
            x = self.conv1(x)
        with record_function("TinyCNN::ReLU1"):
            x = torch.relu(x)
        with record_function("TinyCNN::AvgPool1"):
            x = self.pool(x)
        with record_function("TinyCNN::Conv2"):
            x = self.conv2(x)
        with record_function("TinyCNN::ReLU2"):
            x = torch.relu(x)
        with record_function("TinyCNN::AvgPool2"):
            x = self.pool(x)
        with record_function("TinyCNN::Flatten"):
            x = x.flatten(1)
        with record_function("TinyCNN::Linear"):
            return self.fc(x)


def median_us(fn, repeats=200):
    ts = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1e6)
    return statistics.median(ts)


torch.manual_seed(42)
torch.set_num_threads(1)
model = TinyCNN().eval()
x0 = torch.randn(1, 1, 28, 28)

# 1) 冷启动首轮与预热后稳态中位数（各层独立计时）
with torch.inference_mode():
    cold_us = {}
    t0 = time.perf_counter(); h1 = model.conv1(x0)
    cold_us["Conv1"] = (time.perf_counter() - t0) * 1e6
    r1 = torch.relu(h1)
    t0 = time.perf_counter(); p1 = model.pool(r1)
    cold_us["AvgPool1"] = (time.perf_counter() - t0) * 1e6
    t0 = time.perf_counter(); h2 = model.conv2(p1)
    cold_us["Conv2"] = (time.perf_counter() - t0) * 1e6
    fl = model.pool(torch.relu(h2)).flatten(1)
    t0 = time.perf_counter(); _ = model.fc(fl)
    cold_us["Linear"] = (time.perf_counter() - t0) * 1e6

    stages = [
        ("Conv1", lambda: model.conv1(x0)),
        ("AvgPool1", lambda: model.pool(r1)),
        ("Conv2", lambda: model.conv2(p1)),
        ("Linear", lambda: model.fc(fl)),
    ]
    print("1) 分层独立计时（单线程，首轮 vs 预热后 200 次中位数）：")
    for name, fn in stages:
        for _ in range(20): fn()
        warm = median_us(fn, repeats=200)
        print(f"   {name:9s}: 首轮={cold_us[name]:7.1f} us, "
              f"稳态中位={warm:6.1f} us")

# 2) 整网先预热 20 次，再用 Profiler 记录 200 次推理；单次轨迹另录
acts = [ProfilerActivity.CPU]
with torch.inference_mode():
    for _ in range(20): model(x0)
    with profile(activities=acts, record_shapes=True) as prof:
        for _ in range(200): model(x0)
    with profile(activities=acts, record_shapes=True) as single:
        model(x0)
print("\n2) Profiler 耗时前 14 项（按 CPU total 排序，200 次推理）：")
print(prof.key_averages().table(sort_by="cpu_time_total", row_limit=14))
single.export_chrome_trace("tinycnn_trace.json")
