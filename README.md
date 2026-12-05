# 矩渠 Flux Sluice

容量计算工程师可在中文工作台运行整数单源单汇最大流，检查增广路、源侧割以及容量变化对可达输送量的影响。服务端使用 Python 标准库，操作台使用 HTML、CSS 和 JavaScript。

## 本机启动

需要 Python 3.10 或更新版本和支持 JavaScript 模块的浏览器。在项目根目录运行以下命令，然后打开 `http://127.0.0.1:8846`。

```sh
python3 -m fluxsluice
```

`--port` 可更换端口，`--data` 可指定图目录。默认目录是 `.fluxsluice-data`。无需安装 Python 包。数据采用合成图，服务默认绑定回环地址。

## 工作台

- **改道梯**的第 1 步经 `e3` 到汇点。第 2 步反向使用 `e3` 并重排既有流，最大流为 2。
- **相向廊**包含平行边、相向原边和零容量边。输入 `[{"edge":"gate","capacity":5},{"edge":"way-1","capacity":3}]` 可观察最大流从 4 增为 5。候选容量图出现在封存目录。
- 拖动回放步数查看当时的流。点击原边可查看两向残量。流量分解使用当前步的可行流。
- 在“割与目标”中，割使用源侧节点，目标下界取当前回放步。选择不同的源侧能改变已知上界；未决表示给定证据未夹紧目标。
- 从“交接证书”下载完整图、逐边流与割。可在另一个空目录实例粘贴证书核验。核验成功保存图，证书的流可以与当前选择器的终局解不同。

## 图与 API

边和节点标识以 ASCII 字母开头，最长 32 字符，可含数字、`_`、`-`。`source`、`sink` 是不同的已有节点。容量为 0 到 1,000,000 的整数。图允许 2 至 48 节点、最多 180 条边；边身份唯一且禁止自环。更换数组顺序不会改变封存图地址。改名或改容量会影响图地址。

```json
{
  "name": "双闸",
  "source": "s",
  "sink": "t",
  "nodes": ["s", "t"],
  "edges": [{"id": "west", "tail": "s", "head": "t", "capacity": 3}]
}
```

所有接口位于 `/sluice/v1/`。POST 正文为 JSON，成功为 200，缺失资源为 404，合同错误为 422。下表中的 `id` 与 `after` 为图地址。

| 路径 | 方法 | 正文字段与返回内容 |
| --- | --- | --- |
| `samples`, `catalog` | GET | 样例索引、文件目录 |
| `sample`, `graph`, `document` | POST | `sample`、完整图、`id`，返回 `{id, graph}` |
| `solve` | POST | `id`，最大流、逐边流、最小割、总步数 |
| `replay` | POST | `id, step`，前缀流与该步增广路，步 0 为起始状态 |
| `edge` | POST | `id, step, edge`，单边原始容量、流和两向残量 |
| `decompose` | POST | `id, flow`，路径和环的边身份及流量。`flow: null` 使用最大流 |
| `cut` | POST | `id, source_side`，割容量和出入边清单 |
| `target` | POST | `id, step, source_side, requested`，输送下界、割上界与目标状态 |
| `compare` | POST | `id, edits` 或 `id, after`，两图各自重算、割和变化边。`edits` 项为 `{edge, capacity}` |
| `certificate` | POST | `id`，`fluxsluice-optimum/1` 最优性证书 |
| `verify` | POST | 完整证书，返回核验值、割与封存图地址 |
| `temporal-examples` | GET | 离散时段内置场景索引（含库存变体） |
| `temporal-example` | POST | `{key, variant?}`，返回 `{key, variant, plan}` 时段计划 |
| `temporal-solve` | POST | 完整时段计划文档，返回逐班次计划、库存区间与最优性证书 |
| `temporal-verify` | POST | 时段证书，独立复核守恒、库存、供给与源侧割 |

## 离散时段送达（temporal）

静态最大流把一条边在所有时段的能力加成一次即时容量，回答不了“截止时刻前确实能抵达多少”。`fluxsluice/temporal/` 增加离散时段求解：把每个原边的**每个发运时刻**建成独立容量弧，把固定正整数通行耗时建成时间偏移，中间节点用库存弧持有有限库存，在时间展开网络上求整数最大流，并以残量可达源侧的最小割作为最优性依据。

口径约定（与 `PROJECT_SPEC.md` 一致）：

- 时刻为整数 `0..deadline`；`deadline` 是截止时刻，**恰好在截止到达的流计入**。
- 每个原边有固定 `transit ≥ 1`；`schedule` 中每项 `{time, capacity}` 是该发运时刻独有的整数容量，同一边不同时刻互不混算。
- 时刻 `t` 到达节点的流可以在同一时刻 `t` 继续发运（展开图中 arrival/departure 共用 `(node, t)`）。
- `storage` 是节点库存上限（非负整数；缺省表示无限）；库存弧容量即上限，压缩到相邻相关时刻的长弧表示跨空窗恒量持有。
- 时刻 0 只有源点有给定 `supply`；汇点是累计终点，到达汇点即进入超级汇，从汇点发出的原边班次不进入送达网络并在报告中列明。
- 发运时刻晚于截止、或 `time + transit > deadline` 的班次保留在计划与 `outside_deadline_shifts` 中，但流量必须为 0、不参与送达。

输入示例（错峰平行廊，截止 3）：

```json
{
  "format": "fluxsluice-temporal-plan/1",
  "name": "错峰平行廊",
  "source": "s",
  "sink": "t",
  "nodes": ["s", "m", "t"],
  "deadline": 3,
  "supply": 20,
  "storage": {},
  "edges": [
    {"id": "feed", "tail": "s", "head": "m", "transit": 2,
     "schedule": [{"time": 0, "capacity": 6}]},
    {"id": "early-exit", "tail": "m", "head": "t", "transit": 1,
     "schedule": [{"time": 1, "capacity": 4}]},
    {"id": "late-exit", "tail": "m", "head": "t", "transit": 1,
     "schedule": [{"time": 2, "capacity": 4}]}
  ]
}
```

求解报告（`POST /sluice/v1/temporal-solve` 或 `python3 -m fluxsluice.temporal solve plan.json`）给出：

- `delivered` 与 `proof.cut_capacity`：送达最优值与相等的时间展开割容量；`proof.source_side` 是 `node#time` 标签的残量可达源侧，`proof.cut` 逐项列出跨割的供给弧/班次弧/库存弧；
- `flow_schedule` 与 `shifts`：**按原边标识和发运时刻对齐**的整数计划，每个输入班次一行，含到达时刻与实发流量；
- `inventory_segments`（原始等待段）与 `inventory_intervals`（相邻且库存不变的合并区间），密集计划另给 `inventory_timeline` 逐时刻库存；
- `empty_window_crossings`：库存弧跨越无班次空窗的证据（含空窗时刻数）；`deadline_arrivals`：恰在截止到达且实发的末班班次；`deliveries_by_time`：分时刻汇点累计。
- `temporal-verify` / `python3 -m fluxsluice.temporal verify cert.json` 重新编译计划、复算地址、逐班次核容量、按展开节点核守恒与库存/供给边界，并用源侧标签独立重算割；任何不一致返回 422。

两个教学对照（内置场景，台面“离散时段送达”面板可直接装载）：

1. **错峰平行廊 `staggered`**：上例中静态把三边容量求和求最大流得 **6**（静态流为 `feed=6, early-exit=4, late-exit=2`），但 `feed` 的货时刻 2 才到 `m`，`early-exit` 在时刻 1 就要发车，静态计划的 4 件无货可装；离散时段最优为 **4**，即 `late-exit` 时刻 2 发车、耗时 1、恰在截止 3 到达的 4 件。静态合并值与时段最优的差距由时间错峰造成，不是容量不足。
2. **库存一闸 `storage-switch`**：同一计划只改 `storage.w` 一个上限——`tight=0` 时只能走时刻 1 的同刻直发 3 件（送达 **3**）；`mid=2` 时时刻 4 班次再装 2（**5**）；`open=3` 时第二班装满 3，库存 `[1,4)` 恒为 3 件跨越两班之间的空窗，送达 **6**。三个文档除该字段外完全相同。

稀疏口径场景 `sparse-gap-deadline`：`deadline=10000`、4 节点 7 边 9 个非零班次（满足全图 ≤120 班次），含 `v/hub` 货物在 `[100,9000)` 持 15 件跨越约 8900 个无事件时刻、`exit-last` 以 `9000+1000=10000` 恰好到期送达 15 件，以及错峰的 `hub↔x` 相向边与平行支线；最优 **36**，Dinic 与独立 Edmonds–Karp 压缩网一致，证书核验通过。

### 时段验收

```sh
python3 -m examples.temporal_check            # 五类检查组全部断言
python3 -m examples.temporal_check dump examples/temporal_cases
python3 -m unittest tests.test_temporal -v
```

验收覆盖两类输入：

- **密集计划**：`deadline ≤ 24`、最多 48 节点 180 边；24 例随机计划要求主求解器、全整数时刻网格上的独立 Edmonds–Karp、压缩网参照三者同值；12 个极小实例再与枚举全部班次流量的暴力预言机一致；另有 48 节点/180 边/3879 班次的满规模密集性能组。
- **稀疏计划**：`deadline` 到 10000、全图 ≤120 非零班次；16 例随机稀疏与独立 EK 同值并校验合并区间规格；两个极端规模（48 节点/180 边/恰好 120 班次，其中一个带长空窗+末班到期主干）在秒级完成且证书通过。
- 另有内置场景数值断言、证书篡改/超容量/非法割拒绝、HTTP 接口冒烟。导出的 `examples/temporal_cases/*.json` 可直接用 `python3 -m fluxsluice.temporal solve <file>` 求解。

## 验证

```sh
python3 -m compileall -q fluxsluice examples tests
python3 -m examples.walk all
python3 -m examples.temporal_check
python3 -m unittest tests.test_temporal -v
```

`python3 -m examples.walk replay` 可单独检查改道梯的反向增广。其余名称通过 `python3 -m examples.walk --help` 查看。检查使用临时目录和回环 HTTP 服务，保留用户图目录。离散时段验收 `examples/temporal_check.py` 自带密集/稀疏随机生成、独立参照与场景断言，不依赖网络或第三方包。
