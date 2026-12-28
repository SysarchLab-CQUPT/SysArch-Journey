import torch
x = torch.arange(6, dtype=torch.int64).reshape(2, 3)
y = x.T
z = y.contiguous()
for name, t in [("x", x), ("y", y), ("z", z)]:
    print(f"{name}: shape={tuple(t.shape)}, stride={t.stride()}, "
          f"offset={t.storage_offset()}, contiguous={t.is_contiguous()}")
# 修改原张量 x[1, 0]（数值 3 -> 99），观察视图 y 与连续副本 z 的变化
x[1, 0] = 99
print(f"修改后: x[1,0]={x[1,0].item()}, "
      f"y[0,1]={y[0,1].item()}, z[0,1]={z[0,1].item()}")
# 按元素偏移与字节宽度核对 y[0, 1] 与 z[0, 1] 的字节偏移
eb = y.element_size()
off_y = (y.storage_offset() + 0 * y.stride(0) + 1 * y.stride(1)) * eb
off_z = (z.storage_offset() + 0 * z.stride(0) + 1 * z.stride(1)) * eb
print(f"字节偏移: y[0,1] -> +{off_y} B, z[0,1] -> +{off_z} B")
# 广播时的零步长现象
bias = torch.tensor([10, 20, 30], dtype=torch.int64)
b_exp = bias.expand(2, 3)
print(f"bias.expand(2, 3): stride={b_exp.stride()}")
print("x + bias =", (x + bias).tolist())
