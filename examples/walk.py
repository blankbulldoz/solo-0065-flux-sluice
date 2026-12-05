import argparse
import json
from copy import deepcopy
from tempfile import TemporaryDirectory

from .requests import running


def orient(client):
    assert '<h1>容量图求解</h1>' in client.request('/')
    assert len(client.call('samples')) == 4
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
        assert reopened.call('document', {'id': original['id']}) == original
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


def allocate(client):
    key = client.sample('pool')['id']
    receivers = [{'node': 'ra', 'guarantee': 2, 'limit': 3},
                 {'node': 'rb', 'guarantee': 1, 'limit': 4},
                 {'node': 'rc', 'guarantee': 0, 'limit': 5},
                 {'node': 'rd', 'guarantee': 0, 'limit': 5}]
    data = client.call('allocate', {'id': key, 'receivers': receivers})
    assert data['status'] == 'ok' and data['total'] == 10 and data['guarantees_total'] == 3
    got = {row['node']: row['delivered'] for row in data['receivers']}
    assert got == {'ra': 3, 'rb': 2, 'rc': 2, 'rd': 3}
    assert [row['node'] for row in data['ladder']] == ['rb', 'rc', 'rd', 'ra']
    assert [row['ratio'] for row in data['ladder']] == [[1, 3], [2, 5], [3, 5], [1, 1]]
    graph = client.call('document', {'id': key})['graph']
    edges = {edge['id']: edge for edge in graph['edges']}
    assert set(data['flow']) == set(edges)
    balance = dict.fromkeys(graph['nodes'], 0)
    for edge_id, units in data['flow'].items():
        edge = edges[edge_id]
        assert 0 <= units <= edge['capacity']
        balance[edge['tail']] -= units
        balance[edge['head']] += units
    assert balance['s'] == -data['total'] and balance['u1'] == balance['u2'] == 0
    for node, delivered in got.items():
        assert balance[node] == delivered
    solo = client.call('graph', {'name': '独巷', 'source': 's', 'sink': 't',
                                 'nodes': ['s', 'm', 't'],
                                 'edges': [{'id': 'lane', 'tail': 's', 'head': 'm', 'capacity': 2},
                                           {'id': 'door', 'tail': 'm', 'head': 't', 'capacity': 5}]})
    data = client.call('allocate', {'id': solo['id'],
                                    'receivers': [{'node': 't', 'guarantee': 3, 'limit': 5}]})
    assert data['status'] == 'infeasible' and data['unreachable'] == ['t']
    assert data['joint_max'] == 2 and data['deficit'] == 1
    assert data['receivers'][0]['solo_max'] == 2
    shared = client.call('graph', {'name': '合流', 'source': 's', 'sink': 'b',
                                   'nodes': ['s', 'u', 'a', 'b'],
                                   'edges': [{'id': 'trunk', 'tail': 's', 'head': 'u', 'capacity': 5},
                                             {'id': 'leg-a', 'tail': 'u', 'head': 'a', 'capacity': 4},
                                             {'id': 'leg-b', 'tail': 'u', 'head': 'b', 'capacity': 4}]})
    data = client.call('allocate', {'id': shared['id'],
                                    'receivers': [{'node': 'a', 'guarantee': 3, 'limit': 4},
                                                  {'node': 'b', 'guarantee': 3, 'limit': 4}]})
    assert data['status'] == 'infeasible' and data['unreachable'] == []
    assert data['joint_max'] == 5 and data['deficit'] == 1
    assert data['bottleneck']['capacity'] == 5
    assert data['bottleneck']['receivers_beyond'] == ['a', 'b']
    client.call('allocate', {'id': key, 'receivers': [{'node': 's', 'guarantee': 0, 'limit': 1}]}, 422)
    client.call('allocate', {'id': key, 'receivers': [{'node': 'ra', 'guarantee': 3, 'limit': 2}]}, 422)
    client.call('allocate', {'id': key, 'receivers': [{'node': 'ra', 'guarantee': 0, 'limit': 1},
                                                      {'node': 'ra', 'guarantee': 0, 'limit': 2}]}, 422)
    client.call('allocate', {'id': key, 'receivers': []}, 422)
    client.call('allocate', {'id': '0' * 64, 'receivers': receivers}, 404)
    return '分潮池四端总送达 10；同吞吐并列按比例字典序选定 (3,2,2,3)；两类保底失败可核实'


FLOWS = {workflow.__name__: workflow for workflow in (orient, ingest, restart, solve, replay, edge,
                                           decomposition, cut, compare, certificate, verify, target,
                                           allocate)}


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
