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


CHAIN_GRAPH = {
    'name': '三串联瓶颈验收图', 'source': 's', 'sink': 't',
    'nodes': ['s', 'a', 'b', 'c', 't', 'q', 'r'],
    'edges': [
        {'id': 'feed', 'tail': 's', 'head': 'a', 'capacity': 10},
        {'id': 'chain-1', 'tail': 'a', 'head': 'b', 'capacity': 1},
        {'id': 'chain-2', 'tail': 'b', 'head': 'c', 'capacity': 1},
        {'id': 'chain-3', 'tail': 'c', 'head': 't', 'capacity': 1},
        {'id': 'decoy', 'tail': 'q', 'head': 'r', 'capacity': 2},
    ],
}
CHAIN_EDITS = [
    {'edge': 'chain-1', 'capacity': 5}, {'edge': 'chain-2', 'capacity': 5},
    {'edge': 'chain-3', 'capacity': 5}, {'edge': 'decoy', 'capacity': 9},
]
SHARED_GRAPH = {
    'name': '共享通道替代验收图', 'source': 's', 'sink': 't',
    'nodes': ['s', 'a', 'b', 'u', 't'],
    'edges': [
        {'id': 'feed-a', 'tail': 's', 'head': 'a', 'capacity': 2},
        {'id': 'feed-b', 'tail': 's', 'head': 'b', 'capacity': 2},
        {'id': 'merge-a', 'tail': 'a', 'head': 'u', 'capacity': 10},
        {'id': 'merge-b', 'tail': 'b', 'head': 'u', 'capacity': 10},
        {'id': 'channel', 'tail': 'u', 'head': 't', 'capacity': 6},
    ],
}
SHARED_EDITS = [{'edge': 'feed-a', 'capacity': 8}, {'edge': 'feed-b', 'capacity': 8}]


def _recompute_evidence(client, base_id, attribution):
    """每条已列证据都能用封存地址经既有接口独立复算。"""
    for record in attribution['evidence']:
        solved = client.call('solve', {'id': record['id']})
        assert solved['value'] == record['value'], record['key']
        again = client.call('compare', {'id': base_id, 'after': record['id']})
        assert again['value_after'] == record['value'], record['key']
        assert again['cut_after']['capacity'] == record['cut']['capacity'], record['key']


def attribution(client):
    chain_id = client.call('graph', CHAIN_GRAPH)['id']
    # 根结果仍是保留的两图全量对照。
    root = client.call('compare', {'id': chain_id, 'edits': CHAIN_EDITS})
    assert (root['value_before'], root['value_after'], root['delta']) == (1, 5, 4)
    changed_edges = {row['edge'] for row in root['changes']}
    assert {'chain-1', 'chain-2', 'chain-3', 'decoy'} <= changed_edges
    assert 'feed' in changed_edges  # 远端未改边的流随串联瓶颈放宽而变化
    # 预算 7：优先探针先命中三串联子组合，随后核对三个对子与三个单边。
    report = client.call('compare', {'id': chain_id, 'edits': CHAIN_EDITS, 'budget': 7})
    attr = report['attribution']
    assert attr['schema'] == 'fluxsluice-attribution/1'
    assert (attr['edit_count'], attr['budget'], attr['recomputes']) == (4, 7, 7)
    assert attr['budget_exhausted'] is True and attr['complete'] is False
    assert attr['search_order'][0] == 'chain-1|chain-2|chain-3'
    conclusion = attr['conclusion']
    assert conclusion['status'] == 'verified'
    assert conclusion['explanation'] == 'series_complementarity'
    assert conclusion['carrier'] == ['chain-1', 'chain-2', 'chain-3']
    assert conclusion['carrier_value'] == 5 and conclusion['carrier_id'] != root['after']
    by_key = {row['key']: row for row in attr['evidence']}
    assert by_key['']['value'] == 1
    assert by_key['chain-1|chain-2|chain-3']['value'] == 5
    for key in ('chain-1', 'chain-2', 'chain-3',
                'chain-1|chain-2', 'chain-1|chain-3', 'chain-2|chain-3'):
        assert by_key[key]['value'] == 1, key
    series = next(f for f in attr['findings'] if f['type'] == 'series_complementarity')
    assert series['edges'] == ['chain-1', 'chain-2', 'chain-3']
    assert all(item['marginal'] == 4 and item['removal_value'] == 1 for item in series['removals'])
    # decoy 不在预算内被单独重算，但全集相对三组合的边际为 0，证明它不影响结果。
    assert any(f['type'] == 'zero_marginal' and f['added'] == 'decoy' and f['marginal'] == 0
               and f['context'] == ['chain-1', 'chain-2', 'chain-3']
               for f in attr['findings'])
    # 未测组合只列名、不带数值，绝不能用零变化代替。
    assert attr['untested_count'] == len(attr['untested']) == 7
    assert all(set(item) == {'key', 'combination'} for item in attr['untested'])
    assert {item['key'] for item in attr['untested']} == {
        'decoy', 'chain-1|decoy', 'chain-2|decoy', 'chain-3|decoy',
        'chain-1|chain-2|decoy', 'chain-1|chain-3|decoy', 'chain-2|chain-3|decoy'}
    _recompute_evidence(client, chain_id, attr)
    # 交换编辑列表顺序：根对照与归因结论逐字段一致。
    swapped = list(reversed(CHAIN_EDITS))
    swapped_report = client.call('compare', {'id': chain_id, 'edits': swapped, 'budget': 7})
    assert swapped_report == report
    # 预算 1 也必须先找到并核对三串联子组合；其余组合明确未测。
    one = client.call('compare', {'id': chain_id, 'edits': CHAIN_EDITS, 'budget': 1})['attribution']
    assert one['search_order'] == ['chain-1|chain-2|chain-3']
    assert one['conclusion']['carrier'] == ['chain-1', 'chain-2', 'chain-3']
    assert one['budget_exhausted'] is True
    assert 'chain-1|chain-2' in {item['key'] for item in one['untested']}
    _recompute_evidence(client, chain_id, one)

    # 共享通道：两个单边各增 2，合用仍只增 2，交互量 -2（替代）。
    shared_id = client.call('graph', SHARED_GRAPH)['id']
    shared_root = client.call('compare', {'id': shared_id, 'edits': SHARED_EDITS})
    assert (shared_root['value_before'], shared_root['value_after']) == (4, 6)
    shared_attr = client.call('compare', {'id': shared_id, 'edits': SHARED_EDITS, 'budget': 2})[
        'attribution']
    pair = next(f for f in shared_attr['findings'] if f['type'] == 'pair_substitution')
    assert pair['interaction'] == -2
    assert (pair['base_value'], pair['single']['value'], pair['single_other']['value'],
            pair['pair']['value']) == (4, 6, 6, 6)
    channel_cut = next(cut for cut in shared_attr['candidate_cuts'] if cut['outgoing'] == ['channel'])
    assert channel_cut['capacity'] == 6 and channel_cut['source_side'] == ['a', 'b', 's', 'u']
    channel_link = next(link for link in shared_attr['edge_links'] if link['edge'] == 'channel')
    assert any(role['role'] == 'outgoing' for role in channel_link['cut_roles'])
    assert shared_attr['conclusion']['explanation'] == 'substitution'
    _recompute_evidence(client, shared_id, shared_attr)
    # 预算耗尽（预算 1）：已列证据仍可逐条复算，未测的 feed-b 不补零。
    exhausted = client.call('attribute', {'id': shared_id, 'edits': SHARED_EDITS, 'budget': 1})
    ex_attr = exhausted['attribution']
    assert exhausted['value_before'] == 4 and exhausted['value_after'] == 6
    assert ex_attr['recomputes'] == 1 and ex_attr['budget_exhausted'] is True
    assert ex_attr['untested'] == [{'key': 'feed-b', 'combination': ['feed-b']}]
    assert ex_attr['conclusion']['carrier'] == ['feed-a']
    assert any(f['type'] == 'zero_marginal' and f['added'] == 'feed-b' and f['marginal'] == 0
               for f in ex_attr['findings'])
    _recompute_evidence(client, shared_id, ex_attr)
    # 别名路由与零预算、合同错误。
    alias = client.call('attribution', {'id': shared_id, 'edits': SHARED_EDITS, 'budget': 0})
    assert alias['attribution']['recomputes'] == 0
    assert alias['attribution']['budget_exhausted'] is True
    client.call('compare', {'id': chain_id, 'edits': CHAIN_EDITS, 'budget': -1}, 422)
    client.call('compare', {'id': chain_id, 'edits': CHAIN_EDITS, 'budget': 99999}, 422)
    big_nodes = ['s', 't'] + [f'n{i}' for i in range(19)]
    big_edges = [{'id': 'e0', 'tail': 's', 'head': 'n0', 'capacity': 1}]
    big_edges += [{'id': f'e{i}', 'tail': f'n{i - 1}', 'head': f'n{i}', 'capacity': 1}
                  for i in range(1, 19)]
    big_edges += [{'id': 'e19', 'tail': 'n18', 'head': 't', 'capacity': 1}]
    big_id = client.call('graph', {'name': '超预算编辑图', 'source': 's', 'sink': 't',
                                    'nodes': big_nodes, 'edges': big_edges})['id']
    nineteen = [{'edge': f'e{i}', 'capacity': 2} for i in range(19)]
    client.call('compare', {'id': big_id, 'edits': nineteen, 'budget': 3}, 422)
    eighteen = [{'edge': f'e{i}', 'capacity': 2} for i in range(18)]
    boundary = client.call('compare', {'id': big_id, 'edits': eighteen, 'budget': 0})
    assert boundary['attribution']['edit_count'] == 18
    assert boundary['attribution']['untested_count'] == (1 << 18) - 1 - 1
    return '三串联子组合核对后才归因三条边；共享通道交互 -2 展示替代；预算耗尽证据可复算且顺序无关'


FLOWS = {workflow.__name__: workflow for workflow in (orient, ingest, restart, solve, replay, edge,
                                           decomposition, cut, compare, certificate, verify, target,
                                           attribution)}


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
