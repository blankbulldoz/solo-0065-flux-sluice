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
- **平行承诺**演示带逐边最低承诺的求解：两条平行边和相向边各有身份，撤流只能撤到各自下限，未列承诺的边沿零下限。**守恒缺口**的源汇在原图上可达，但内部节点 `a` 的入边承诺超过其全部出边容量，求解返回可独立核验的冲突见证。

## 最低承诺

`bounded-solve` 在封存图上接收逐边最低承诺，缺省边按零下限处理。承诺只引用现有边身份，每条边的下限须为不超过其容量的整数；即使每条边自身区间合法，联合后无法守恒时仍判不可行。

- 可行时返回最大**净输送**、落在 `[最低承诺, 容量]` 内的逐边流和夹紧的承诺割。承诺割容量按“出边容量和 − 入边最低承诺和”计算，与净输送相等，核验器独立重算上下界与守恒。
- 不可行时返回 Hoffman 冲突见证：一个非空节点集，其入边最低承诺和严格大于出边容量和。见证可以只含内部节点（局部守恒缺口），核验只需原图、承诺和见证节点。
- `bounded-certificate` 与 `bounded-verify` 交接两种证书：`fluxsluice-bounded/1`（可行，含最优流与割）和 `fluxsluice-bounded-conflict/1`（不可行，含冲突见证）。另一实例无需原目录即可核验并封存图。
- 不带承诺的图、求解结果和原 `fluxsluice-optimum/1` 证书口径完全不变；空承诺列表与零下限结果和原最大流逐边一致。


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
| `bounded-solve` | POST | `id, commitments`，带最低承诺的最大净流或冲突见证 |
| `bounded-certificate` | POST | `id, commitments`，承诺最优或承诺冲突交接证书 |
| `bounded-verify` | POST | 完整承诺证书，独立核验流与割或冲突见证并封存图 |

`commitments` 是 `[{"edge": "边身份", "minimum": 整数}]` 列表，边身份须属于该图且不重复，`minimum` 为 0 到该边容量的整数；未列出的边按零下限。`sample` 返回额外附带该样例的配套 `commitments`（没有则为空列表）。

## 验证

```sh
python3 -m compileall -q fluxsluice examples
python3 -m examples.walk all
```

`python3 -m examples.walk replay` 可单独检查改道梯的反向增广。其余名称通过 `python3 -m examples.walk --help` 查看。检查使用临时目录和回环 HTTP 服务，保留用户图目录。正式自动化测试套件延后。
