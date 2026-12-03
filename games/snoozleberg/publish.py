#!/usr/bin/env python3
"""Publish only the hash-locked Snoozleberg b9 IPA through the existing store path."""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
GAME = Path(__file__).resolve().parent
REPO = 'zrhtop/ZZS-IPA-Store'
BUNDLE = 'top.zrh.snoozleberg'
EXPECTED = {'version': '1.0', 'buildVersion': '9', 'size': 20090916,
            'sha256': '1314f9730de19a68fe44d32836f3a41ccaafb6dc19dfa0229b378e2e3a2d9182',
            'bundleIdentifier': BUNDLE, 'minOSVersion': '15.0'}
TAG = 'top.zrh.snoozleberg-v1.0-b9'
IPA = GAME / 'delivery/Snoozleberg-1.0-b9.ipa'
URL = f'https://github.com/{REPO}/releases/download/{TAG}/{IPA.name}'
DESCRIPTION = ('《梦游先生》（Good Night, Mr. Snoozleberg）全 9 集原版内容离线内置。'
               'b9 增加九集独立本地存档、关卡检查点自动保存和手动存取，返回选集点击已存集数继续。'
               '读取后从该关开头继续，不是关内即时快照；保留即时无限生命、横屏及 Quit 返回菜单。'
               'iPhone/iPad、iOS 15+，需侧载重签；尚未完成 LiveContainer 真机验证。')
NOTES = ('梦游先生 1.0 (build 9)\n'
         '- 修复第 1–8 集原作 Save/Load 接口，并为第 9 集补齐保存、读取入口；每集独立存档。\n'
         '- 当前关卡检查点自动保存到原生 Application Support 文件，原子写入并确认读取，不依赖网页端口或内存；返回选集点击已存集数继续。\n'
         '- 悬浮面板可手动保存/读取，读取从该关开头继续，不保存关内机关瞬间状态和作弊开关；删除应用/LiveContainer 容器会删除存档。\n'
         '- 原作 FSCommand 保存回调延后执行，避免重入失败；增加写入错误提示、备份恢复和输入校验。保留 b8 Quit 菜单修复、横屏与游戏 SWF。\n'
         '验证：44 个检查点自动存取与恢复场景动画、8 集原作保存/读取按钮、九集不同进度隔离、桌面浏览器 SIGKILL 后跨端口重开、同份 Swift 存档核心跨进程/损坏/失败用例通过；第一集 27 项扣命/开关回归、设备构建与包/签名检查通过。\n'
         '限制：检查点测试为受控入口，不代表九集全程通关；原生文件核心在 macOS 测试，WK 传输与 iPhone 16 Pro Max / iOS 27.0.1 / LiveContainer 实际冷启动仍待真机确认。\n'
         f'IPA SHA-256: {EXPECTED["sha256"]}')

def command(*args):
    print('+', ' '.join(args), flush=True)
    p = subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f'{args[0]} exited {p.returncode}: {p.stderr}')
    if p.stderr.strip(): print(p.stderr.strip(), flush=True)
    return p.stdout.strip()

def verify():
    spec = importlib.util.spec_from_file_location('snoozleberg_audit', GAME / 'audit_ipa.py')
    audit = importlib.util.module_from_spec(spec); spec.loader.exec_module(audit)
    actual = audit.audit(IPA, BUNDLE, '1.0', '9')
    for key, value in EXPECTED.items():
        if actual.get(key) != value: raise RuntimeError(f'IPA {key} mismatch')
    launch_spec = importlib.util.spec_from_file_location('snoozleberg_launch', GAME / 'validate_launch.py')
    launch = importlib.util.module_from_spec(launch_spec); launch_spec.loader.exec_module(launch)
    launch_result = launch.inspect(IPA, require_scenes=True)
    if not launch_result['passed']: raise RuntimeError('iOS 27 scene launch preflight failed: '+str(launch_result['errors']))
    print(json.dumps(launch_result, ensure_ascii=False, indent=2), flush=True)
    saved = json.loads((GAME / 'delivery/ipa-metadata.json').read_text())
    for key in EXPECTED:
        if saved.get(key) != actual.get(key): raise RuntimeError(f'Recorded metadata {key} mismatch')
    scope = json.loads((GAME / 'delivery/verification-scope.json').read_text())
    if scope.get('realDeviceRun') is not False or scope.get('simulatorRun') is not False:
        raise RuntimeError('Verification scope mismatch')
    print(json.dumps({key: actual[key] for key in EXPECTED}, indent=2), flush=True)
    return actual

def release_state():
    # A draft's tag ref need not exist yet; the /releases/tags endpoint can 404
    # even after gh has successfully uploaded/downloaded its assets. The
    # authenticated release list includes drafts, so resume that exact object.
    releases = json.loads(command('gh', 'api', f'repos/{REPO}/releases?per_page=100'))
    matches = [r for r in releases if r.get('tag_name') == TAG]
    if len(matches) > 1: raise RuntimeError('Ambiguous same-tag releases; no mutation performed')
    return matches[0] if matches else None

def tests():
    print(command('python3', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_*.py', '-v'))

def prepare_source(source, actual, release):
    result = copy.deepcopy(source)
    matches = [a for a in result['apps'] if a.get('bundleIdentifier') == BUNDLE]
    if len(matches) != 1: raise RuntimeError('Expected exactly one existing Snoozleberg app')
    app = matches[0]
    key = (actual['version'], actual['buildVersion'])
    old_versions = app['versions']
    existing = [v for v in old_versions if (v.get('version'), v.get('buildVersion')) == key]
    if existing and (existing[0]['downloadURL'] != URL or existing[0]['size'] != actual['size']):
        raise RuntimeError('Existing same-version source differs; refusing replacement')
    version = {'version': actual['version'], 'buildVersion': actual['buildVersion'],
               'date': release['published_at'].split('T')[0], 'localizedDescription': NOTES,
               'downloadURL': URL, 'size': actual['size'], 'minOSVersion': actual['minOSVersion']}
    app['versions'] = [version] + [v for v in old_versions if (v.get('version'), v.get('buildVersion')) != key]
    app['localizedDescription'] = DESCRIPTION
    # Author, icon source, app identity, category, and permissions are unchanged.
    if app['appPermissions'] != actual['appPermissions']: raise RuntimeError('Source permissions differ from real IPA')
    if [a for a in source['apps'] if a.get('bundleIdentifier') != BUNDLE] != [a for a in result['apps'] if a.get('bundleIdentifier') != BUNDLE]:
        raise RuntimeError('Unrelated app records changed')
    if {k:v for k,v in source.items() if k != 'apps'} != {k:v for k,v in result.items() if k != 'apps'}:
        raise RuntimeError('Unrelated top-level fields changed')
    by_key = {(v['version'],v['buildVersion']):v for v in app['versions']}
    for v in old_versions:
        if (v['version'],v['buildVersion']) != key and by_key.get((v['version'],v['buildVersion'])) != v:
            raise RuntimeError('Historical version changed')
    return result

def publish(actual):
    if os.environ.get('GITHUB_REPOSITORY') != REPO or os.environ.get('GITHUB_REF') != 'refs/heads/main':
        raise RuntimeError('Publishing is restricted to this repository main workflow')
    commit = os.environ.get('GITHUB_SHA','')
    if len(commit) != 40: raise RuntimeError('Missing reviewed source commit')
    tests()
    rel = release_state()
    if rel is None:
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', encoding='utf-8') as body:
            body.write(NOTES+'\n\n发布提交：'+commit+'\n'); body.flush()
            command('gh','release','create',TAG,str(IPA),'--repo',REPO,'--target',commit,
                    '--title','梦游先生 1.0 (build 9)','--notes-file',body.name,'--draft')
    else:
        names = {a['name'] for a in rel.get('assets',[])}
        if names - {IPA.name}: raise RuntimeError('Unexpected release assets; nothing replaced')
        if IPA.name not in names:
            if not rel.get('draft'): raise RuntimeError('Published release missing IPA; refusing ambiguous repair')
            command('gh','release','upload',TAG,str(IPA),'--repo',REPO)
    # Resume only byte-identical uploads. Never use --clobber or delete releases.
    with tempfile.TemporaryDirectory(prefix='snoozleberg-release-') as tmp:
        command('gh','release','download',TAG,'--repo',REPO,'--pattern',IPA.name,'--dir',tmp)
        downloaded = Path(tmp,IPA.name).read_bytes()
        if len(downloaded) != EXPECTED['size'] or hashlib.sha256(downloaded).hexdigest() != EXPECTED['sha256']:
            raise RuntimeError('Uploaded IPA differs from verified local artifact')
    rel = release_state()
    if {a['name'] for a in rel['assets']} != {IPA.name}: raise RuntimeError('Expected exactly one IPA asset')
    if rel.get('draft'):
        command('gh','release','edit',TAG,'--repo',REPO,'--draft=false','--latest=false')
    rel = release_state()
    # Preserve the existing Actions sync mechanism and its serialization lock.
    command('git','pull','--ff-only','origin','main')
    path = ROOT / 'docs/source.json'; before = json.loads(path.read_text())
    after = prepare_source(before, actual, rel)
    path.write_text(json.dumps(after, ensure_ascii=False, indent=2)+'\n')
    tests()
    command('git','config','user.name','github-actions[bot]')
    command('git','config','user.email','41898282+github-actions[bot]@users.noreply.github.com')
    command('git','add','docs/source.json')
    staged = command('git','diff','--cached','--name-only')
    if staged:
        if staged != 'docs/source.json': raise RuntimeError('Unexpected staged paths')
        command('git','commit','-m','Publish Snoozleberg 1.0 (9) persistent per-episode checkpoints [skip ci]')
        command('git','push','origin','HEAD:main')
    # Built-in GITHUB_TOKEN does not recursively trigger Pages on its own commit.
    command('gh','workflow','run','publish.yml','--repo',REPO,'--ref','main')
    print(json.dumps({'releaseURL':rel['html_url'],'downloadURL':URL,'sourceURL':'https://repo.zrh.jp/source.json',
                      'size':actual['size'],'sha256':actual['sha256']}, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--verify-only', action='store_true'); args=parser.parse_args()
    metadata=verify()
    if not args.verify_only: publish(metadata)
