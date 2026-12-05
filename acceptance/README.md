# 矩渠自动验收：最大流证书 × 增广回放互证

本目录是一套**只用 Python 标准库**、可在干净目录运行的独立自动验收。
它不导入求解器或证据模块当裁判，而是：

1. 用全量枚举的小整数网络建立**独立最优值参照**（枚举每条边
   `0..capacity` 的全部流量向量 + 枚举全部源侧子集割）；
2. 经 README 公布的公开 HTTP 接口（`/sluice/v1/`）装载网络、求解、
   逐帧回放、边探针、分解、签发与核验证书；
3. 对每一项结论做独立复算，并把差异归类到
   `optimum`（最优值）、`certificate`（证书判定）、
   `transition`（某帧转移）三类之一。

## 运行

在仓库根目录（或任意目录，脚本会自行定位仓库根）执行：

```sh
python3 -m acceptance                 # 全部用例，详细输出
python3 acceptance/run_acceptance.py  # 同上，任意 cwd 均可
sh acceptance/run.sh                  # 便携壳入口
python3 -m acceptance --quiet         # 只打印用例摘要与失败项
python3 -m acceptance --case identity-swap            # 单个用例
python3 -m acceptance --case two-min-cuts,alt-flows  # 多个用例
python3 -m acceptance --list          # 列出用例
python3 -m acceptance --base-url http://127.0.0.1:8846  # 复用已启动服务
python3 -m unittest acceptance.test_acceptance -v      # 标准库 unittest 入口
```

退出码：全部检查通过为 `0`，任一检查失败为 `1`。运行会自建两个回环
HTTP 实例（主实例与“另一空目录实例”），各自使用一次性临时图目录，
不读写 `.fluxsluice-data`，无需安装依赖，Python 3.10+。

## 用例与专项覆盖

| key | 网络要点 | 独立参照锁定的事实 |
| --- | --- | --- |
| `two-min-cuts` | 双闸菱形（4 条单位边） | 最优值 2；**4 个最小割**（含 `{s}` 与 `{s,a}`）都合法；最优流唯一 |
| `alt-flows` | 菱形 + `a→b`/`b→a` 相向边对 | 最优值 2；**2 个最小割**；枚举恰有 **2 个同值不同合法流**（差 1 单位环流） |
| `parallel-opposite` | `m→n` 两条平行边 `pa/pb` + 相向原边 `opp: n→m` | 平行边组与相向原边对同时存在；最优值 2；8 个最优流 |
| `identity-swap` | `main s→a(4)` + 两条平行出边 `lane-fast(3)`/`lane-slow(1)` | 最优值 4；唯一最优流 `{main:4, lane-fast:3, lane-slow:1}`；把两条边的流量身份互换后 `lane-slow` 收到 3 超过容量 1 |
| `disconnected` | 无边断开图 | 最优值 0；所有源侧都是容量 0 的最小割；零流证书可跨实例核验 |
| `sample-ladder` | 现有样例·改道梯 | 最优值 2；回放第 2 帧含 `e3` 的 `direction=-1` 撤流动作 |
| `sample-corridor` | 现有样例·相向廊 | 平行边、相向原边、零容量边；最优值 4；枚举到 3 个最优流（含带 `way-2/way-back` 环流的替代流） |
| `sample-sand` | 现有样例·砂纹分流 | 8 边 5 节点、272,160 个流向量全枚举；最优值 10；唯一最小割 `{s,a,b,c}` |

断言**不依赖实现返回的唯一割或唯一流**来判定证书：签发证书的源侧必须
落在枚举得到的**全部**最小割集合中；运行器还会用枚举到的另一个最小割
和/或另一个最优流手工构造证书，要求在全新实例上被 `/verify` 接受。

## 每个用例核对什么

- **最优值（`optimum`）**：`/solve` 的 `value` 与 `cut.capacity` 都等于
  枚举最优值；求解器源侧是枚举最小割之一；公开割的 `outgoing/incoming`
  名单与容量按方向独立重算一致；终局逐边流通过容量界与内部守恒校验。
- **帧转移（`transition`）**：对 `step=0..N` 每一帧校验结构标志、
  逐边守恒与帧值；第 `k` 帧的 `step.path` 给出带符号边动作
  （`direction × units`，`+1` 沿原边、`-1` 反向），把这些动作作用在
  **第 `k-1` 帧的公开 flow** 上，逐边重建第 `k` 帧并精确比对；同时核对
  动作在前帧上不越界、帧值增量等于 `units`、终帧等于 `/solve`。
  另对每条边、每一帧调用 `/edge`，核对正向残量 `cap-flow`、反向残量
  `flow` 且弧身份回指同一原边。
- **证书判定（`certificate`）**：对签发证书、枚举替代证书和一组伪造
  证书（换错边身份、篡改图地址、标称值 +1、删除流键、换成非最小割或
  含汇点的非法割）分别给出**独立裁判结论**，并与全新空目录实例上
  `POST /verify` 的 HTTP 结论（200 `valid:true` 或 422）逐张比对；
  接受的证书还要能经 `/document` 从封存目录读回完整原图。
- **支撑检查**：`/graph` 导入、数组顺序无关地址、规范 sha256 地址、
  `/decompose` 路径与环逐边合回原流；用例自身的覆盖性质门
  （最小割数量、最优流数量、平行/相向拓扑、反向动作）。

## 结果与可复算输入

默认写入仓库下 `acceptance-results/run-<时间戳>-<pid>/`（已被
`.gitignore` 忽略）；`--out DIR` 可指定目录。每次运行保留：

- `report.json`：全部检查项、分组计数与三类差异清单（机器可读）；
- `report.md`：中文明细报告，失败项带期望值/实际值与首处帧差异
  （帧号、边身份、前帧值、重建值、公开后帧值）；
- `cases/<key>/input.json`：提交的图文档、规范化图与图地址；
- `cases/<key>/reference.json`：枚举参照（最优值、全部最小割、最优流、
  枚举计数、拓扑特征）；
- `cases/<key>/solve.json`、`replay.json`、`edge_probes.json`、
  `certificates.json`：公开接口的完整观测，含每张真伪证书的独立判定
  与 `/verify` 状态/错误体。

用固定用例 key 重跑同一命令即可复算；网络输入是代码中固定的小整数，
不依赖随机种子或实现的选择顺序。

## 变异自检记录

本套件在交付前用临时变异验证过判别力（变异均已还原，生产代码无改动）：

- 删除 `evidence/balance.py` 的容量界检查后，`identity-swap` 的换身份
  伪证书被 `/verify` 错误接受 → 套件以退出码 1 报告
  `certificate/verify-rejects-forged-swap-lane-fast-lane-slow`；
- 把 `engine/replay.py` 投影动作量取反后，仅 `transition` 组 5 项失败，
  精确给出 `@frame=k edge=<id>` 的重建差异，而 `optimum`/`certificate`
  全部通过；
- 把 `engine/solve.py` 返回值加 1 后，根因检查
  `optimum/solve-value-vs-enumeration` 报告期望 2 实际 3，并列出证书与
  终帧的级联差异。
