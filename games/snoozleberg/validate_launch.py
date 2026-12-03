#!/usr/bin/env python3
"""Static launch-policy preflight. This is NOT a device execution test."""
import argparse,json,plistlib,struct,zipfile
from pathlib import Path

def inspect(path,require_scenes=False):
 with zipfile.ZipFile(path) as z:
  infos=[n for n in z.namelist() if n.startswith('Payload/') and n.count('/')==2 and n.endswith('.app/Info.plist')]
  if len(infos)!=1:raise ValueError('Expected one main app')
  info=plistlib.loads(z.read(infos[0]));root=infos[0][:-10];b=z.read(root+info['CFBundleExecutable'])
  if struct.unpack_from('<I',b)[0]!=0xfeedfacf:raise ValueError('Expected thin arm64 Mach-O')
  if struct.unpack_from('<I',b,4)[0]!=0x100000c:raise ValueError('Not arm64')
  ncmds=struct.unpack_from('<I',b,16)[0];p=32;sdk=None;platform=None;encrypted=False
  for _ in range(ncmds):
   cmd,size=struct.unpack_from('<II',b,p)
   if cmd==0x32:platform,minimum,sdk=struct.unpack_from('<III',b,p+8)
   if cmd==0x2c and struct.unpack_from('<I',b,p+16)[0]!=0:encrypted=True
   p+=size
  if platform!=2 or sdk is None:raise ValueError('Not an iOS device build')
  major=sdk>>16;manifest=info.get('UIApplicationSceneManifest');errors=[];delegates=[]
  if require_scenes or major>=27:
   if not isinstance(manifest,dict):errors.append('Missing UIApplicationSceneManifest (required for UIKit apps linked with iOS 27 SDK)')
   else:
    configs=manifest.get('UISceneConfigurations',{}).get('UIWindowSceneSessionRoleApplication',[])
    if not configs:errors.append('Missing application-window scene configuration')
    for c in configs:
     name=c.get('UISceneDelegateClassName')
     if not isinstance(name,str) or not name:errors.append('Missing scene delegate class')
     elif name.encode()+b'\0' not in b:errors.append('Configured Objective-C scene delegate class is absent from executable: '+name)
     else:delegates.append(name)
   if 'UILaunchScreen' not in info and not info.get('UILaunchStoryboardName'):errors.append('Missing launch screen')
  expected_orientations={'UIInterfaceOrientationLandscapeLeft','UIInterfaceOrientationLandscapeRight'}
  for key in ['UISupportedInterfaceOrientations','UISupportedInterfaceOrientations~ipad']:
   if set(info.get(key,[]))!=expected_orientations:errors.append('Landscape-only orientation declaration missing: '+key)
  if encrypted:errors.append('Encrypted executable cannot be imported as this sideload artifact')
  return {'artifact':str(path),'bundleIdentifier':info['CFBundleIdentifier'],'build':info['CFBundleVersion'],'sdkMajor':major,'sceneDelegates':delegates,'encrypted':encrypted,'passed':not errors,'errors':errors,'scope':'static package/launch-policy preflight, not runtime or LiveContainer verification'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('ipa',type=Path);p.add_argument('--require-scenes',action='store_true');a=p.parse_args();r=inspect(a.ipa,a.require_scenes);print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(0 if r['passed'] else 2)
