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
- 在“多端分配”中填入接收端 JSON（`node`、`guarantee`、`limit`），可查看各端实收、比例梯与逐边流；保底不可同时满足时给出瓶颈割与各端独行上限。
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
| `allocate` | POST | `id, receivers`（`node`、`guarantee`、`limit`），各端实收、逐边流与比例梯；保底不可行时返回联合上限、瓶颈割与各端独行上限 |

## 多端分配

`allocate` 把单汇求解扩展为共享上游容量的多接收端分配。每端声明保底 `guarantee` 与期望上限 `limit`（`0 ≤ guarantee ≤ limit`），分配口径为：

1. 先判定全部保底能否同时满足（联合最大可保量等于保底合计）。
2. 保底可行时在保底之上最大化总送达，实收始终为整数且不低于保底、不超过上限。
3. 总送达并列的方案之间，按各端保底以上实收占保底以上需求的比例 `(实收-保底)/(上限-保底)` 升序排列，取字典序最大的那列比例；保底等于上限的端不参与比例比较。比例仍并列时按节点与边标识顺序确定性地选定一个方案。

保底不可同时满足时，返回联合可保上限 `joint_max`、缺口 `deficit`、瓶颈割 `bottleneck`（源侧、容量、割外接收端）与各端独行上限 `solo_max`：`unreachable` 列出独行也达不到保底的端（单端根本不可达）；各端独行均可达而联合不足时，瓶颈割展示共享边卡住的位置。

以合成样例**分潮池**为例：`s→u1→{ra,rb}` 与 `s→u2→{rc,rd}` 两条干路容量均为 5，接收端 `ra` 保底 2 上限 3、`rb` 保底 1 上限 4、`rc` 与 `rd` 保底 0 上限 5。保底合计 3 可行，总送达最大为 10。连续水位均摊会给四端各 2.5，必须整数取整；干路 `trunk-1` 上 `(ra,rb)=(2,3)` 与 `(3,2)` 同吞吐（合计 5），比例列分别为 `[0, 2/3]` 与 `[1/3, 1]`，字典序选定 `(3,2)`；干路 `trunk-2` 上 `(rc,rd)=(2,3)` 与 `(3,2)` 的比例列都是 `[2/5, 3/5]`，真正并列，按节点标识顺序选定 `rc=2`、`rd=3`。最终实收 `(ra,rb,rc,rd)=(3,2,2,3)`，比例梯 `[rb=1/3, rc=2/5, rd=3/5, ra=1]`，逐边流随结果返回。

## 验证

```sh
python3 -m compileall -q fluxsluice examples
python3 -m examples.walk all
```

`python3 -m examples.walk replay` 可单独检查改道梯的反向增广，`python3 -m examples.walk allocate` 检查分潮池的多端分配与两类保底失败。其余名称通过 `python3 -m examples.walk --help` 查看。检查使用临时目录和回环 HTTP 服务，保留用户图目录。`python3 -m examples.fuzz_allocate 500` 在随机小图上穷举全部送达向量，独立核对保底判定、最大总量与比例字典序。正式自动化测试套件延后。
