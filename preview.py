#!/usr/bin/env python3
"""Local first-look wizard for a separate, private Discord guild only."""
import argparse,getpass,os,subprocess,sys
from pathlib import Path
from core import GUILD,snowflake,load_install,staging_target
from runtime_lock import exclusive_runtime

ROOT=Path(__file__).resolve().parent
GATEWAY_KEYS=('POLYGON_CYRIS_ORIGIN','POLYGON_INTRANET_ORIGIN','POLYGON_GITHUB_RELEASE')

def clean_environment():
    # Ignore inherited production targets, optional integrations and old tokens.
    return {k:v for k,v in os.environ.items() if not k.startswith('POLYGON_') and k not in ('DISCORD_TOKEN','DISCORD_BOT_TOKEN','DISCORD_GUILD_ID','POLYGON_WEBHOOK_URL')}

def gateway_environment(source):
    # Only the three fixed read-only adapter settings can cross the Preview
    # environment boundary. The runtime validates HTTPS origins and flags.
    values={k:source[k] for k in GATEWAY_KEYS if k in source}
    if not any(values.get(k,'') for k in GATEWAY_KEYS[:2]) and values.get('POLYGON_GITHUB_RELEASE','0')=='0':
        raise ValueError('Nejprve nakonfiguruj alespoň jeden schválený Gateway adaptér.')
    if values.get('POLYGON_GITHUB_RELEASE','0') not in ('0','1'):
        raise ValueError('POLYGON_GITHUB_RELEASE musí být 0 nebo 1.')
    return values

def target(value,root=ROOT):
    gid=snowflake(value)
    if gid==GUILD:raise ValueError('Produkční server je zakázán.')
    installer=root/'installer'
    if installer.is_symlink() or not (installer/'install.py').is_file():raise ValueError('Chybí instalátor ze stejného balíčku.')
    data=root/'preview-data'/str(gid)
    if (root/'preview-data').is_symlink() or data.is_symlink() or (installer/'state').is_symlink():raise ValueError('Použij samostatný lokální adresář bez symbolických odkazů.')
    return gid,installer,data

def main():
    if sys.version_info<(3,11):raise ValueError('Použij Python 3.11–3.13.')
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--guild',help='ID nového soukromého testovacího serveru')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--invite',metavar='APPLICATION_ID',help='Pouze vypíše odkaz pro dočasnou instalaci')
    mode.add_argument('--check',action='store_true',help='Pouze read-only kontrola instalátoru; vyžaduje dočasný Administrator')
    mode.add_argument('--gateway',action='store_true',help='Výslovně povolí schválené read-only Gateway adaptéry z prostředí')
    a=p.parse_args()
    if a.invite:
        app=snowflake(a.invite)
        print(f'https://discord.com/oauth2/authorize?client_id={app}&scope=bot%20applications.commands&permissions=8')
        return
    gid,installer,data=target(a.guild or input('ID nového soukromého testovacího serveru: ').strip())
    print('PREVIEW / pouze soukromý testovací server. Existující produkční server nepoužívej.')
    print('Použij existující aplikaci, ale nejprve zastav všechny ostatní procesy se stejným tokenem.')
    if input(f'Potvrď ID testovacího serveru {gid}: ').strip()!=str(gid):raise ValueError('Potvrzení nesouhlasí.')
    gateway={}
    if a.gateway:
        gateway=gateway_environment(os.environ)
        print('Gateway může číst pouze pevné cesty schválených HTTPS API a veřejné GitHub vydání. Ověř povolené síťové trasy; žádné další integrace se nezapnou.')
        if input(f'Potvrď read-only Gateway zadáním GATEWAY {gid}: ').strip()!=f'GATEWAY {gid}':
            raise ValueError('Gateway nebyl potvrzen.')
    token=getpass.getpass('Token existujícího bota (skrytý vstup): ').strip()
    if not token:raise ValueError('Chybí token.')
    env=clean_environment()
    install_env={**env,'DISCORD_BOT_TOKEN':token}
    cmd=[sys.executable,str(installer/'install.py'),'--guild',str(gid)]
    marker=installer/'state'/f'{gid}-verified.json'
    if marker.is_symlink():raise ValueError('Neplatná evidence instalace.')
    # Do not rerun installer after a verified setup just to start the runtime.
    if a.check:
        subprocess.run([*cmd,'--check'],cwd=installer,env=install_env,check=True)
        return
    if not marker.exists():
        if data.exists() and any(data.iterdir()):raise ValueError('Runtime data existují bez ověřené instalační evidence.')
        # Local installer lock, separate from runtime state; no concurrent installs.
        with exclusive_runtime(installer/'preview-locks'/str(gid)):
            if not marker.exists():
                subprocess.run([*cmd,'--check'],cwd=installer,env=install_env,check=True)
                print('Následuje instalace struktury pouze do potvrzeného testovacího serveru.')
                subprocess.run(cmd,cwd=installer,env=install_env,check=True)
        if not marker.is_file():raise ValueError('Instalátor nedoložil ověření.')
    load_install(installer,gid)
    staging_target(gid,gid,installer,data)
    print('Spouštím Preview; DM, content intent a automatické sankce jsou vypnuté. Gateway: '+('výslovně povolené adaptéry' if a.gateway else 'vypnuto')+'.')
    print('Po POLYGON ONLINE otevři /polygon nebo /zacni. Stop: Ctrl+C. Produkční proces spusť až po ukončení Preview.')
    subprocess.run([sys.executable,str(ROOT/'start.py'),'--guild',str(gid),'--installer',str(installer),'--data',str(data)],cwd=ROOT,env={**env,**gateway,'DISCORD_TOKEN':token},check=True)

if __name__=='__main__':
    try:main()
    except (ValueError,OSError,RuntimeError,KeyError,subprocess.CalledProcessError) as e:
        sys.exit('PREVIEW FAILED: '+str(e))
