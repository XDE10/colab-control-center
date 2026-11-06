# Colab Control Center v0.4.20 — 1000 轮离线压力测试报告

日期：2026-11-06  |  基线：v0.4.19  |  修复版：v0.4.20

## 一、范围与结论

这次运行**没有实际登录 Google Colab，没有创建任何付费运行环境，也没有消耗 CU**。
压力测试直接启动项目的真实 localhost HTTP 服务和 `ColabBackend`，把 Google 官方 CLI 替换成具备会话状态的内存模拟器。按照固定随机种子 `20261106` 模拟 1000 个独立场景，再通过临时 SQLite 记录模拟 CU 采样，以便回放。

- 总场景：1000，全部满足对应预期断言；基线 1000 轮和修复后 1000 轮均通过。
- 成功模拟会话创建：880，其中 **CPU 730**、**T4 150**；这是执行了模拟的 `colab new`，不是 Google 云端创建。
- 模拟 CLI 调用：修复后 7687 次。
- 预期拒绝：50 次故障注入创建失败、70 次输入不合法；另对重复创建、旧 VM 请求、BUSY 重建及并发创建的拒绝进行了检查。
- 测试以 CPU 和 T4 为主；T4 是本次选择的低端 GPU 测试代表，**不能据此保证它是所有时候 CU 最便宜的型号**。
- 原有 189 项 Python 单元/接口测试 + 新增 11 项端点身份校验测试：**200 项全部通过**。
- 前端 JS 语法检查、Wheel 构建及独立目录安装检查通过。界面 HTML/CSS/JS 与 v0.4.19 功能和布局保持一致。

## 二、1000 个场景的组成

| 场景 | 轮数 | 预期 |
|---|---:|---|
| 常规创建→读取→停止 / 部分内核重启 | 580 | 成功创建，能观察到当前 VM，停止后无残留 |
| 同名会话重复创建 | 90 | 第二次分配被拒绝，原运行环境不受影响 |
| 同名会话更换 VM endpoint | 90 | 指向旧 VM 的停止请求被拒绝 |
| 正忙碌的会话进行破坏性硬件重建 | 80 | 拒绝重建，原会话仍在 |
| 非法名称、GPU 参数、High-RAM 类型 | 70 | 在分配前拒绝，不调用真实付费资源 |
| 模拟官方 CLI 分配失败 | 50 | 返回错误，不产生幽灵会话 |
| 两个客户端同时创建同名会话 | 40 | 仅一次分配成功，另一请求被拒绝 |
| **合计** | **1000** | 通过所有预期检查 |

另外每轮写入模拟余额采样，并每 100 轮分别查询按日、按月、按年历史。检查空闲状态、异常返回、并发申请及请求结果。

## 三、额外发现的真实缺陷（v0.4.19）

**严重程度：高。** 在 v0.4.19 中，HTTP 处理器 `_session(name, expected=None)` 只有在 `expected is not None` 时才比对当前 VM identity。因此如果请求携带合法会话名，但省略 `endpoint` 字段，就可以跳过同名 VM 保护。

真实服务器路由测试发现以下请求在 v0.4.19 返回 HTTP 200 并执行模拟操作：

- `POST /api/sessions/stop`：缺少 `endpoint` 仍调用停止。
- `POST /api/sessions/restart`：缺少 `endpoint` 仍调用重启内核。
- `POST /api/files/delete`：缺少 `endpoint` 仍调用远程删除。

在普通前端路径中会传 `endpoint`，因此此次属于服务端防御缺口；也可能由旧浏览器状态、手写请求或调用方错误触发。

**v0.4.20 已修复**：所有远程会话范围内的 API 均要求非空 `endpoint`，并与当前会话 VM endpoint 精确比对。复测以上三项均为 HTTP 400，模拟后端调用数量为 0；旧 VM endpoint 也被拒绝，正常带当前 endpoint 的请求继续成功。

## 四、剩余风险与未测试范围

1. **未真实分配 CPU/T4**：没有验证账号配额、实时 CU 消耗、实际 GPU 型号、远程 Kernel 初始化时间、会话寿命或 Google API 限流。
2. **未进行 1000 次真实训练**：无法据此证明 `colab exec` 的训练成功率、OOM、Checkpoint 安全性或 Colab 对长任务的限制。
3. **外部并发竞态仍存在**：即使请求携带正确 endpoint，本地服务端检查和最终 `colab stop` 等官方命令之间，其他设备仍可能改变会话。CLI 没有服务端原子条件操作时，仅靠控制台无法彻底消除这个窗口。
4. **真实 rclone/FUSE/Drive 未覆盖**：未执行可造成数据写入的操作；真正上传下载、空间不足、授权失效、长任务中断需在隔离测试文件下验证。
5. **性能结论有限**：约十几秒内跑完的是快速模拟 CLI 而非远端网络调用，不能推断真实 1000 次创建所需时间或成功率。
6. **长期状态维护**：`session_locks` 依会话名分配，生命周期内不主动收缩；日常使用影响很小，但长期大量唯一会话名可能逐步增加常驻内存，可在下一次维护时加入安全的引用计数式清理。

## 五、复现方法（不会产生真实 Colab 会话）

在源码包根目录：

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python stress_tests/stress_1000.py stress_tests/replay_results.json
PYTHONPATH=src python stress_tests/targeted_boundary_checks.py
```

注意脚本内部专门构造了 `CliEmulator`，不会调用官方 `colab` 二进制。请勿为了“复现”将其改成真实 Colab CLI 并批量申请资源。

## 六、交付物

- Wheel：`colab_cli_control_center-0.4.20-py3-none-any.whl`
- 完整源码：`colab-cli-control-center-v0.4.20.zip`
- 1000 条场景明细：`stress_cases.csv`
- 机器可读汇总：`stress_results_patched.json`
- 本报告：`COLAB_1000_STRESS_REPORT.md`
