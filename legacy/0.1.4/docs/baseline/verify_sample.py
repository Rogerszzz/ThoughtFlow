"""只读检查随包的合成示例，需要 Python 3.9+ 和 PyYAML 6。无网络、无数据库、不执行 Notebook。"""
import json
import re
import sys
from hashlib import sha256
from pathlib import Path, PurePosixPath
try:
    import yaml
except ImportError:
    sys.exit("需要 PyYAML 6。也可以直接用编辑器阅读 sample-vault。")

def check(ok, message):
    if not ok:
        raise ValueError(message)

class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        out = super().construct_mapping(node, deep=deep)
        check(len(out) == len(node.value), 'YAML 重复键')
        return out

def load_yaml(raw):
    for token in yaml.scan(raw):
        check(not isinstance(token, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken,
                                     yaml.tokens.TagToken)), '不接受引用或标签')
    return yaml.load(raw, Loader=UniqueLoader)

def inspect(root):
    check(root.is_dir() and not root.is_symlink(), '样例目录缺失')
    mf = root / 'manifest.json'
    check(not mf.is_symlink() and mf.stat().st_size <= 65536, '清单异常')
    manifest = json.loads(mf.read_text(encoding='utf-8'))
    check(manifest['mode'] == 'sample' and manifest['domain'] == 'demo', '仅接受演示库')
    paths, objects, data = set(), {}, {}
    for f in manifest['files']:
        name = f['path']
        p = PurePosixPath(name)
        check(name and not p.is_absolute() and p.as_posix() == name and '..' not in p.parts
              and not re.search(r'[:\\]', name), '路径异常')
        check(name.casefold() not in paths, '重复路径')
        paths.add(name.casefold())
        file = root.joinpath(*p.parts)
        check(root.resolve() in file.resolve().parents and not file.is_symlink(), '文件越界')
        check(file.stat().st_size == f['size'] <= 1024*1024, '大小不符 ' + name)
        raw = file.read_bytes()
        check(sha256(raw).hexdigest() == f['sha256'], '摘要不符 ' + name)
        data[name] = raw.decode('utf-8')
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p != mf}
    check(actual == set(data), '存在清单外文件或缺项')
    vault = load_yaml(data['vault.yaml'])
    check(vault['schema'] == 'zy-vault/1' and
          all(vault[k] == manifest[k] for k in ['vault_id','domain','schema']), '根信息不符')
    for name, raw in data.items():
        if name == 'vault.yaml' or name.endswith('.ipynb') or name.startswith('history/'):
            continue
        if name.endswith('.md'):
            check(raw.startswith('---\n') and '\n---\n' in raw[4:], '缺头信息')
            raw = raw[4:].split('\n---\n',1)[0]
        obj = load_yaml(raw)
        key = obj['id']
        check(re.fullmatch('[a-z]{2}_[0-9a-f]{12,32}',key) and key not in objects, 'ID 异常')
        check(obj['rev'] in (1,2) and obj['owner'] in ['human','ai'] and
              obj['updated_at'] and obj['title'], '版本信息不完整')
        objects[key] = obj

    def target(k, kind=None):
        check(k in objects, '缺失端点 ' + str(k))
        o = objects[k]
        check(kind is None or o['kind'] == kind, '端点类型错误 ' + str(k))
        return o

    directions = {'requires':('concept','concept'), 'tests':('experiment','concept'),
                  'asks_about':('gap','concept'), 'supports':('stage','context')}
    edges, triples = [], set()
    for o in objects.values():
        k = o['kind']
        if k == 'edge':
            left, right = directions[o['type']]
            a, b = target(o['src'],left), target(o['dst'])
            check(b['kind'] == right or (o['type']=='supports' and b['kind']=='fragment'), '边类型错误')
            target(o['context_id'],'context')
            triple = (o['src'],o['type'],o['dst'],o['context_id'])
            check(o['src'] != o['dst'] and triple not in triples, '自环或重复关系')
            triples.add(triple)
            check(o['state'] in ('confirmed','proposed') and o['reason'] and o['evidence'], '缺少关系依据')
            edges.append((o['id'],a['title'],o['type'],b['title'],o['state']))
        if k == 'fragment':
            for ref in o['stage_ids']:
                target(ref,'stage')
        if k in ('context','fragment'):
            if k == 'context':
                target(o['concept_id'],'concept')
            n = target(o['note_id'],'note')
            check(o['section_id'] in {s['id'] for s in n['sections']}, '章节不存在')
        if k in ('card','review'):
            target(o['context_id'],'context')
        if k == 'gap' and o.get('state') == 'resolved':
            target(o['follow_up'],'gap')
            check(o['resolution'] and o['rev']==2, '缺少解决依据')
        if k == 'book':
            for ref in o['ordered_note_ids']:
                target(ref,'note')
        if k == 'stage':
            for ref in o['question_ids']+o['open']:
                target(ref,'gap')
        for ref in o.get('evidence',[]) + o.get('basis_refs',[]) + o.get('resolution',[]):
            stage = target(ref['target_id'],'stage')
            check(stage['rev'] == ref['target_rev'] and ref['locator'] in
                  {'claims/' + c['key'] for c in stage['claims']}, '证据位置或版本错误')
        if k == 'experiment':
            nb = json.loads(data[o['entry']])
            check(o['status'] == 'planned' and all(c.get('execution_count') is None and
                  not c.get('outputs') for c in nb['cells']), '样例必须保持未运行')
    check(len(edges) == manifest['edges'] and len(objects) == manifest['objects'], '数量不符')
    payload = json.dumps(objects, ensure_ascii=False, sort_keys=True, separators=(',',':'))
    print(f'核验通过　{len(objects)} 个对象（含 {len(edges)} 条显式关系）')
    for _, a, t, b, state in sorted(edges):
        print(f'{a} → {t} → {b}  ({state})')
    print('逻辑对象摘要', sha256(payload.encode()).hexdigest())
    return objects, data

if __name__ == '__main__':
    try:
        parent = Path(__file__).resolve().parent
        before, files = inspect(parent / 'sample-vault')
        if (parent / 'sample-followup').is_dir():
            after, newer = inspect(parent / 'sample-followup')
            gap = 'gp_000000000001'
            history = 'history/' + gap + '/1/object.yaml'
            check(newer[history] == files['questions/'+gap+'.yaml'], '问题旧版不一致')
            check(set(before) <= set(after) and len(after)-len(before)==5, '两版对象差异异常')
            check([k for k in before if before[k]!=after[k]] == [gap], '存在意外改动')
            check(all(newer[k] == v for k,v in files.items() if k!='questions/'+gap+'.yaml'),
                  '原笔记或其他旧文件发生变化')
            print('两版对比通过　新增 5 个对象，更新 1 个问题并保留旧版。原笔记、自评和实验文件一致。')
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as err:
        sys.exit('核验失败　' + str(err))
