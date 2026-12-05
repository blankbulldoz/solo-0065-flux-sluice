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


def handoff(client):
    key = client.sample()['id']
    witness = client.call('handoff', {'id': key, 'breakpoint': 1, 'source_side': ['s']})
    assert witness['format'] == 'fluxsluice-handoff/1'
    assert witness['graph_id'] == key and witness['breakpoint'] == 1
    assert (witness['lower'], witness['upper']) == (1, 2)
    assert witness['flow']['e3'] == 1 and len(witness['steps']) == 1
    assert witness['steps'][0]['path'][1] == {'edge': 'e3', 'direction': 1}
    optimum = client.call('certificate', {'id': key})
    final = client.call('solve', {'id': key})
    corridor = client.sample('corridor')['id']
    foreign = client.call('handoff', {'id': corridor, 'breakpoint': 1, 'source_side': ['s']})
    with TemporaryDirectory() as another, running(another) as fresh:
        assert fresh.call('catalog') == []
        checked = fresh.call('verify', deepcopy(witness))
        assert checked['valid'] and checked['closed'] is False
        assert (checked['lower'], checked['upper']) == (1, 2)
        assert fresh.call('document', {'id': key})['graph'] == witness['graph']
        legacy = fresh.call('verify', deepcopy(optimum))
        assert legacy['valid'] and legacy['closed'] and legacy['value'] == 2
        fresh.call('verify', witness | {'breakpoint': 0}, 422)
        fresh.call('verify', witness | {'flow': witness['flow'] | {'e1': 0}}, 422)
        fresh.call('verify', witness | {'flow': dict(final['flow'])}, 422)
        fresh.call('verify', witness | {'graph_id': foreign['graph_id']}, 422)
        fresh.call('verify', witness | {'graph': foreign['graph']}, 422)
        fresh.call('verify', witness | {'upper': 1}, 422)
    return '未完证据与完整旧证书均可在空目录独立核验；改断点、逐边流或换图均拒绝'


def resume(client):
    key = client.sample()['id']
    witness = client.call('handoff', {'id': key, 'breakpoint': 1, 'source_side': ['s']})
    canonical_step = client.call('replay', {'id': key, 'step': 2})['step']
    final = client.call('solve', {'id': key})
    with TemporaryDirectory() as another, running(another) as fresh:
        fresh.call('verify', deepcopy(witness))
        continued = fresh.call('resume', deepcopy(witness))
        assert continued['breakpoint'] == 1 and continued['step_count'] == 2
        assert continued['continued_step_count'] == 1
        continued_path = [(arc['edge'], arc['direction'])
                          for arc in continued['continued_steps'][0]['path']]
        canonical_path = [(arc['edge'], arc['direction']) for arc in canonical_step['path']]
        assert continued_path == canonical_path
        reverse = [arc for arc in continued['continued_steps'][0]['path'] if arc['direction'] == -1]
        assert reverse == [{'edge': 'e3', 'direction': -1}]
        assert continued['flow'] == final['flow'] and continued['value'] == 2
        fresh.call('resume', client.call('certificate', {'id': key}), 422)
        fresh.call('resume', witness | {'breakpoint': 0}, 422)
        complete = client.call('handoff', {'id': key, 'breakpoint': 2,
                                           'source_side': final['source_side']})
        done = fresh.call('resume', deepcopy(complete))
        assert done['continued_step_count'] == 0 and done['value'] == 2
    return '从断点续算的第 2 步与全新回放同号且同样反向撤 e3，终局流一致'


FLOWS = {workflow.__name__: workflow for workflow in (orient, ingest, restart, solve, replay, edge,
                                           decomposition, cut, compare, certificate, verify, target,
                                           handoff, resume)}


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
