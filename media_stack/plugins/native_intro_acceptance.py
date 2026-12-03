"""Disposable offline Jellyfin 12.4 startup/restart checks for the reviewed TheIntroDB.

Phases: setup (host, offline bundle stage), native (unshare -Urn, zero
external connectivity), verify (host, native-mutated plugin manifest).
Explicit scratch environment variables are required; no live HAOS access.
"""
import fcntl
import json
import os
import pathlib
import signal
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(os.environ['MEDIA_STACK_NATIVE_INTRO_FIXTURE']).resolve()
if 'native-intro-' not in ROOT.name:
    raise SystemExit('Refusing fixture path without native-intro- basename')
BIN=pathlib.Path(os.environ['MEDIA_STACK_NATIVE_JELLYFIN']).resolve() if 'MEDIA_STACK_NATIVE_JELLYFIN' in os.environ else None
FFMPEG=pathlib.Path(os.environ['MEDIA_STACK_NATIVE_FFMPEG']).resolve() if 'MEDIA_STACK_NATIVE_FFMPEG' in os.environ else None
LIBS=pathlib.Path(os.environ['MEDIA_STACK_NATIVE_LIBS']).resolve() if 'MEDIA_STACK_NATIVE_LIBS' in os.environ else None
PROJECT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from plugins import runtime

def loopback():
    s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
    a=struct.pack('16sh',b'lo',0)
    flags=struct.unpack('16sh',fcntl.ioctl(s,0x8913,a)[:18])[1]
    fcntl.ioctl(s,0x8914,struct.pack('16sh',b'lo',flags|0x1|0x40))
    s.close()
    s=socket.socket();s.settimeout(.4)
    try:s.connect(('1.1.1.1',53))
    except OSError as e:
        assert getattr(e,'errno',None) in (101,113),e
        print('NETWORK_OUTBOUND_DENIED:',e,flush=True)
    else:
        raise AssertionError('network namespace has egress')
    finally:s.close()

def boot(name):
    data=ROOT/'data'
    for d in (data/'jellyfin/config',data/'jellyfin/cache',data/'jellyfin/log',ROOT/'home'):
        d.mkdir(parents=True, exist_ok=True)
    if not BIN or not FFMPEG or not LIBS:
        raise AssertionError('Native binary, FFmpeg and private lib dir are required')
    env=os.environ.copy();env.update({'DOTNET_SYSTEM_GLOBALIZATION_INVARIANT':'0',
                'HOME':str(ROOT/'home'), 'LD_LIBRARY_PATH':str(LIBS),'DOTNET_CLI_TELEMETRY_OPTOUT':'1'})
    args=[str(BIN),'--ffmpeg',str(FFMPEG),'--nowebclient','--nonetchange',
          '-d',str(data/'jellyfin'),'-c',str(data/'jellyfin/config'),
          '-C',str(data/'jellyfin/cache'),'-l',str(data/'jellyfin/log')]
    log_file=ROOT/f'{name}.stdout.log'
    ready=False
    with open(log_file,'wb') as f:
        p=subprocess.Popen(args,env=env,stdout=f,stderr=subprocess.STDOUT,
                           cwd=ROOT,start_new_session=True)
        try:
            start=time.monotonic()
            http_failures=0
            while time.monotonic()-start<35:
                if p.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen('http://127.0.0.1:8096/System/Info/Public',timeout=3) as r:
                        body=json.load(r)
                    if body.get('version')=='12.4.0':
                        ready=True
                        time.sleep(4)
                        if p.poll() is not None:ready=False
                        break
                except Exception as e:
                    if http_failures<4: print(name,'HTTP_NOT_READY',repr(e)[:300],flush=True)
                    http_failures+=1
                    time.sleep(.35)
        finally:
            # Stop the entire process group on failure/timeout; never orphan a
            # namespaced Jellyfin fixture.
            try:os.killpg(p.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:p.wait(timeout=7)
            except subprocess.TimeoutExpired:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                p.wait(timeout=5)
    logs=log_file.read_text(errors='replace')
    for line in logs.splitlines():
        if ('TheIntroDB' in line or 'Error while starting' in line or 'The database was unable' in line):
            print(name,'LOG:',line[:370])
    print(name,'HTTP_READY',ready,'EXIT',p.returncode, 'duration',round(time.monotonic()-start,1),flush=True)
    if 'Loaded plugin: TheIntroDB 1.3.1.0' not in logs or 'Startup complete' not in logs:
        raise AssertionError('Native Jellyfin did not load reviewed plugin or finish startup')
    if not ready:
        print('last logs:', '\n'.join(logs.splitlines()[-22:]),flush=True)
        raise AssertionError(name+' native Jellyfin boot failed')
    configfiles=list((data/'jellyfin').rglob('*TheIntroDB*'))
    print(name,'CONFIG_FILES',*[str(p.relative_to(data)) for p in configfiles],sep=' | ',flush=True)
    return logs

def main():
    action=sys.argv[1] if len(sys.argv)>1 else 'native'
    if action not in ('setup','native','verify'):
        raise SystemExit('Choose setup, native or verify')
    if action=='native':loopback()
    if action=='setup' and ROOT.exists():
        raise SystemExit('Fixture already exists; choose a NEW native-intro-* path')
    if action!='setup' and not ROOT.is_dir():
        raise SystemExit('Run setup first')
    ROOT.mkdir(exist_ok=True)
    data=ROOT/'data';data.mkdir(exist_ok=True)
    options=ROOT/'options.json'
    opts={'plugins':['theintrodb'],'intro_libraries':['TV Shows']}
    options.write_text(json.dumps(opts))
    j=json.loads((PROJECT/'plugins/manifest.json').read_text())
    intro=next(p.copy() for p in j['plugins'] if p['slug']=='theintrodb')
    intro['archive']=str(PROJECT/'plugins/vendor/theintrodb-safe-1.3.1.0.zip')
    bundles=ROOT/'bundles.json';bundles.write_text(json.dumps({'server_abi':'12.4.0.0','plugins':[intro]}))
    runtime.DATA=data
    if action=='setup':
        print('PLUGIN_INSTALL_PLAN',runtime.run('plan',options,bundles,data=data),flush=True)
        print('PLUGIN_APPLY',runtime.run('apply',options,bundles,data=data),flush=True)
        print('PLUGIN_VERIFY_BEFORE',runtime.run('verify',options,bundles,data=data),flush=True)
        return
    if action=='verify':
        print('PLUGIN_VERIFY_POST',runtime.run('verify',options,bundles,data=data),flush=True)
        return
    boot('fresh')
    boot('restart')
    xml=data/'jellyfin/plugins/configurations/TheIntroDB.xml'
    assert xml.is_file()
    for k in ('EnableOnDemandFetch','EnableAnonymousUsageReporting'):
        assert ET.parse(xml).getroot().find(k).text=='false', (k,xml.read_text())
    backup=xml.read_bytes()
    # Simulate migrated/edited XML with both unsafe flags requested. The
    # source guard denies malformed scopes; runtime network is isolated.
    for name,ids in (('bad-empty', ''),('bad-unknown','not-a-guid'),
                     ('bad-partial','f57383ab-4c04-405f-92e9-2486c6b8fc5d,not-a-guid')):
        tree=ET.parse(xml)
        tree.getroot().find('SelectedLibraryIds').text=ids
        tree.getroot().find('SelectedShowIds').text='b4af8ee6-67d6-430e-9354-489c48c902e9'
        tree.getroot().find('EnableOnDemandFetch').text='true'
        tree.getroot().find('EnableAnonymousUsageReporting').text='true'
        tree.write(xml, encoding='utf-8',xml_declaration=True)
        boot(name)
        assert ET.parse(xml).getroot().find('SelectedLibraryIds').text==(ids or None)
        print(name,'MALFORMED_SCOPE_PERSISTED_SOURCE_GUARD_REQUIRED',flush=True)
    xml.write_bytes(backup)
    boot('restored-valid-default')
    configfiles=list((data/'jellyfin').rglob('*TheIntroDB*'))
    for cf in configfiles:
        if cf.name.endswith('.xml'):
            print('CONFIG_XML',cf.name,cf.read_text(errors='replace')[:2000],flush=True)
    print('NATIVE_PASS',flush=True)

if __name__=='__main__':
    main()
