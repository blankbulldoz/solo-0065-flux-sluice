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
| `compare` | POST | `id, edits` 或 `id, after`，两图各自重算、割和变化边。`edits` 项为 `{edge, capacity}`。带可选整数 `budget`（0 至 1024）时，在这份根对照之外追加 `attribution` 子组合归因；不带 `budget` 时返回内容与旧版完全一致 |
| `attribute`, `attribution` | POST | `id, edits, budget?`，返回带 `attribution` 的同一份根对照；`budget` 缺省为 12，归因编辑至多 18 项 |
| `certificate` | POST | `id`，`fluxsluice-optimum/1` 最优性证书 |
| `verify` | POST | 完整证书，返回核验值、割与封存图地址 |

## 子组合归因（有限重算）

容量编辑可能在同一瓶颈上互相影响。`compare` 带 `budget`（或调用 `attribute`）时，根结果仍是原图与全部编辑后两图的完整对照；`attribution` 报告在调用者给定的重算预算内，真实重算编辑的子组合并给出可复算证据：

- `evidence`（别名 `combinations`）按规范掩码列出原图（`base`）、预算内实测子组合（`subset`，含搜索次序 `probe`）与全部编辑（`full`）。每条记录含 `combination`（按边标识排序）、`value`、`delta`、完整 `cut`、相对原图的 `changes` 和封存图 `id`；用 `solve {id}` 或 `compare {id, after: id}` 可独立复算同一最大流与割。
- `findings` 给出两两交互（`pair_substitution` 交互量为负表示争夺同一剩余容量、`pair_amplification` 为正表示放大、`pair_additive` 为零）、相邻组合边际（`zero_marginal` 等）和高阶必需组（`series_complementarity` 表示三重及以上串联瓶颈缺一不可）。
- `carriers` 与 `conclusion` 指出已测且最大流等于全量终值的最小组合；只有找到并核对该子组合后，联合增流才归给对应边。`candidate_cuts` 汇总各证据出现过的源侧割，`edge_links` 把受影响原边（含未改但流变化的远端边）关联到候选割。
- 预算只统计根两图之外的子组合求解；`recomputes` 为实际次数，`budget_exhausted` 表示预算用尽且仍有候选。`untested` 只列未测组合的键与成员，**不带任何数值**，`untested_count` 是精确总数；未测组合绝不能按零变化解释。
- 编辑先按边标识规范化再分配位掩码，搜索平局按规范掩码序，因此交换编辑列表顺序得到完全相同的已证实结论。归因路径最多接受 18 项编辑，预算上限 1024。

验收场景由 `examples/walk.py` 的 `attribution` 工作流（`python3 -m examples.walk attribution`，或 `python3 -m examples.attribution`）端到端锁定：

1. **三串联瓶颈**：`chain-1/2/3` 三个串联边初始容量均为 1，各自或任意两个上调到 5 都仍是 1，三处一起才到 5；输入另有不影响结果的离路编辑 `decoy`（2→9）。预算 7 的搜索第一探针即命中 `chain-1|chain-2|chain-3`，报告 `series_complementarity`、承载组合恰为这三条边，且交换编辑顺序响应逐字段相同。
2. **共享通道替代**：`feed-a/feed-b`（2→8）汇入容量 6 的共享边 `channel`（原图两条进料各 2，最大流 4）。两个单边各自把流提到 6，合用仍是 6，两两交互量为 −2；候选割从源点割 `[feed-a, feed-b]` 移到 `[channel]`。以预算 1 再调一次，`budget_exhausted=true`、只实测 `feed-a`，但已列证据全部可凭图地址复算，未测的 `feed-b` 不出现在任何数值证据中。

工作台“容量对照与子组合归因”面板填入预算后点击“有限预算归因拆解”即可阅读同一报告。

## 验证

```sh
python3 -m compileall -q fluxsluice examples
python3 -m examples.walk all
python3 -m examples.attribution
```

`python3 -m examples.walk replay` 可单独检查改道梯的反向增广；`python3 -m examples.walk attribution` 单独运行子组合归因验收。其余名称通过 `python3 -m examples.walk --help` 查看。检查使用临时目录和回环 HTTP 服务，保留用户图目录。正式自动化测试套件延后。
