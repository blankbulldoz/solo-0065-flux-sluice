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
- “下载当前断点的未完证据”按当前回放步签发 `fluxsluice-handoff/1`：携带原图与地址、断点、逐步增广弧（含反向撤流）、断点可行流、候选割和当时的下界/上界。空目录实例核验时独立重放断点前缀并重算上下界；下界未夹到上界时显示区间而非报错。“从断点接续计算”热启求解，续算步号紧接断点，撤流边身份与全新求解一致。只改断点、逐边流或换成别的图的证据都会被拒绝。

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
| `handoff` | POST | `id, breakpoint, source_side`，`fluxsluice-handoff/1` 断点交接证据 |
| `verify` | POST | 完整证书或交接证据，返回核验值、界区间、割与封存图地址 |
| `resume` | POST | 交接证据，核验后从断点热启，返回接续步号、续算增广路与终局流 |

## 验证

```sh
python3 -m compileall -q fluxsluice examples
python3 -m examples.walk all
```

`python3 -m examples.walk replay` 可单独检查改道梯的反向增广。其余名称通过 `python3 -m examples.walk --help` 查看。检查使用临时目录和回环 HTTP 服务，保留用户图目录。`handoff` 在空目录实例独立核验未完证据与完整旧证书，并演示改断点、逐边流或换图均被拒绝；`resume` 核对热启续算步号与撤流身份。正式自动化测试套件延后。
