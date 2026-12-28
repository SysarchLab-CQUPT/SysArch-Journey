import torch
import torch.nn.functional as F

# 1) 单通道 3x3 输入 + 2x2 亮度差核
img = torch.tensor([
    [1.0, 3.0, 2.0],
    [1.0, 4.0, 1.0],
    [2.0, 2.0, 0.0],
])
ker = torch.tensor([[-1.0, 1.0], [-1.0, 1.0]])

rows = [img[r:r + 2, c:c + 2].reshape(-1)
        for r in range(2) for c in range(2)]
A1 = torch.stack(rows)                     # (4, 4)：每行一个滑窗
Y1 = (A1 @ ker.reshape(4, 1)).reshape(2, 2)
ref1 = F.conv2d(img.reshape(1, 1, 3, 3),
                ker.reshape(1, 1, 2, 2)).squeeze()
print("1) 单通道 Y =", Y1.tolist(),
      "max_err =", float((Y1 - ref1).abs().max()))

# 2) 双输入通道（同一空间位置叠加第二通道）
x2 = torch.tensor([[
    [[1.0, 3.0], [1.0, 4.0]],              # 通道 0：贡献 +5
    [[1.0, 0.0], [3.0, 2.0]],              # 通道 1：贡献 -2
]])
w2 = ker.repeat(1, 2, 1, 1)                # (1, 2, 2, 2)
row8 = x2.reshape(1, 8)
out2 = float((row8 @ w2.reshape(8, 1)).item())
ref2 = float(F.conv2d(x2, w2).item())
print("2) 双通道展开行:", [int(v) for v in row8[0].tolist()])
print(f"   双通道输出 = {out2:.1f}, F.conv2d = {ref2:.1f}")

# 3) 多通道 (1, 2, 4, 4) -> 4 个 3x3 核，比较 padding=0 与 padding=1
torch.manual_seed(0)
x = torch.randn(1, 2, 4, 4)                # 批大小 N=1，共 32 个数
weight = torch.randn(4, 2, 3, 3)
bias = torch.randn(4)
W = weight.reshape(4, -1).T                # (18, 4)

print("3) 多通道 Im2Col（N=1，stride=1，dilation=1）：")
for pad in (0, 1):
    # F.unfold 输出 (1, 18, L)，每列一个滑窗；转置为 (L, 18) 每行一个滑窗
    A = F.unfold(x, kernel_size=3, padding=pad).squeeze(0).T
    ref = F.conv2d(x, weight, bias, padding=pad)
    out = (A @ W + bias).T.reshape_as(ref)
    err = float((out - ref).abs().max())
    ratio = A.numel() / x.numel()
    print(f"   padding={pad}: A={tuple(A.shape)}, "
          f"展开比={A.numel()}/{x.numel()}={ratio:.2f}x, "
          f"max_err={err:.2e}")
