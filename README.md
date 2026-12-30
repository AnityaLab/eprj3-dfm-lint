# 给 AI 画 PCB 装上物理护栏：基于 .eprj3 的静态 DFM、差分阻抗与载流核验引擎实战

> **参赛标签**：`#嘉立创EDA AI生态热身赛` · 嘉立创EDA × 立创开源硬件平台（OSHWHub）工具生态赛道  
> **开源仓库**：https://github.com/AnityaLab/eprj3-dfm-lint · **开源协议**：MIT · **零第三方重型依赖**（Python 3 标准库实现）

## 从“能连通”到“敢打样”：AI 辅助画板的三类隐性雷区

过去一年里，借助命令行接口与大模型智能体自动生成原理图和 PCB，已经从概念演示走进了个人开发者和小型硬件团队的日常工作流。在嘉立创 EDA 专业版开放 CLI 与 `.eprj3` 工程文件结构后，开发者用几句自然语言就能在几分钟内拉出一块带 Type-C 供电、微控制器和通信接口的四层板初稿。然而，只要真正把这类自动生成的工程直接送进板厂制板，工程师很快就会撞上一堵硬墙：大模型非常擅长保证网表逻辑连通，却对板厂的物理公差、传输线电磁场特性和铜箔热耗散缺乏定量约束。

在多次拆解自动生成的布线样本后，我们把这类容易导致打样失败或上电烧板的隐患归结为三类。第一类是制造工艺（DFM）越界，例如 4 层板把局部细线拉到了 0.065 毫米（低于嘉立创 3.5 mil 即 0.0889 毫米的常规下限），或者过孔焊环只有 0.06 毫米、走线贴着板边 0.075 毫米穿行、丝印直接压在贴片焊盘上。第二类是高频信号完整性失控，比如在 `JLC04161H-7628` 层叠上随手用 0.12 毫米细线和 0.18 毫米线距走 USB 或 MIPI 差分对，实算差分特性阻抗高达 130.67 欧姆，远超 90 欧姆 ±10% 的工艺容差带，且两根线长度相差 1.8 毫米。第三类是电源热失效，例如把 3.2 安培的 12 伏直流输入布在 0.25 毫米宽的 1 盎司外层铜箔上，按 IPC-2152 稳态温升估算，铜箔温升会飙升到 190.31 摄氏度，通电片刻就可能起泡炭化。

更棘手的是，大模型在拿到一条孤立报错后，常常顾此失彼。我们在实验中复现了一个典型的耦合约束陷阱：当模型收到“差分阻抗偏高，请把线宽从 0.12 毫米加宽到 0.29 毫米”的指令时，如果它只改写线宽字段、忘了同步拉开两根差分线的中心距，原本 0.18 毫米的边沿间距会被瞬间挤压到 0.0097 毫米，直接触发严重的线间短路报错。想让智能体真正稳定地改出可量产的板子，必须把制造规则、解析电磁模型与热学模型封装成一个零重型 CAD 依赖、毫秒级返回结构化修复补丁的确定性校验引擎。

## 系统架构：一趟解析 .eprj3 与三引擎协同

为此，我们设计并开源了 `eprj3-dfm-lint` 工具套件（包含命令行入口、本地 Python 包与 JSON-RPC 2.0 / MCP 协议分发器）。整套引擎完全基于标准库实现，不依赖任何桌面端 GUI 或商业电磁仿真器，既能嵌入持续集成流水线做自动化门禁，也能直接挂载为 AI 编程智能体的外部工具节点。

![图1 eprj3-dfm-lint 面向嘉立创EDA与AI智能体的静态物理核验闭环架构](figures/fig1_eprj3_dfm_architecture.png)

如图 1 所示，`.eprj3` 本质上是一个 ZIP 归档包，内部由描述工程元信息与层叠编号的 `project.json` 以及记录几何图元的 `PCB/*.epcb`（JSON Lines 格式）组成。解析器在读取归档后，将所有走线（`TRACK`）、过孔（`VIA`）、焊盘（`PAD`）、丝印（`SILK`）、差分对声明（`DIFF_PAIR`）和电源载流约束（`POWER_NET`）统一加载为内存中的强类型结构，随后交由三个并行子引擎逐项核验，并输出带违规坐标、实测值、工艺阈值与 `auto_fix` 补丁载荷的 JSON 报告。

```python
# 通过 MCP JSON-RPC 2.0 协议调用静态核验引擎的最小示例
request = {
    "jsonrpc": "2.0",
    "id": 8,
    "method": "tools/call",
    "params": {
        "name": "lint_eprj3",
        "arguments": {"archive_path": "fixtures/case02_dfm_clearance_drill_faults.eprj3"}
    }
}
response = handle_mcp_request(request)
# 返回结构化 error_count、findings 列表与机器可读 auto_fix 补丁
```

> **核心工程设计要点**：每一条规则校验在抛出告警时，必须同时给出满足物理与几何双约束的 `auto_fix` 参数。针对差分对加宽会压缩线距的耦合问题，补丁执行器在更新 `pos_net` 与 `neg_net` 线宽时，会自动按 `new_width + spacing_mm` 重新计算负端走线中心坐标，避免“修好阻抗却撞坏间距”的往复震荡。

## 空间网格索引：把千线级间距扫描压缩到 31 毫秒

在静态 DFM 检查中，计算开销最大的环节是同层不同网络之间的走线边沿间距核验。若单层有 $N$ 条线段，朴素的两两比对算法需要执行 $N(N-1)/2$ 次精确线段距离计算（包含跨立相交判别与四个端点投影距离）。当一块中等复杂度的板卡单层走线达到 1,000 条时，比对次数接近 50 万次，在纯 Python 环境下动辄耗时近两秒；如果智能体在多轮迭代里反复调用校验接口，这部分延迟会迅速拖垮整个自动改板节奏。

考虑到 PCB 间距违规只可能发生在空间邻近的图元之间，我们在 `spatial.py` 中实现了一个轻量级二维均匀网格哈希索引 `SpatialGrid2D`。网格边长默认取 2.0 毫米，插入每条线段时将其包围盒按“工艺最小间距 + 最大线宽”向外膨胀后映射到对应网格桶内；查询阶段仅对落入同一桶内的线段对去重并计算精确欧氏边沿间隙，彻底跳过相距遥远的无关线段。

为了验证算法加速比与召回率的一致性，我们在本地构建了单层 100 至 1,000 条高密度平行布线的合成基准板，并在每组规模中固定注入 15 处边沿间隙仅 0.04 毫米的违规线对，对比朴素两两比对与二维空间网格哈希的实测中位耗时。

![图2 eprj3-dfm-lint 四组算例缺陷检出与千线级间距扫描实测基准](figures/fig2_dfm_benchmark_metrics.png)

实测结果如图 2B 所示：在全部五档规模下，空间网格索引与朴素算法的缺陷召回集合逐条完全一致（均为 15/15，零漏报、零误报）。随着线段数 $N$ 从 100 增至 1,000，朴素算法耗时呈平方级攀升，从 19.82 毫秒飙升至 1,859.56 毫秒；而空间网格哈希仅从 1.62 毫秒线性微增至 31.30 毫秒，在 $N=500$ 时达到 32.07 倍加速，在 $N=750$ 时达到 55.38 倍加速，在 $N=1,000$ 时实现 59.40 倍加速。这个量级的延迟意味着工具可以在百毫秒内响应智能体的每一次增量布线提交。

## 物理模型落地：差分阻抗解析反解与 IPC-2152 载流核算

规则引擎如果只查线宽和过孔，仍挡不住高频信号反射和电源走线过热。我们在 `physics.py` 中直接嵌入了两套经过工业验证的解析模型，并在规则表 `spec.py` 中预置了嘉立创标准双面板（`JLC_2L_STD`）及两种常用 4 层阻抗层叠（`JLC04161H-7628` 介质厚 0.2104 毫米、介电常数 4.4；`JLC04161H-3313` 介质厚 0.0994 毫米、介电常数 4.05）的精确参数。

对于表层边沿耦合差分微带线，引擎先按 Hammerstad-Jensen 模型结合有限铜厚（1 盎司约 0.035 毫米）修正有效线宽 $w_{\text{eff}}$ 与有效介电常数 $\varepsilon_{\text{eff}}$，求得单端特性阻抗 $Z_0$，再引入耦合折减因子 $Z_{\text{diff}} = 2 Z_0 \left(1 - 0.48 e^{-0.96 s/h}\right)$ 计算差分阻抗，并通过 50 步单调二分法直接反解给定线距下的目标线宽。对于电源网络，引擎依据 IPC-2221 / IPC-2152 载流经验公式 $I = k \cdot \Delta T^{0.44} \cdot A^{0.725}$（外层 $k=0.048$、内层 $k=0.024$，截面积 $A$ 以平方密耳计）同时给出当前线宽对应的稳态温升 $\Delta T$，以及将温升压在 20 摄氏度以内所需的最小安全线宽。

![图3 嘉立创4层板高频差分阻抗与电源载流温升联合工程图谱](figures/fig3_ampacity_impedance_design_map.png)

图 3 展示了引擎在 0.09 至 0.55 毫米线宽和 0.20 至 3.05 毫米电源线宽范围内扫描出的联合工程图谱。可以看到，在 0.15 毫米线距下实现 90 欧姆 USB 差分阻抗，`JLC04161H-7628` 层叠的解析线宽解为 0.2678 毫米，而介质更薄的 `JLC04161H-3313` 层叠只需 0.1718 毫米；如果智能体把两种层叠参数张冠李戴，阻抗偏差会立刻突破 25%。在图 3B 的载流安全工作区中，算例 04 的 12 伏主供电网络（3.2 安培、0.25 毫米外层 1 盎司铜箔）落在远高于安全包络线的危险区，核算温升高达 190.31 摄氏度；引擎反解出 0.9812 毫米的安全线宽下限并加留 0.05 毫米裕量，自动将走线拓宽至 1.0312 毫米后，工作点稳稳落入 $\Delta T < 20^\circ\text{C}$ 的绿色安全区域。

## 四组 .eprj3 端到端算例验证与自动修复复现

对照赛事“仓库至少包含 3 个可运行测试案例并给出明确预期结果”的要求，我们在 `fixtures/` 目录下生成了 4 个完整的 `.eprj3` 归档样本，并通过 18 项 `pytest` 单元测试与 `run_benchmark.py` 全量验证了端到端表现。

在算例 01（`case01_clean_4layer_usb_pd.eprj3`）中，板卡采用 `JLC04161H-7628` 四层叠构，USB 差分对严格按反解线宽 0.2678 毫米和 0.15 毫米线距布线，5 伏 1.5 安培供电采用 1.20 毫米走线；整板解析与核验耗时 1.065 毫秒，输出 0 错误、0 警告。算例 02（`case02_dfm_clearance_drill_faults.eprj3`）集中模拟了最小线宽（0.065 毫米）、线间最小间距（0.0525 毫米）、板边铜箔距离（0.075 毫米）、过孔孔径（0.12 毫米）、过孔焊环（0.06 毫米）以及丝印压焊盘 6 类典型工艺问题；引擎在 0.370 毫秒内检出全部 5 项严重错误和 1 项警告，调用 `apply_auto_fixes` 并在 0.163 毫秒内复验，错误与警告全部归零。

算例 03（`case03_highspeed_impedance_skew.eprj3`）针对高速差分对同时注入 130.67 欧姆阻抗超标与 1.80 毫米组内等长偏斜，引擎在 0.396 毫秒内准确定位两项错误，并在自动修复阶段联动拓宽差分线至 0.2903 毫米、同步平移负端中心线保持 0.18 毫米净距、补齐短线长度，复验一次通过。算例 04（`case04_power_ampacity_thermal.eprj3`）在 0.245 毫秒内抓出 `DC_12V_IN`（190.31 摄氏度）与 `CORE_3V3`（23.73 摄氏度）两条过载电源轨，自动加宽至 1.0312 毫米与 0.4937 毫米后全部达标。

```bash
# 本地一键复现 18 项单元测试与四算例基准测试（总耗时 < 5 秒）
PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py
PYTHONPATH=. python3 run_benchmark.py
```

## 目标验收表

下表将每项 DFM 制造约束、高频差分阻抗、载流热学与智能体接入目标逐一映射到可直接复现的 CLI 命令与 `tests/test_eprj3_dfm_lint.py` 自动化验收测试（全套 `18/18` 通过）：

| 验收目标 | 核心约束与物理模型 | 可复现 CLI 命令 | 对应 `pytest` 验收用例 | 实测验收结论 |
| --- | --- | --- | --- | --- |
| **1. 基础制造工艺（DFM）与零误报核验** | 覆盖嘉立创 4 层板最小线宽（0.0889 mm）、线间净距、板边净距、过孔孔径、焊环宽度与丝印压焊盘 6 类检查 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "case01 or case02 or invalid_archive"` | `test_case01_clean_board_passes`, `test_case02_detects_all_dfm_faults`, `test_invalid_archive_raises` | `case01` 0E/0W 通过；`case02` 精准检出 5E+1W；损坏/缺失归档抛出 `FileNotFoundError` |
| **2. 高频差分阻抗反解与组内等长偏斜核验** | Hammerstad-Jensen 有限铜厚微带线 + 边沿耦合差分阻抗模型（`JLC04161H-7628` / `JLC04161H-3313`）及 50 步二分线宽反解 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "case03 or microstrip or diff_impedance"` | `test_case03_detects_impedance_and_skew`, `test_microstrip_50ohm_jlc7628_physical_range`, `test_diff_impedance_solver_accuracy`, `test_diff_impedance_monotonicity_with_width_and_spacing` | `case03` 精准检出 130.67 Ω 阻抗失配与 1.80 mm 偏斜；90 Ω 反解误差 `< 0.25 Ω`；单调性全过 |
| **3. 电源载流与 IPC-2152 稳态温升核验** | IPC-2221 / IPC-2152 载流经验公式（外层/内层区分），计算稳态温升 $\Delta T$ 并反解 $\Delta T \le 20^\circ\text{C}$ 最小安全线宽 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "case04 or ipc2152"` | `test_case04_detects_ipc2152_thermal_overload`, `test_ipc2152_width_and_temp_consistency`, `test_ipc2152_internal_layer_hotter_than_external` | `case04` 检出 `DC_12V_IN`（190.31 °C）与 `CORE_3V3`（23.73 °C）；温升反解一致性误差 `< 0.2 °C` |
| **4. 闭环 `auto_fix` 耦合约束自动修复** | 针对 DFM、差分阻抗/等长（加宽并同步平移负端中心距防撞线）与电源载流生成结构化补丁并二次复验 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "autofix"` | `test_autofix_closes_loop_on_case02`, `test_autofix_closes_loop_on_case03`, `test_autofix_closes_loop_on_case04` | 算例 02/03/04 执行 `apply_auto_fixes` 后二次核验全部归零（`0E/0W`，`passed=True`） |
| **5. 千线级空间网格索引加速与召回等价性** | `SpatialGrid2D` 均匀网格哈希索引与精确欧氏线段距离计算，对比 $O(N^2)$ 朴素算法验证 100% 召回一致 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "segment or spatial" && PYTHONPATH=. python3 run_benchmark.py` | `test_segment_distance_intersecting_and_parallel`, `test_spatial_grid_matches_bruteforce_exact` | 缺陷集合与朴素算法逐条完全一致；$N=1000$ 耗时由 1,859.56 ms 降至 31.30 ms（59.40× 加速） |
| **6. JSON-RPC 2.0 / MCP 智能体工具协议接入** | 暴露 `lint_eprj3`、`calc_impedance`、`calc_ampacity` 三个确定性 MCP 工具供 AI 编程智能体直接调用 | `PYTHONPATH=. python3 -m pytest -v tests/test_eprj3_dfm_lint.py -k "mcp"` | `test_mcp_tools_list`, `test_mcp_lint_eprj3_call`, `test_mcp_calc_impedance_and_ampacity` | 工具列表、归档扫描、阻抗/载流工具调用返回严格 JSON-RPC 2.0 载荷，全部通过 |

把制造工艺规则、解析阻抗方程与热学载流边界前置到 `.eprj3` 静态检查层，等于在 AI 的概率生成能力和工厂的物理确定性之间搭起了一座可验证的桥梁。后续这套工具还可继续扩展对圆弧走线（`ARC`）、多边形覆铜孤岛检测以及差分过孔回流地孔距离的静态审查，让独立开发者和开源硬件团队用更低的试错成本，把自然语言构想真正稳定地变成一次点亮的实物电路板。

---

## 作者与复现说明

- **作者署名**：无常（AnityaLab）
- **联系邮箱**：guoxiaoxiaoyu@gmail.com
- **开源主页**：https://github.com/AnityaLab
- **赛事标签**：`#嘉立创EDA AI生态热身赛`
- **投稿目标**：嘉立创EDA × 立创开源硬件平台（OSHWHub）「AI驱动硬件开发工具生态热身赛（工具生态赛道）」及配套「全民传播有礼」技术实战图文
- **代码与基准复现**：完整源码、4 组 `.eprj3` 测试归档（`fixtures/`）与 18 项 `pytest` 测试用例（`tests/test_eprj3_dfm_lint.py`）均位于本仓库根目录，零第三方重型依赖，全部数据由 `run_benchmark.py` 本地实测生成。
