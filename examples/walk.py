import argparse
import json
from copy import deepcopy
from tempfile import TemporaryDirectory

from .requests import running


def orient(client):
    assert '<h1>容量图求解</h1>' in client.request('/')
    assert len(client.call('samples')) == 3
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


def branch(client):
    key = client.sample()['id']
    reverse = [{'edge': 'e2', 'direction': 1}, {'edge': 'e5', 'direction': 1},
               {'edge': 'e3', 'direction': -1}, {'edge': 'e4', 'direction': 1}, {'edge': 'e7', 'direction': 1}]
    early = client.call('branch', {'id': key, 'step': 0, 'manual': [{'path': reverse, 'units': 1}], 'at': 1}, 422)
    assert 'e3' in early['error'] and '反向撤流' in early['error']
    data = {'id': key, 'step': 1, 'manual': [{'path': reverse, 'units': 1}]}
    accepted = client.call('branch', data | {'at': 2})
    assert accepted['final'] and accepted['value'] == accepted['cut']['capacity'] == 2
    assert accepted['base'] == accepted['manual'] == 1 and accepted['total_steps'] == 2
    assert accepted['step']['origin'] == 'manual' and accepted['cut']['source_side'] == ['s']
    assert any(arc['edge'] == 'e3' and arc['direction'] == -1 for arc in accepted['step']['path'])
    prefix = client.call('branch', data | {'at': 1})
    assert prefix['step']['origin'] == 'prefix'
    assert prefix['flow'] == client.call('replay', {'id': key, 'step': 1})['flow']
    assert client.call('branch', data | {'at': 0})['step'] is None
    replayed = client.call('replay', {'id': key, 'step': 2})
    assert client.call('branch', {'id': key, 'step': 1, 'manual': [], 'at': 2})['flow'] == replayed['flow']

    other = client.sample('corridor')['id']
    gentle = [{'edge': 's0', 'direction': 1}, {'edge': 'way-2', 'direction': 1}, {'edge': 'gate', 'direction': 1}]
    trial = {'id': other, 'step': 0, 'manual': [{'path': gentle, 'units': 1}]}
    first = client.call('branch', trial | {'at': 1})
    assert first['step']['origin'] == 'manual' and first['value'] == 1 and not first['final']
    assert first['total_steps'] == 3 and first['cut']['capacity'] == 4
    middle = client.call('branch', trial | {'at': 2})
    assert middle['step']['origin'] == 'auto' and middle['value'] == 3
    final = client.call('branch', trial | {'at': 3})
    assert final['final'] and final['value'] == 4 and final['cut']['source_side'] == ['l', 'r', 's']
    saturated = [{'edge': 's0', 'direction': 1}, {'edge': 'way-1', 'direction': 1}, {'edge': 'gate', 'direction': 1}]
    full = client.call('branch', {'id': other, 'step': 1, 'manual': [{'path': saturated, 'units': 1}], 'at': 2}, 422)
    assert 'way-1' in full['error'] and '剩余容量' in full['error']
    swapped = [{'edge': 's0', 'direction': 1}, {'edge': 'way-back', 'direction': -1}, {'edge': 'gate', 'direction': 1}]
    denied = client.call('branch', {'id': other, 'step': 1, 'manual': [{'path': swapped, 'units': 1}], 'at': 2}, 422)
    assert 'way-back' in denied['error'] and '可撤' in denied['error']
    over = client.call('branch', {'id': other, 'step': 0, 'at': 2}, 422)
    assert '字段' in over['error']
    pair = client.call('branch', {'id': other, 'step': 0, 'at': 2,
                                  'manual': [{'path': gentle, 'units': 1}, {'path': gentle, 'units': 1}]})
    assert pair['manual'] == 2 and pair['step']['origin'] == 'manual' and pair['value'] == 2
    greedy = [{'path': gentle, 'units': 1}, {'path': gentle, 'units': 4}]
    over = client.call('branch', {'id': other, 'step': 0, 'manual': greedy, 'at': 2}, 422)
    assert '第 2 步' in over['error'] and '推送量' in over['error']
    assert client.call('branch', trial | {'at': 1}) == first
    broken = [{'edge': 's0', 'direction': 1}, {'edge': 'gate', 'direction': 1}]
    assert '衔接' in client.call('branch', {'id': other, 'step': 0, 'manual': [{'path': broken, 'units': 1}], 'at': 1}, 422)['error']
    unknown = [{'edge': 'missing', 'direction': 1}]
    assert 'missing' in client.call('branch', {'id': other, 'step': 0, 'manual': [{'path': unknown, 'units': 1}], 'at': 1}, 422)['error']
    sideways = [{'edge': 's0', 'direction': 0}]
    assert '方向' in client.call('branch', {'id': other, 'step': 0, 'manual': [{'path': sideways, 'units': 1}], 'at': 1}, 422)['error']
    looping = [{'edge': edge, 'direction': 1} for edge in ('s0', 'way-1', 'way-back')]
    assert '重复' in client.call('branch', {'id': other, 'step': 0, 'manual': [{'path': looping, 'units': 1}], 'at': 1}, 422)['error']
    long = [{'edge': edge, 'direction': 1} for edge in ('s0', 'way-1', 'way-back', 'way-2')]
    assert '上限' in client.call('branch', {'id': other, 'step': 0, 'manual': [{'path': long, 'units': 1}], 'at': 1}, 422)['error']
    client.call('branch', trial | {'at': 4}, 422)
    client.call('branch', {'id': other, 'step': 3, 'manual': [], 'at': 0}, 422)
    client.call('branch', {'id': '0' * 64, 'step': 0, 'manual': [], 'at': 0}, 404)
    assert client.call('replay', {'id': other, 'step': 2})['value'] == 4
    return '改道梯第 0 步反向撤流被拒、第 1 步合法；同端点标识不可互换；小于瓶颈的推送入分支，超量拒绝后历史保留'


FLOWS = {workflow.__name__: workflow for workflow in (orient, ingest, restart, solve, replay, edge,
                                           decomposition, cut, compare, certificate, verify, target, branch)}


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
