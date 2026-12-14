"""Build a deterministic, commit-bound development ZIP. No deployment or release publication."""
import argparse,hashlib,io,json,re,stat,struct,subprocess,sys,zipfile,zlib
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PREFIX='Polygon-3.0-development/'
PREVIEW_PREFIX='Polygon-3.0-preview/'
SHA=re.compile(r'[0-9a-f]{40}')
# Exact distribution scope; no installer that can reconstruct the live server.
RUNTIME="""bot.py discord_channel_compat.py design.py identity.py identity_ui.py brand_migration.py entry_panels.py core.py experience.py service_status.py editorial.py editorial_delivery.py publications.py publication_access.py publication_hooks.py knowledge.py knowledge_catalog.py knowledge_ui.py learning.py learning_catalog.py learning_ui.py community_roles.py community_ui.py verification.py verification_ui.py verification_grant.py verification_service.py launch_gate.py staff_appointments.py role_permissions.py role_names.py topology_migration.py directory_ui.py spark.py spark_proactive.py spark_ui.py moderation.py moderation_ui.py desk.py desk_ui.py culture.py culture_ui.py voice.py voice_ui.py events.py events_ui.py opportunities.py opportunities_access.py opportunities_catalog.py opportunities_ui.py observatory.py observatory_ui.py challenges.py challenge_ui.py challenge_catalog.py challenge_forum.py challenge_forum_ui.py learning_drills.py learning_drills_ui.py learning_journey.py learning_journey_ui.py learning_practice.py learning_review.py learning_review_ui.py runtime_lock.py recovery.py navigator.py navigator_ui.py permission_audit.py permission_audit_ui.py recognition.py recognition_ui.py intelligence.py intelligence_ui.py gateway.py gateway_ui.py event_notifications.py event_notifications_ui.py worker_health.py worker_health_ui.py audit_stream.py audit_stream_ui.py guard.py guard_containment.py guard_links.py guard_ui.py guard_reactions.py audit_sources.py audit_retention.py digests.py digest_ui.py run.py start.py production.py prepare_upgrade.py preflight.py""".split()
BRAND_ASSETS=tuple('assets/brand/'+p for p in (
    'CYLAB_barvy_a_pismo.json','CYLAB_avatar_1080.png','CYLAB_symbol-Y_barevne.png','CYLAB_napis_inverzni.png','CYLAB_plna-sestava_inverzni.png','separator.png',
    'services/safety.png','services/desk.png','services/directorate.png','services/learning.png','services/observatory.png','services/security.png','services/labaccess.png','services/journal.png','services/events.png','services/opportunities.png',
    'banners/welcome.png','banners/rules.png','banners/directory.png','banners/desk.png','banners/learning.png','banners/challenges.png','banners/knowledge.png','banners/events.png','banners/opportunities.png','banners/labaccess.png','banners/ideas.png','banners/observatory.png',
))
FILES=tuple(sorted(set(RUNTIME+list(BRAND_ASSETS)+['README.md','requirements.txt','Dockerfile','compose.yaml','.env.example','.dockerignore','scripts/smoke_runtime.py','scripts/package_candidate.py','scripts/community_reform.py','scripts/prune_inventory.py','scripts/prune_dependencies.py','scripts/prune_empty_channels.py','scripts/prune_roles.py','scripts/compact_legacy_roles.py','scripts/review_live_topology.py','scripts/prepare_compact_state.py','scripts/apply_community_layout.py','scripts/retire_live_stats.py','scripts/consolidate_public.py'])))
# Only the fresh-server installer, its inputs and provisional artwork.
# Never include upgrade, publish, operator state, backup or ad hoc scripts.
INSTALLER_FILES=tuple('installer/'+p for p in (
    'README.md','install.py','builder.py','config.py','permissions.py','roles.json',
    'assets/server.png','assets/brief.png','assets/events.png','assets/journal.png',
    'assets/labaccess.png','assets/news.png','assets/security.png',
    'assets/roles/administrator.png','assets/roles/community-manager.png',
    'assets/roles/contributor.png','assets/roles/core-team.png','assets/roles/directorate.png',
    'assets/roles/founder.png','assets/roles/honorary-member.png','assets/roles/mentor.png',
    'assets/roles/moderator.png','assets/roles/polygon-fellow.png'))
PREVIEW_FILES=tuple(sorted(set(FILES+INSTALLER_FILES+('preview.py',))))
MAX_FILE=2*1024*1024
MAX_TOTAL=20*1024*1024
def git(root,*args):
    return subprocess.check_output(['git','-C',str(root),*args],stderr=subprocess.DEVNULL)
def hash_bytes(b):return hashlib.sha256(b).hexdigest()
def validate_png(path,data):
    """Reject missing, truncated or CRC-corrupted PNG assets."""
    if len(data)<33 or not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError(f'Corrupted PNG header: {path}')
    pos=8;saw_ihdr=False;saw_iend=False
    while pos+12<=len(data):
        length,=struct.unpack('>I',data[pos:pos+4])
        ctype=data[pos+4:pos+8]
        end=pos+8+length
        if end+4>len(data):raise ValueError(f'Truncated PNG chunk: {path}')
        payload=data[pos+8:end]
        crc,=struct.unpack('>I',data[end:end+4])
        if (zlib.crc32(ctype+payload)&0xFFFFFFFF)!=crc:
            raise ValueError(f'Corrupted PNG CRC: {path}')
        if not saw_ihdr:
            if ctype!=b'IHDR' or length!=13:raise ValueError(f'Invalid PNG IHDR: {path}')
            w,h=struct.unpack('>II',payload[:8])
            if w<=0 or h<=0:raise ValueError(f'Invalid PNG dimensions: {path}')
            saw_ihdr=True
        if ctype==b'IEND':
            if length!=0 or end+4!=len(data):raise ValueError(f'Invalid PNG IEND: {path}')
            saw_iend=True;break
        pos=end+4
    if not (saw_ihdr and saw_iend):raise ValueError(f'Incomplete PNG: {path}')
def validate_assets(files):
    for p,data in files.items():
        if p.endswith('.png'):validate_png(p,data)
        elif p=='assets/brand/CYLAB_barvy_a_pismo.json':
            parsed=json.loads(data.decode('utf-8'))
            if not isinstance(parsed,dict) or not parsed:raise ValueError(f'Invalid brand JSON: {p}')
def entries(root,commit,preview=False):
    required=PREVIEW_FILES if preview else FILES
    if not SHA.fullmatch(commit):raise ValueError('Specify an exact full commit SHA.')
    if git(root,'rev-parse','--verify',commit+'^{commit}').decode().strip()!=commit:raise ValueError('Commit mismatch.')
    result={}
    for line in git(root,'ls-tree','-r','-z',commit).split(b'\0'):
        if not line:continue
        info,raw=line.split(b'\t',1)
        mode,kind,oid=info.decode('ascii').split()
        path=raw.decode('utf-8')
        if path not in required and not re.fullmatch(r'docs/[A-Z][A-Z0-9_-]*\.md',path):continue
        if mode not in ('100644','100755') or kind!='blob':raise ValueError('Non-regular distribution entry.')
        size=int(git(root,'cat-file','-s',oid))
        if not 0<=size<=MAX_FILE:raise ValueError('Distribution entry exceeds limit.')
        result[path]=git(root,'cat-file','blob',oid)
    if not set(required)<=result.keys():raise ValueError('Missing required distribution files.')
    if 'docs/RELEASE.md' not in result or 'docs/UPGRADE.md' not in result:raise ValueError('Missing acceptance documentation.')
    if sum(map(len,result.values()))>MAX_TOTAL:raise ValueError('Distribution exceeds limit.')
    validate_assets(result)
    # Refuse a Dockerfile that references a missing runtime module.
    for line in result['Dockerfile'].decode().splitlines():
        if line.startswith('COPY ') and line.endswith(' ./'):
            if not set(line.split()[1:-1])<=result.keys():raise ValueError('Incomplete Docker runtime.')
    return result
def manifest(commit,files,preview=False):
    return {'format':1,'commit':commit,'channel':'staging-preview' if preview else 'development','production_ready':False,
        'files':{p:{'sha256':hash_bytes(b),'size':len(b)} for p,b in sorted(files.items())}}
def write_entry(z,path,data,prefix=PREFIX):
    i=zipfile.ZipInfo(prefix+path,date_time=(1980,1,1,0,0,0))
    i.create_system=3;i.external_attr=(stat.S_IFREG|0o644)<<16
    i.compress_type=zipfile.ZIP_DEFLATED
    z.writestr(i,data,compresslevel=9)
def build(root,commit,out,preview=False):
    files=entries(root,commit,preview);m=manifest(commit,files,preview)
    prefix=PREVIEW_PREFIX if preview else PREFIX
    out=Path(out)
    # Exclusive creation; never overwrite a previous candidate.
    with out.open('xb') as fd:
        try:
            with zipfile.ZipFile(fd,'w') as z:
                for p,b in sorted(files.items()):write_entry(z,p,b,prefix)
                write_entry(z,'PACKAGE.json',(json.dumps(m,sort_keys=True,indent=2)+'\n').encode(),prefix)
        except BaseException:
            fd.close();out.unlink(missing_ok=True);raise
    verify(out,commit)
    return m
def verify(path,commit=None):
    if commit is not None and not SHA.fullmatch(commit):raise ValueError('Invalid expected commit.')
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)>250 or len({i.filename for i in infos})!=len(infos):raise ValueError('Duplicate or excessive archive entries.')
        preview=bool(infos and infos[0].filename.startswith(PREVIEW_PREFIX))
        prefix=PREVIEW_PREFIX if preview else PREFIX
        required=PREVIEW_FILES if preview else FILES
        files={}
        total=0
        for i in infos:
            if not i.filename.startswith(prefix):raise ValueError('Unexpected archive root.')
            p=i.filename[len(prefix):]
            if p not in required and p!='PACKAGE.json' and not re.fullmatch(r'docs/[A-Z][A-Z0-9_-]*\.md',p):raise ValueError('Unexpected archive path.')
            if stat.S_IFMT(i.external_attr>>16)!=stat.S_IFREG or not 0<=i.file_size<=MAX_FILE:raise ValueError('Unsafe archive entry.')
            total+=i.file_size
            if total>MAX_TOTAL:raise ValueError('Archive exceeds limit.')
            files[p]=z.read(i)
        m=json.loads(files.pop('PACKAGE.json'))
        sha=m.get('commit','')
        if not SHA.fullmatch(sha) or (commit is not None and sha!=commit):raise ValueError('Unexpected commit.')
        if not set(required)<=files.keys() or not {'docs/RELEASE.md','docs/UPGRADE.md'}<=files.keys():raise ValueError('Incomplete archive.')
        validate_assets(files)
        if m!=manifest(sha,files,preview):raise ValueError('Manifest or content mismatch.')
        return m
def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='action',required=True)
    b=sub.add_parser('build');b.add_argument('--commit',required=True);b.add_argument('--out',required=True);b.add_argument('--preview',action='store_true')
    v=sub.add_parser('verify');v.add_argument('archive');v.add_argument('--commit')
    a=p.parse_args()
    try:
        m=build(ROOT,a.commit,a.out,a.preview) if a.action=='build' else verify(a.archive,a.commit)
        print(f"OK: development candidate {m['commit']} · {len(m['files'])} files · NOT production approved")
    except (ValueError,TypeError,KeyError,OSError,zipfile.BadZipFile,subprocess.CalledProcessError) as e:
        p.exit(1,'PACKAGE FAILED: '+str(e)+'\n')
if __name__=='__main__':main()
