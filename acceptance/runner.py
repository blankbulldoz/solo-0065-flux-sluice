"""验收执行器：枚举参照 × 公开接口 × 证书/回放互证。

每个用例依次经过：

1. 经 ``POST /sample`` 或 ``POST /graph`` 装载固定输入（并核对顺序无关
   地址）；
2. 用 :mod:`acceptance.oracle` 的全量枚举得到独立最优值、全部最小割、
   全部最优流；
3. ``POST /solve``：核对最优值、割容量、割方向、源侧属于枚举最小割集合、
   终局逐边守恒；
4. ``POST /replay`` 逐帧：结构标志、逐边守恒、**用上一帧 flow 与本帧
   step 的带符号边动作重建本帧 flow**、增量值；并经 ``POST /edge``
   逐边核对两向残量；最后核对终帧与 solve 一致；
5. ``POST /decompose``：路径/环逐边合回同一流；
6. ``POST /certificate`` 签发后，先用独立裁判判定，再在**另一个空目录
   实例**上 ``POST /verify``，要求两种结论一致；再用枚举到的不同合法
   流/割手工构造替代证书要求被接受；
7. 对换错边身份等定向伪造证书，要求独立裁判与公开核验都拒绝。

所有差异都带 ``group`` 标签：``optimum``（最优值）、``certificate``
（证书判定）、``transition``（某帧转移），另有 ``interface`` /
``evidence`` / ``harness`` 支撑类。结果落盘为 report.json/report.md 与
每用例的输入、参照、观测，保证可复算。
"""

from contextlib import ExitStack, contextmanager
import json
import os
import sys
import time
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory

from . import oracle
from .cases import CASES, CaseSpec, select_cases
from .client import Client, running_server

REPO_ROOT = Path(__file__).resolve().parent.parent

GROUP_LABELS = {
    "interface": "公开接口",
    "optimum": "最优值",
    "certificate": "证书判定",
    "transition": "帧转移",
    "evidence": "流量分解",
    "harness": "验收参照/环境",
}
FOCUS_GROUPS = ("optimum", "certificate", "transition")


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8")


def reverse_document(document):
    """反转 nodes/edges 数组顺序（内容不变，用于顺序无关地址核对）。"""
    return {
        "name": document["name"],
        "source": document["source"],
        "sink": document["sink"],
        "nodes": list(reversed(document["nodes"])),
        "edges": [dict(edge) for edge in reversed(document["edges"])],
    }


@contextmanager
def managed_clients(base_url):
    """主实例（可选复用外部服务）+ 一个全新空目录的独立核验实例。"""
    with ExitStack() as stack:
        if base_url:
            main_client = Client(base_url)
        else:
            main_dir = stack.enter_context(TemporaryDirectory(prefix="juqu-main-"))
            main_client, _ = stack.enter_context(running_server(main_dir))
        verify_dir = stack.enter_context(TemporaryDirectory(prefix="juqu-verify-"))
        verify_client, _ = stack.enter_context(running_server(verify_dir))
        yield main_client, verify_client


class CaseRunner:
    def __init__(self, spec, main, verify, case_dir, echo=None, verbose=True):
        self.spec = spec
        self.main = main
        self.verify = verify
        self.case_dir = Path(case_dir)
        self.echo = echo
        self.verbose = verbose
        self.checks = []
        self.artifacts = {}

    def emit(self, line=""):
        if self.echo:
            self.echo(line)

    def check(self, group, check_id, ok, detail="", expected=None, actual=None):
        record = {
            "group": group,
            "check": check_id,
            "ok": bool(ok),
            "detail": detail,
        }
        if expected is not None:
            record["expected"] = expected
        if actual is not None:
            record["actual"] = actual
        self.checks.append(record)
        marker = "PASS" if ok else "FAIL"
        if self.verbose or not ok:
            self.emit(f"    [{marker}] {GROUP_LABELS.get(group, group)}/{check_id}"
                      + (f" — {detail}" if detail else ""))
        return record

    # ------------------------------------------------------------------
    def run(self):
        spec = self.spec
        self.case_dir.mkdir(parents=True, exist_ok=True)
        self.emit(f"\n▶ 用例 {spec.key}《{spec.title}》 标签={','.join(spec.tags)}")
        try:
            graph, graph_id = self._load_graph()
            ref = self._reference(graph)
            sol, frames = self._solve_and_replay(graph, graph_id, ref)
            self._decompose(graph, graph_id, sol)
            cert_variants = self._certificates(graph, graph_id, ref, sol, frames)
            self.artifacts = {
                "input": "cases/%s/input.json" % spec.key,
                "reference": "cases/%s/reference.json" % spec.key,
                "solve": "cases/%s/solve.json" % spec.key,
                "replay": "cases/%s/replay.json" % spec.key,
                "edge_probes": "cases/%s/edge_probes.json" % spec.key,
                "certificates": "cases/%s/certificates.json" % spec.key,
            }
        except Exception as exc:  # 单例异常不影响其它用例，且必须能定位
            self.check("harness", "case-exception", False,
                       f"用例执行抛出未预期异常: {type(exc).__name__}: {exc}",
                       actual=traceback.format_exc(limit=6))
            write_json(self.case_dir / "error.txt", traceback.format_exc())

        passed = sum(1 for c in self.checks if c["ok"])
        failed = len(self.checks) - passed
        self.emit(f"  · 用例 {spec.key} 完成：{passed} 通过 / {failed} 失败")
        return {
            "key": spec.key,
            "title": spec.title,
            "tags": list(spec.tags),
            "source": spec.source,
            "checks": self.checks,
            "passed": passed,
            "failed": failed,
            "artifacts": self.artifacts,
        }

    # ------------------------------------------------------------------
    def _load_graph(self):
        spec = self.spec
        if spec.source == "sample":
            resp = self.main.call("sample", {"sample": spec.sample})
            graph = resp["graph"]
            graph_id = resp["id"]
            write_json(self.case_dir / "input.json", {
                "case": spec.key, "source": "sample", "sample": spec.sample,
                "request": {"sample": spec.sample},
                "graph": graph, "graph_id": graph_id})
            self.check("interface", "sample-load", isinstance(graph, dict)
                       and graph.get("edges") is not None,
                       f"GET 样例索引后 POST sample={spec.sample} 成功，"
                       f"地址 {graph_id[:16]}…")
        else:
            document = spec.graph
            resp = self.main.call("graph", document)
            graph = resp["graph"]
            graph_id = resp["id"]
            write_json(self.case_dir / "input.json", {
                "case": spec.key, "source": "graph",
                "request_document": document,
                "normalized_graph": graph, "graph_id": graph_id})
            self.check("interface", "graph-ingest",
                       graph_id == oracle.canonical_graph_id(graph),
                       f"POST /graph 接收固定输入并返回规范化图，地址 {graph_id[:16]}…",
                       expected=oracle.canonical_graph_id(graph), actual=graph_id)

        canon = oracle.canonical_graph_id(graph)
        self.check("interface", "content-address-sha256", canon == graph_id,
                   "公开 id 等于规范化图 JSON 的 sha256",
                   expected=canon, actual=graph_id)

        reversed_resp = self.main.call("graph", reverse_document(graph))
        self.check("interface", "order-invariant-address",
                   reversed_resp["id"] == graph_id,
                   "把 nodes/edges 数组整体反转后重新导入，内容地址不变"
                   "（排序只按标识，与数组顺序无关）",
                   expected=graph_id, actual=reversed_resp["id"])
        return graph, graph_id

    # ------------------------------------------------------------------
    def _reference(self, graph):
        ref = oracle.enumerate_reference(graph)
        write_json(self.case_dir / "reference.json", ref)
        spec = self.spec

        self.check("harness", "oracle-self-consistency",
                   ref["oracle_consistent"],
                   f"独立参照自检：{ref['enumeration_note']}；"
                   f"枚举最大流值={ref['optimum']}，枚举最小割容量="
                   f"{ref['min_cut_capacity']}，二者必须相等",
                   expected=ref["min_cut_capacity"], actual=ref["optimum"])

        if spec.hand_optimum is not None:
            self.check("harness", "hand-optimum-cross-check",
                       ref["optimum"] == spec.hand_optimum,
                       f"人工按网络结构复算最优值={spec.hand_optimum}，"
                       f"全量枚举={ref['optimum']}",
                       expected=spec.hand_optimum, actual=ref["optimum"])

        self.check("harness", "coverage-two-min-cuts",
                   len(ref["min_cuts"]) >= spec.min_cuts_at_least,
                   f"枚举到 {len(ref['min_cuts'])} 个最小割：{ref['min_cuts']}",
                   expected=f">= {spec.min_cuts_at_least} 个最小割",
                   actual=len(ref["min_cuts"]))
        self.check("harness", "coverage-distinct-max-flows",
                   ref["max_flow_count"] >= spec.distinct_max_flows_at_least,
                   f"枚举到 {ref['max_flow_count']} 个同值最优流"
                   f"（保留前 {len(ref['max_flows'])} 个）",
                   expected=f">= {spec.distinct_max_flows_at_least} 个最优流",
                   actual=ref["max_flow_count"])

        feat = ref["topology"]
        if spec.require_parallel:
            self.check("harness", "coverage-parallel-edges",
                       bool(feat["parallel_groups"]),
                       f"拓扑中存在同 tail/head 的平行边组："
                       f"{feat['parallel_groups']}")
        if spec.require_opposite:
            self.check("harness", "coverage-opposite-edges",
                       bool(feat["opposite_pairs"]),
                       f"拓扑中存在相向原边对：{feat['opposite_pairs']}")
        return ref

    # ------------------------------------------------------------------
    def _solve_and_replay(self, graph, graph_id, ref):
        spec = self.spec
        sol = self.main.call("solve", {"id": graph_id})
        write_json(self.case_dir / "solve.json", sol)
        ids = oracle.edge_ids(graph)

        for field_name in ("value", "flow", "source_side", "cut", "step_count"):
            self.check("interface", f"solve-has-{field_name}",
                       field_name in sol, f"/solve 返回含 {field_name} 字段")

        # --- 最优值：与独立枚举对照 -------------------------------------
        self.check("optimum", "solve-value-vs-enumeration",
                   sol.get("value") == ref["optimum"],
                   f"公开 /solve 的最大流值={sol.get('value')}；"
                   f"全量枚举独立最优值={ref['optimum']}",
                   expected=ref["optimum"], actual=sol.get("value"))

        cut = sol.get("cut") or {}
        self.check("optimum", "solve-cut-capacity-vs-enumeration",
                   cut.get("capacity") == ref["optimum"],
                   f"/solve 所附割容量={cut.get('capacity')}；"
                   f"枚举最小割容量={ref['min_cut_capacity']}",
                   expected=ref["optimum"], actual=cut.get("capacity"))
        self.check("optimum", "solve-value-equals-own-cut",
                   sol.get("value") == cut.get("capacity"),
                   f"求解输出内部：值 {sol.get('value')} == 割容量 "
                   f"{cut.get('capacity')}")

        value, problems = oracle.validate_flow(graph, sol.get("flow", {}))
        terminal_conservation_ok = not problems and value == sol.get("value")
        if problems:
            terminal_detail = "；".join(problems)
        elif value == sol.get("value"):
            terminal_detail = f"终局逐边流通过独立守恒/界校验，净值={value}"
        else:
            terminal_detail = (f"终局逐边流自身合法，但独立复算净值={value} "
                               f"与 solve.value={sol.get('value')} 不一致")
        self.check("optimum", "terminal-flow-per-edge-conservation",
                   terminal_conservation_ok, terminal_detail,
                   expected=sol.get("value"), actual=value)

        side_ok, side_reason = oracle.legal_source_side(
            graph, sol.get("source_side"))
        self.check("optimum", "solve-source-side-contract", side_ok,
                   side_reason or "求解器源侧含源、排汇、节点不重复且均在图内")
        if side_ok:
            independent_cut = oracle.cut_report(graph, sol["source_side"])
            self.check("optimum", "cut-direction-outgoing-lists",
                       sorted(cut.get("outgoing", []))
                       == sorted(independent_cut["outgoing"]),
                       f"公开 cut.outgoing={cut.get('outgoing')}；"
                       f"按方向独立重算={independent_cut['outgoing']}（只计 "
                       f"tail∈源侧→head∉源侧 的原边）")
            self.check("optimum", "cut-direction-incoming-lists",
                       sorted(cut.get("incoming", []))
                       == sorted(independent_cut["incoming"]),
                       f"公开 cut.incoming={cut.get('incoming')}；"
                       f"独立重算入边={independent_cut['incoming']}（入边只旁列"
                       f"，不进容量上界）")
            self.check("optimum", "cut-direction-capacity-sum",
                       cut.get("capacity") == independent_cut["capacity"],
                       f"割容量按出边容量求和={independent_cut['capacity']}")
            side_set = frozenset(sol["source_side"])
            in_enumerated = any(frozenset(mc) == side_set
                                for mc in ref["min_cuts"])
            self.check("optimum", "solve-cut-belongs-to-enumerated-mincuts",
                       in_enumerated,
                       f"求解器终局源侧 {sol['source_side']} 落在枚举得到的 "
                       f"{len(ref['min_cuts'])} 个最小割集合内；"
                       "判定不依赖实现恰好返回哪一个割",
                       expected="源侧 ∈ 枚举最小割集合",
                       actual=sol["source_side"])
            self.check("interface", "solve-cut-side-echo",
                       cut.get("source_side") == sorted(sol["source_side"]),
                       "solve.cut.source_side 与 solve.source_side 一致")

        # 唯一最优流的用例：求解终局流应与枚举的唯一最优流向一致
        if ref["max_flow_count"] == 1:
            self.check("optimum", "unique-optimum-flow-matches-enumeration",
                       sol.get("flow") == ref["max_flows"][0],
                       "该网络枚举只有一个最优流，求解终局逐边流与之完全一致"
                       "（仅作互证；证书正确性不依赖此唯一性）")

        # --- 回放帧链：带符号动作逐帧重建 ------------------------------
        total_steps = sol.get("step_count", 0)
        frames = []
        for step_index in range(total_steps + 1):
            frame = self.main.call("replay",
                                   {"id": graph_id, "step": step_index})
            frames.append(frame)
        write_json(self.case_dir / "replay.json", frames)

        saw_reverse_action = False
        for k, frame in enumerate(frames):
            self._check_frame(graph, graph_id, frames, k)
            if k >= 1:
                path = (frame.get("step") or {}).get("path") or []
                if any(arc.get("direction") == -1 for arc in path):
                    saw_reverse_action = True

        self.check("transition", "final-frame-equals-solve",
                   frames[-1].get("flow") == sol.get("flow")
                   and frames[-1].get("value") == sol.get("value"),
                   f"第 {total_steps} 帧（final=true）的逐边流与值和 "
                   "/solve 终局解一致")

        if spec.require_reverse_step:
            self.check("harness", "coverage-reverse-augmentation",
                       saw_reverse_action,
                       "回放链中至少一帧含 direction=-1 的带符号撤流动作"
                       "（改道梯第 2 步撤销 e3）")

        # --- 边探针：每边每帧的两向残量与帧流一致 -----------------------
        probe_records = []
        probe_problems = []
        call_count = 0
        for k, frame in enumerate(frames):
            for edge in graph["edges"]:
                probe = self.main.call("edge", {
                    "id": graph_id, "step": k, "edge": edge["id"]})
                call_count += 1
                eid = edge["id"]
                frame_flow = frame["flow"].get(eid)
                if probe.get("flow") != frame_flow:
                    probe_problems.append(
                        f"step={k} edge={eid}: probe.flow="
                        f"{probe.get('flow')} != 帧流 {frame_flow}")
                if probe.get("capacity") != edge["capacity"]:
                    probe_problems.append(
                        f"edge={eid}: probe.capacity="
                        f"{probe.get('capacity')} != 原图容量 "
                        f"{edge['capacity']}")
                arcs_by_dir = {arc.get("direction"): arc for arc in probe.get("arcs", [])}
                forward = arcs_by_dir.get(1)
                backward = arcs_by_dir.get(-1)
                if forward is None or backward is None:
                    probe_problems.append(f"step={k} edge={eid}: 缺少两向残量弧")
                    continue
                if forward.get("remaining") != edge["capacity"] - frame_flow:
                    probe_problems.append(
                        f"step={k} edge={eid}: 正向残量 "
                        f"{forward.get('remaining')} != cap-flow "
                        f"{edge['capacity'] - frame_flow}")
                if backward.get("remaining") != frame_flow:
                    probe_problems.append(
                        f"step={k} edge={eid}: 反向残量 "
                        f"{backward.get('remaining')} != flow {frame_flow}")
                if forward.get("edge") != eid or backward.get("edge") != eid:
                    probe_problems.append(
                        f"step={k} edge={eid}: 残量弧边身份未回指原边")
                probe_records.append({"step": k, "edge": eid, "probe": probe})
        write_json(self.case_dir / "edge_probes.json", {
            "calls": call_count, "problems": probe_problems, "records": probe_records})
        self.check("transition", "edge-probe-two-direction-residuals",
                   not probe_problems,
                   f"对 {len(graph['edges'])} 条边 × {len(frames)} 帧共 "
                   f"{call_count} 次 /edge 探针，两向残量均满足 "
                   f"正向=cap-flow、反向=flow 且回指同一原边身份"
                   if not probe_problems else "；".join(probe_problems[:5]),
                   actual=f"{len(probe_problems)} 处不一致")

        return sol, frames

    def _check_frame(self, graph, graph_id, frames, k):
        frame = frames[k]
        ids = oracle.edge_ids(graph)
        self.check("transition", f"frame-{k}-index-echo",
                   frame.get("index") == k,
                   f"replay step={k} 返回 index={frame.get('index')}")
        self.check("transition", f"frame-{k}-total-steps",
                   frame.get("total_steps") == frames[-1].get("total_steps"),
                   f"每帧 total_steps={frame.get('total_steps')}")
        self.check("transition", f"frame-{k}-final-flag",
                   frame.get("final") == (k == len(frames) - 1),
                   f"frame {k} final={frame.get('final')}（期望 "
                   f"{k == len(frames) - 1}）")

        value, problems = oracle.validate_flow(graph, frame.get("flow", {}))
        frame_conservation_ok = not problems and value == frame.get("value")
        if problems:
            frame_detail = "；".join(problems)
        elif value == frame.get("value"):
            frame_detail = (f"第 {k} 帧逐边流合法，净值={value} 与 "
                            f"frame.value={frame.get('value')} 一致")
        else:
            frame_detail = (f"第 {k} 帧逐边流自身合法，但独立复算净值={value} "
                            f"与 frame.value={frame.get('value')} 不一致")
        self.check("transition", f"frame-{k}-per-edge-conservation",
                   frame_conservation_ok, frame_detail,
                   expected=frame.get("value"), actual=value)

        if k == 0:
            zero_ok = frame.get("step") is None and frame.get("value") == 0 \
                and all(frame.get("flow", {}).get(eid) == 0 for eid in ids)
            self.check("transition", "frame-0-is-zero-base", zero_ok,
                       "步 0 为起始状态：step=null、value=0、所有边流量 0")
            return

        previous = frames[k - 1]
        step = frame.get("step") or {}
        units = step.get("units")
        path = step.get("path") or []
        rebuilt = dict(previous.get("flow", {}))
        action_problems = []

        if type(units) is not int or isinstance(units, bool) or units <= 0:
            action_problems.append(f"本帧 units 非法: {units!r}")
        if not path:
            action_problems.append("本帧 step.path 为空")

        for arc in path:
            eid = arc.get("edge")
            direction = arc.get("direction")
            edge = next((e for e in graph["edges"] if e["id"] == eid), None)
            if edge is None:
                action_problems.append(f"动作引用图中不存在的边身份 {eid!r}")
                continue
            if direction not in (1, -1):
                action_problems.append(f"边 {eid} 动作方向非法: {direction!r}")
                continue
            if direction == 1:
                endpoint_ok = (arc.get("tail") == edge["tail"]
                               and arc.get("head") == edge["head"])
            else:
                endpoint_ok = (arc.get("tail") == edge["head"]
                               and arc.get("head") == edge["tail"])
            if not endpoint_ok:
                action_problems.append(
                    f"带符号动作边身份/端点错位: arc={arc.get('tail')}->"
                    f"{arc.get('head')} d={direction}，原边 {eid} 为 "
                    f"{edge['tail']}->{edge['head']}")
            delta = direction * units
            rebuilt[eid] = rebuilt.get(eid, 0) + delta

        bounds_problems = []
        for edge in graph["edges"]:
            new_value = rebuilt.get(edge["id"])
            if type(new_value) is not int or new_value < 0 \
                    or new_value > edge["capacity"]:
                bounds_problems.append(
                    f"边 {edge['id']} 经动作重建后流量 {new_value} "
                    f"越界 [0,{edge['capacity']}]（动作对前一帧不可执行）")

        mismatches = []
        for eid in ids:
            before = previous.get("flow", {}).get(eid)
            after_published = frame.get("flow", {}).get(eid)
            after_rebuilt = rebuilt.get(eid)
            if after_rebuilt != after_published:
                mismatches.append({
                    "edge": eid, "before": before,
                    "rebuilt_by_signed_actions": after_rebuilt,
                    "published_frame": after_published})

        chain_ok = not action_problems and not bounds_problems and not mismatches
        detail_parts = []
        if action_problems:
            detail_parts.append("动作问题: " + "；".join(action_problems))
        if bounds_problems:
            detail_parts.append("越界: " + "；".join(bounds_problems))
        if mismatches:
            first = mismatches[0]
            detail_parts.append(
                f"首处帧转移差异 @frame={k} edge={first['edge']}: "
                f"前帧={first['before']}，带符号动作重建="
                f"{first['rebuilt_by_signed_actions']}，公开后帧="
                f"{first['published_frame']}；全部差异={mismatches}")
        self.check("transition", f"frame-{k}-signed-action-rebuild",
                   chain_ok,
                   ("用本帧 step.path 的带符号边动作（direction×units）"
                    "作用于前一帧 flow，逐边重建结果与本帧完全一致，"
                    "且动作在前帧上满足容量/零界")
                   if chain_ok else " | ".join(detail_parts),
                   expected="rebuild(prev_frame, signed_actions) == current_frame.flow",
                   actual=f"{len(mismatches)} 条边不一致, "
                          f"{len(bounds_problems)} 处越界, "
                          f"{len(action_problems)} 个动作问题")

        value_increment_ok = frame.get("value") == previous.get("value") + units
        self.check("transition", f"frame-{k}-value-increment",
                   value_increment_ok,
                   f"帧值增量 {frame.get('value')} - {previous.get('value')} "
                   f"= {frame.get('value', 0) - previous.get('value', 0)}"
                   f" 应等于本帧增广量 units={units}",
                   expected=previous.get("value") + units,
                   actual=frame.get("value"))

    # ------------------------------------------------------------------
    def _decompose(self, graph, graph_id, sol):
        dec = self.main.call("decompose",
                             {"id": graph_id, "flow": sol["flow"]})
        ids = oracle.edge_ids(graph)
        restored = {eid: 0 for eid in ids}
        parts = list(dec.get("paths", [])) + list(dec.get("cycles", []))
        for part in parts:
            if type(part.get("units")) is not int or part["units"] <= 0:
                self.check("evidence", "decompose-positive-units", False,
                           f"分解项单位量非法: {part}")
            for eid in part.get("edges", []):
                if eid not in restored:
                    self.check("evidence", "decompose-known-edges", False,
                               f"分解引用未知边 {eid}")
                restored[eid] = restored.get(eid, 0) + part.get("units", 0)
        reassemble_ok = restored == sol["flow"]
        self.check("evidence", "decompose-reassembles-terminal-flow",
                   reassemble_ok and dec.get("value") == sol["value"],
                   f"/decompose 返回 {len(dec.get('paths', []))} 条路径、"
                   f"{len(dec.get('cycles', []))} 个环；逐边累加可合回终局流，"
                   f"分解值={dec.get('value')}，求解值={sol['value']}"
                   if reassemble_ok else
                   f"分解逐边合回={restored} != 终局流={sol['flow']}")

    # ------------------------------------------------------------------
    def _certificates(self, graph, graph_id, ref, sol, frames=None):
        spec = self.spec
        issued = self.main.call("certificate", {"id": graph_id})

        variants = []

        def add_variant(probe_id, cert, intent):
            our_valid, problems = oracle.judge_certificate(graph, cert, ref)
            status, body = self.verify.try_call("verify", cert)
            http_accepted = status == 200 and isinstance(body, dict) \
                and body.get("valid") is True
            variants.append({
                "id": probe_id, "intent": intent, "certificate": cert,
                "our_verdict": {"valid": our_valid, "problems": problems},
                "http_status": status, "http_body": body})
            return our_valid, status, body, http_accepted

        # 1) 实现签发的证书：独立裁判 + 全新实例公开核验
        issued_valid, issued_http, issued_body, issued_accepted = add_variant(
            "issued", issued, "实现 /certificate 签发的最优性证书")
        issued_problems = variants[-1]["our_verdict"]["problems"]
        self.check("certificate", "issued-cert-oracle-verdict",
                    issued_valid,
                    "独立裁判（格式/图地址/整数界/逐边守恒/割方向/值相等/"
                    "枚举最优）判定签发证书合法"
                    if issued_valid else
                    "独立裁判拒绝签发证书: " + "；".join(issued_problems),
                    expected="valid=true",
                    actual=variants[-1]["our_verdict"])
        self.check("certificate", "fresh-instance-accepts-issued",
                   issued_http == 200 and issued_accepted,
                   f"在全新空目录实例 POST /verify 签发证书 → HTTP "
                   f"{issued_http}，body={str(issued_body)[:240]}",
                   expected=200, actual=issued_http)
        if issued_http == 200 and issued_accepted:
            body = issued_body
            self.check("certificate", "verify-returned-optimum-and-cut",
                       body.get("value") == ref["optimum"]
                       and (body.get("cut") or {}).get("capacity") == ref["optimum"],
                       f"核验返回 value={body.get('value')}、"
                       f"cut.capacity={(body.get('cut') or {}).get('capacity')}，"
                       f"枚举参照={ref['optimum']}")
            document = self.verify.call("document", {"id": body["id"]})
            self.check("certificate", "verify-imports-full-graph",
                       document.get("graph") == issued.get("graph"),
                       "另一实例凭完整证书封存原图，/document 读回与证书内嵌图"
                       "逐字段一致（不依赖原目录）")
        self.check("certificate", "issued-cert-echoes-solve",
                   issued.get("value") == sol.get("value")
                   and issued.get("flow") == sol.get("flow")
                   and issued.get("source_side") == sol.get("source_side"),
                   "证书冻结的图地址、值、逐边流与源侧和 /solve 终局解一致")
        if frames is not None and frames:
            final_frame = frames[-1]
            self.check("certificate",
                       "issued-cert-flow-matches-final-replay-frame",
                       issued.get("flow") == final_frame.get("flow")
                       and issued.get("value") == final_frame.get("value"),
                       "证书冻结的逐边流/值与回放链最后一帧（final=true）"
                       "逐边一致：最大流证书与增广回放指向同一终局见证",
                       expected=final_frame.get("flow"),
                       actual=issued.get("flow"))

        # 2) 独立挑选的替代合法证书：不同最优流和/或不同最小割
        alt_flow = next((flow for flow in ref["max_flows"]
                         if flow != issued.get("flow")), None)
        alt_side = next((mc for mc in ref["min_cuts"]
                         if mc != issued.get("source_side")), None)
        chosen_flow = alt_flow if alt_flow is not None else issued["flow"]
        chosen_side = alt_side if alt_side is not None else issued["source_side"]
        alt_cert = {
            "format": oracle.CERTIFICATE_FORMAT,
            "graph": issued["graph"],
            "graph_id": issued["graph_id"],
            "value": ref["optimum"],
            "flow": chosen_flow,
            "source_side": chosen_side,
        }
        flow_differs = chosen_flow != issued.get("flow")
        side_differs = chosen_side != issued.get("source_side")
        alt_valid, alt_status, alt_body, alt_accepted = add_variant(
            "alternative", alt_cert,
            f"枚举参照构造的替代证书（流{'不同' if flow_differs else '相同'}，"
            f"割侧{'不同' if side_differs else '相同'}）")
        self.check("certificate", "alternative-cert-oracle-valid", alt_valid,
                   "替代流来自全量枚举的最优流集合，替代割来自枚举最小割集合；"
                   "独立裁判确认其为合法最优证书"
                   if alt_valid else
                   "替代证书竟被独立裁判拒绝: "
                   + "；".join(variants[-1]["our_verdict"]["problems"]))
        self.check("certificate", "fresh-instance-accepts-alternative-flow-cut",
                   alt_status == 200 and alt_accepted,
                   f"全新实例必须接纳与实现自选流/割不同的数学等价见证"
                   f"（flow_differs={flow_differs}, side_differs="
                   f"{side_differs}）；HTTP {alt_status}，"
                   f"body={str(alt_body)[:240]}",
                   expected=200, actual=alt_status)

        # 3) 通用结构性伪造
        structural = [
            ("forged-graph-id",
             {**issued, "graph_id": "0" * 64},
             "图地址篡改为 64 个 0"),
            ("forged-value-up",
             {**issued, "value": issued["value"] + 1},
             "标称值 +1 而流与割不变"),
        ]
        first_edge = graph["edges"][0]["id"] if graph["edges"] else None
        if first_edge is not None:
            dropped_flow = dict(issued["flow"])
            dropped_flow.pop(first_edge, None)
            structural.append(
                ("forged-drop-flow-key",
                 {**issued, "flow": dropped_flow},
                 f"从 flow 删除边 {first_edge} 的流量键"))
        if ref["non_min_cuts"]:
            bad_side = ref["non_min_cuts"][0]
            structural.append(
                ("forged-cut-nonmin",
                 {**issued, "source_side": bad_side},
                 f"把割换成枚举到的合法但非最小割 {bad_side}（容量 "
                 f"{oracle.cut_report(graph, bad_side)['capacity']} != "
                 f"最优 {ref['optimum']}），流与标称值不变"))
        structural.append(
            ("forged-cut-invalid-side",
             {**issued, "source_side": [graph["source"], graph["sink"]]},
             "源侧同时包含源点与汇点（非法割合同）"))

        for probe_id, cert, intent in structural:
            our_valid, status, body, accepted = add_variant(
                probe_id, cert, intent)
            self.check("certificate", f"verify-rejects-{probe_id}",
                       (not our_valid) and status == 422 and not accepted,
                       f"{intent}：独立裁判={'合法' if our_valid else '非法'}"
                       f"（{ '；'.join(variants[-1]['our_verdict']['problems'])[:220] }）；"
                       f"公开 /verify HTTP {status}"
                       f"（期望 422），错误体={str(body)[:160]}",
                       expected="独立判定非法 且 HTTP 422",
                       actual=f"our_valid={our_valid}, http={status}")

        # 4) 用例定向的换边身份等伪造
        for forgery in spec.forgeries:
            cert = json.loads(json.dumps(issued))
            if forgery.kind == "swap":
                a, b = forgery.edges
                cert["flow"] = dict(issued["flow"])
                cert["flow"][a], cert["flow"][b] = \
                    cert["flow"].get(b), cert["flow"].get(a)
                probe_id = f"forged-swap-{a}-{b}"
                intent = forgery.label
            elif forgery.kind == "graph_id":
                cert["graph_id"] = "0" * 64
                probe_id = "forged-specified-graph-id"
                intent = forgery.label
            elif forgery.kind == "value_up":
                cert["value"] = issued["value"] + 1
                probe_id = "forged-specified-value-up"
                intent = forgery.label
            elif forgery.kind == "drop_key":
                cert["flow"] = dict(issued["flow"])
                cert["flow"].pop(forgery.edge, None)
                probe_id = f"forged-specified-drop-{forgery.edge}"
                intent = forgery.label
            elif forgery.kind == "cut_nonmin":
                side = ref["non_min_cuts"][0] if ref["non_min_cuts"] \
                    else [graph["source"], graph["sink"]]
                cert["source_side"] = side
                probe_id = "forged-specified-cut"
                intent = forgery.label
            else:
                self.check("harness", f"unknown-forgery-{forgery.kind}", False,
                           f"cases.py 声明了未知伪造类型 {forgery.kind}")
                continue

            our_valid, status, body, accepted = add_variant(
                probe_id, cert, intent)
            if forgery.must_reject:
                self.check("harness", f"forgery-genuine-{probe_id}",
                           not our_valid,
                           "定向伪造必须被独立裁判认定为非法，专项覆盖才成立："
                           + ("；".join(variants[-1]["our_verdict"]["problems"])),
                           expected="our verdict = invalid",
                           actual="valid" if our_valid else "invalid")
            self.check("certificate", f"verify-rejects-{probe_id}",
                       status == 422 and not accepted,
                       f"{intent}：公开 /verify HTTP {status}"
                       f"（期望 422），错误体={str(body)[:200]}",
                       expected=422, actual=status)

        write_json(self.case_dir / "certificates.json", {
            "issued_certificate": issued,
            "alternative_certificate": alt_cert,
            "verification_probes": variants,
        })
        return variants


# ---------------------------------------------------------------------------
# 批量执行与报告
# ---------------------------------------------------------------------------

def build_markdown(report):
    lines = []
    lines.append("# 矩渠最大流证书 × 增广回放 自动验收报告")
    lines.append("")
    lines.append(f"- 运行时间：{report['started_at']} → {report['finished_at']}")
    lines.append(f"- Python：{report['python']}")
    lines.append(f"- 仓库根：`{report['repo_root']}`")
    lines.append(f"- 结果目录：`{report['out_dir']}`")
    lines.append(f"- 用例数：{report['case_count']}；检查项："
                 f"{report['total_checks']} 通过 / {report['failed']} 失败")
    lines.append("")
    lines.append("## 差异归类（重点三类）")
    lines.append("")
    lines.append("| 类别 | 含义 | 失败数 |")
    lines.append("| --- | --- | --- |")
    for group in FOCUS_GROUPS:
        counts = report["group_counts"].get(group, {"pass": 0, "fail": 0})
        lines.append(f"| {GROUP_LABELS[group]} (`{group}`) | "
                     f"{'独立最优值与 solve 不一致' if group == 'optimum' else '证书独立判定与 /verify 结论不一致或伪证被接受' if group == 'certificate' else '相邻回放帧无法由带符号动作重建'} | "
                     f"{counts['fail']} |")
    for group in ("interface", "evidence", "harness"):
        counts = report["group_counts"].get(group, {"pass": 0, "fail": 0})
        if counts["fail"]:
            lines.append(f"| {GROUP_LABELS[group]} (`{group}`) | 支撑/环境检查 | "
                         f"{counts['fail']} |")
    lines.append("")
    if report["ok"]:
        lines.append("**结论：全部验收检查通过——枚举最优值、证书判定与回放帧"
                     "转移三方互相印证。**")
    else:
        lines.append("**结论：验收发现差异，按类别定位如下：**")
        for group in FOCUS_GROUPS + ("interface", "evidence", "harness"):
            failures = report["focus_failures"].get(group, [])
            if failures:
                lines.append("")
                lines.append(f"### {GROUP_LABELS[group]}差异（{group}）")
                for item in failures:
                    lines.append(
                        f"- `{item['case']}` / `{item['check']}`：{item['detail']}")
    lines.append("")
    lines.append("## 用例明细")
    for case in report["cases"]:
        lines.append("")
        lines.append(f"### {case['key']} — {case['title']}")
        lines.append(f"标签：{', '.join(case['tags'])}；"
                     f"检查 {case['passed']} 通过 / {case['failed']} 失败")
        for check in case["checks"]:
            mark = "✅" if check["ok"] else "❌"
            lines.append(f"- {mark} `[{check['group']}]` `{check['check']}`"
                         + (f"：{check['detail']}" if check["detail"] else ""))
        lines.append("")
        lines.append(f"可复算输入与观测：`cases/{case['key']}/`"
                     "（input.json / reference.json / solve.json / "
                     "replay.json / edge_probes.json / certificates.json）")
    return "\n".join(lines) + "\n"


def run_all(out_dir, keys=None, base_url=None, echo=None, verbose=True):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    selected = select_cases(keys) if keys else list(CASES)
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    started_epoch = time.time()

    case_reports = []
    with managed_clients(base_url) as (main_client, verify_client):
        for spec in selected:
            runner = CaseRunner(
                spec, main_client, verify_client,
                out_dir / "cases" / spec.key, echo=echo, verbose=verbose)
            case_reports.append(runner.run())

    all_checks = [check for case in case_reports for check in case["checks"]]
    group_counts = {}
    for check in all_checks:
        bucket = group_counts.setdefault(
            check["group"], {"pass": 0, "fail": 0})
        bucket["pass" if check["ok"] else "fail"] += 1

    focus_failures = {group: [] for group in GROUP_LABELS}
    for case in case_reports:
        for check in case["checks"]:
            if not check["ok"]:
                focus_failures.setdefault(check["group"], []).append(
                    {"case": case["key"], "check": check["check"],
                     "detail": check["detail"],
                     "expected": check.get("expected"),
                     "actual": check.get("actual")})

    failed = sum(1 for check in all_checks if not check["ok"])
    finished = time.strftime("%Y-%m-%d %H:%M:%S")
    report = {
        "run_id": time.strftime("%Y%m%d-%H%M%S") + f"-{os.getpid()}",
        "started_at": started,
        "finished_at": finished,
        "duration_seconds": round(time.time() - started_epoch, 2),
        "python": sys.version.split()[0],
        "repo_root": str(REPO_ROOT),
        "out_dir": str(out_dir.resolve()),
        "base_url": base_url or "self-hosted loopback ephemeral servers",
        "case_count": len(case_reports),
        "total_checks": len(all_checks),
        "passed": len(all_checks) - failed,
        "failed": failed,
        "group_counts": group_counts,
        "focus_failures": focus_failures,
        "cases": case_reports,
        "ok": failed == 0,
    }
    write_json(out_dir / "report.json", report)
    (out_dir / "report.md").write_text(build_markdown(report), encoding="utf-8")
    return report
