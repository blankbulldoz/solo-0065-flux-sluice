import argparse
import json
from copy import deepcopy
from tempfile import TemporaryDirectory

from .requests import running


def orient(client):
    assert '<h1>容量图求解</h1>' in client.request('/')
    assert len(client.call('samples')) == 5
    assert client.sample('sand')['graph']['name'] == '砂纹分流'
    client.call('sample', {'sample': 'unknown'}, 404)
    return '样例可装载，未知样例已拒绝'


def ingest(client):
    known = client.sample('corridor')
    graph = known['graph']
    graph['edges'].reverse()
    graph['nodes'].reverse()
    assert client.call('graph', graph)['id'] == known['id']
    graph['edges'][0]['capacity'] = True
    client.call('graph', graph, 422)
    assert len(client.call('catalog')) == 1
    return '顺序归一化后地址相同，布尔容量已拒绝'


def restart(client, directory):
    original = client.sample()
    with running(directory) as reopened:
        assert reopened.call('document', {'id': original['id']}) == {
            'id': original['id'], 'graph': original['graph']}
        reopened.call('document', {'id': '0' * 64}, 404)
        assert reopened.call('catalog') == [{'id': original['id'], 'name': original['graph']['name']}]
    return '另一实例复用持久地址；缺失图返回 404'


def solve(client):
    key = client.sample()['id']
    output = client.call('solve', {'id': key})
    assert output['value'] == output['cut']['capacity'] == 2
    assert output['flow']['e3'] == 0 and output['step_count'] == 2
    graph = client.sample('corridor')['graph']
    graph['edges'] = []
    isolated = client.call('graph', graph)
    assert client.call('solve', {'id': isolated['id']})['value'] == 0
    return '改道梯最大流 2；断开图求解为 0'


def replay(client):
    data = {'id': client.sample()['id']}
    zero = client.call('replay', data | {'step': 0})
    first = client.call('replay', data | {'step': 1})
    final = client.call('replay', data | {'step': 2})
    assert zero['step'] is None and zero['value'] == 0
    assert first['flow']['e3'] == 1 and first['value'] == 1
    assert final['flow']['e3'] == 0 and final['final']
    assert any(arc['edge'] == 'e3' and arc['direction'] == -1 for arc in final['step']['path'])
    client.call('replay', data | {'step': 3}, 422)
    return '第 2 步撤销第 1 步原边 e3 的 1 单位流'


def edge(client):
    data = {'id': client.sample('corridor')['id'], 'step': 1}
    forward = client.call('edge', data | {'edge': 'way-1'})
    backward = client.call('edge', data | {'edge': 'way-back'})
    parallel = client.call('edge', data | {'edge': 'way-2'})
    assert [arc['remaining'] for arc in forward['arcs']] == [0, 2]
    assert [arc['remaining'] for arc in backward['arcs']] == [4, 0]
    assert [arc['remaining'] for arc in parallel['arcs']] == [3, 0]
    client.call('edge', data | {'edge': 'missing'}, 404)
    return '反向残量 2 与相反方向原始边容量 4 分列'


def decomposition(client):
    key = client.sample('corridor')['id']
    flow = {'s0': 4, 'way-1': 2, 'way-2': 3, 'way-back': 1, 'gate': 4, 'dry': 0}
    data = client.call('decompose', {'id': key, 'flow': flow})
    assert sum(part['units'] for part in data['paths']) == 4
    assert data['cycles'] == [{'edges': ['way-2', 'way-back'], 'units': 1}]
    restored = dict.fromkeys(flow, 0)
    for item in data['cycles'] + data['paths']:
        for edge_id in item['edges']:
            restored[edge_id] += item['units']
    assert restored == flow
    client.call('decompose', {'id': key, 'flow': flow | {'gate': 3}}, 422)
    return '逐边还原净输送和环流；不守恒输入已拒绝'


def cut(client):
    data = {'id': client.sample('corridor')['id']}
    report = client.call('cut', data | {'source_side': ['s', 'l']})
    assert report['capacity'] == 5 and report['incoming'] == ['way-back']
    assert report['outgoing'] == ['dry', 'way-1', 'way-2']
    client.call('cut', data | {'source_side': ['s', 't']}, 422)
    return '割容量只计正向跨割边，两条平行边分别计入'


def compare(client):
    key = client.sample('corridor')['id']
    edits = [{'edge': 'gate', 'capacity': 5}, {'edge': 'way-1', 'capacity': 3}]
    report = client.call('compare', {'id': key, 'edits': edits})
    assert (report['value_before'], report['value_after']) == (4, 5)
    assert client.call('compare', {'id': key, 'after': report['after']}) == report
    client.call('compare', {'id': key, 'edits': edits * 2}, 422)
    client.call('compare', {'id': key, 'after': client.sample()['id']}, 422)
    return '联合编辑重算为 5；封存副本可再次对照，异拓扑已拒绝'


def certificate(client):
    data = {'id': client.sample('corridor')['id']}
    first = client.call('certificate', data)
    assert first['graph_id'] == data['id'] and first == client.call('certificate', data)
    assert first['value'] == 4 and first['source_side'] == ['l', 'r', 's']
    client.call('certificate', {'id': '0' * 64}, 404)
    return '重复签发内容一致；缺失图无法签发'


def verify(client):
    cert = client.call('certificate', {'id': client.sample('corridor')['id']})
    shifted = deepcopy(cert)
    shifted['flow'] = {'s0': 4, 'way-1': 2, 'way-2': 3, 'way-back': 1, 'gate': 4, 'dry': 0}
    with TemporaryDirectory() as another, running(another) as fresh:
        assert fresh.call('catalog') == []
        assert fresh.call('verify', shifted)['valid']
        assert fresh.call('document', {'id': cert['graph_id']})['graph'] == cert['graph']
        fresh.call('verify', shifted | {'flow': shifted['flow'] | {'gate': 3}}, 422)
        fresh.call('verify', shifted | {'source_side': ['s']}, 422)
        fresh.call('verify', shifted | {'graph_id': '1' * 64}, 422)
    return '另一实例接受同值环流，拒绝不守恒、非最优割和错地址'


def target(client):
    data = {'id': client.sample()['id'], 'source_side': ['s'], 'requested': 2}
    assert client.call('target', data | {'step': 0})['status'] == 'open'
    assert client.call('target', data | {'step': 2})['status'] == 'reached'
    assert client.call('target', data | {'step': 1, 'requested': 3})['status'] == 'impossible'
    client.call('target', data | {'step': 1, 'requested': -1}, 422)
    return '以回放步与自选割分别见证达到、不可达、未决'


def bounded_pledge(client):
    sealed = client.sample('pledge')
    key = sealed['id']
    commitments = sealed['commitments']
    assert {item['edge'] for item in commitments} == {'feed', 'lane-1', 'exit', 'spill'}
    report = client.call('bounded-solve', {'id': key, 'commitments': commitments})
    assert report['feasible'] and 'conflict' not in report
    # 缺省边 lane-2、return-way 沿用零下限并出现在逐边口径里
    assert {row['edge'] for row in report['bounds']} == {
        edge['id'] for edge in sealed['graph']['edges']}
    for row in report['bounds']:
        edge = next(item for item in sealed['graph']['edges'] if item['id'] == row['edge'])
        assert 0 <= row['minimum'] <= row['capacity'] == edge['capacity']
    # 每条终局流都落在自身 [最低承诺, 容量] 区间
    for row in report['bounds']:
        assert row['minimum'] <= report['flow'][row['edge']] <= row['capacity']
    # 平行边 lane-1 有承诺 2，撤流只能撤到 2；零下限的 lane-2 可停在零
    assert report['flow']['lane-1'] >= 2 and report['flow']['lane-2'] >= 0
    cut = client.call('cut', {'id': key, 'source_side': report['source_side']})
    bounded_cut = sum(row['capacity'] for row in report['bounds']
                      if row['edge'] in cut['outgoing']) - sum(
        row['minimum'] for row in report['bounds'] if row['edge'] in cut['incoming'])
    assert report['value'] == bounded_cut
    # 同图零承诺的普通最大流不小于带承诺净输送
    assert client.call('solve', {'id': key})['value'] >= report['value']
    return '平行与相向边按各自下限兑现，净输送与承诺割上界夹紧'


def bounded_certificate(client):
    sealed = client.sample('pledge')
    payload = {'id': sealed['id'], 'commitments': sealed['commitments']}
    cert = client.call('bounded-certificate', payload)
    assert cert['format'] == 'fluxsluice-bounded/1' and cert['graph_id'] == sealed['id']
    with TemporaryDirectory() as another, running(another) as fresh:
        assert fresh.call('catalog') == []
        verdict = fresh.call('bounded-verify', cert)
        assert verdict['valid'] and verdict['feasible']
        assert verdict['value'] == cert['value']
        assert verdict['cut']['capacity'] == cert['value']
        # 核验成功后图被封存，承诺逐边带回
        assert fresh.call('document', {'id': cert['graph_id']})['graph'] == cert['graph']
        # 篡改逐边流破坏下界即被拒绝
        tampered = deepcopy(cert)
        tampered['flow']['lane-1'] = 0
        fresh.call('bounded-verify', tampered, 422)
        # 篡改割使其与净输送不等即被拒绝（['s','l'] 的承诺割上界大于净值）
        fresh.call('bounded-verify', cert | {'source_side': ['s', 'l']}, 422)
    return '承诺最优证书可在空实例独立核验，越界流与松割被拒绝'


def bounded_deadlock(client):
    sealed = client.sample('deadlock')
    key = sealed['id']
    commitments = sealed['commitments']
    # 源汇在原图上可达：普通最大流为正
    assert client.call('solve', {'id': key})['value'] > 0
    # 但每条边自身上下界都合法
    for item in commitments:
        edge = next(e for e in sealed['graph']['edges'] if e['id'] == item['edge'])
        assert 0 <= item['minimum'] <= edge['capacity']
    report = client.call('bounded-solve', {'id': key, 'commitments': commitments})
    assert not report['feasible'] and report['conflict']['deficit'] > 0
    conflict = report['conflict']
    # 见证落在无法守恒的内部节点 a：入边承诺 4，全部出边容量只有 2
    assert conflict['witness_nodes'] == ['a']
    assert conflict['incoming_minimum'] == 4 and conflict['outgoing_capacity'] == 2
    assert conflict['incoming'] == ['into-a']
    assert set(conflict['outgoing']) == {'a-to-b', 'out-a'}
    cert = client.call('bounded-certificate', {'id': key, 'commitments': commitments})
    assert cert['format'] == 'fluxsluice-bounded-conflict/1'
    with TemporaryDirectory() as another, running(another) as fresh:
        verdict = fresh.call('bounded-verify', cert)
        assert verdict['valid'] and not verdict['feasible']
        assert verdict['conflict']['deficit'] == 2
        # 凭空伪造的见证（不满足不等式）必须被拒绝
        fresh.call('bounded-verify', cert | {'witness_nodes': ['b']}, 422)
        fresh.call('bounded-verify', cert | {'witness_nodes': ['s', 'a', 'b', 't']}, 422)
    return '源汇可达但内部节点守恒缺口由独立可核见证锁定'


def bounded_contract(client):
    key = client.sample('pledge')['id']
    # 承诺边未知、重复、下限超容量、字段缺失均按合同拒绝
    client.call('bounded-solve', {'id': key, 'commitments': [
        {'edge': 'ghost', 'minimum': 1}]}, 422)
    client.call('bounded-solve', {'id': key, 'commitments': [
        {'edge': 'feed', 'minimum': 1}, {'edge': 'feed', 'minimum': 2}]}, 422)
    client.call('bounded-solve', {'id': key, 'commitments': [
        {'edge': 'feed', 'minimum': 7}]}, 422)
    client.call('bounded-solve', {'id': key, 'commitments': [
        {'edge': 'feed'}]}, 422)
    client.call('bounded-solve', {'id': key, 'commitments': {}}, 422)
    # 空承诺列表合法并等价零下限
    zero = client.call('bounded-solve', {'id': key, 'commitments': []})
    plain = client.call('solve', {'id': key})
    assert zero['feasible'] and zero['flow'] == plain['flow']
    client.call('bounded-solve', {'id': '0' * 64, 'commitments': []}, 404)
    return '承诺合同错误返回 422，缺失图返回 404，空承诺等价零下限'


FLOWS = {workflow.__name__: workflow for workflow in (orient, ingest, restart, solve, replay, edge,
                                           decomposition, cut, compare, certificate, verify, target,
                                           bounded_pledge, bounded_certificate, bounded_deadlock,
                                           bounded_contract)}


def main():
    parser = argparse.ArgumentParser(description='运行矩渠有界生产工作流')
    parser.add_argument('workflow', choices=['all', *FLOWS])
    selected = parser.parse_args().workflow
    for name in FLOWS if selected == 'all' else [selected]:
        with TemporaryDirectory() as directory, running(directory) as client:
            check = FLOWS[name]
            note = check(client, directory) if name == 'restart' else check(client)
            print(json.dumps({'workflow': name, 'result': note}, ensure_ascii=False))


if __name__ == '__main__':
    main()
