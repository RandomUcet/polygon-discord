#!/usr/bin/env python3
"""One-command local launch. Secrets remain in process environment, not config."""
import argparse, getpass, importlib.util, os, subprocess, sys, venv
from pathlib import Path
from core import GUILD, load_install
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser();p.add_argument('--installer',type=Path,default=Path.home()/'Downloads/Polygon-Discord-Installer-1.0');p.add_argument('--guild',type=int,default=GUILD);p.add_argument('--data',type=Path,default=ROOT/'data');p.add_argument('--welcome',action='store_true');p.add_argument('--authorize-publishing',action='store_true');a=p.parse_args()
    load_install(a.installer,a.guild)
    from core import State
    State(a.data/'state.json',a.guild)
    if (a.data.parent/'upgrade-report.json').exists():
        sys.exit('Offline migrační kopie není schválena k produkčnímu spuštění. Použij až finální postup vydání.')
    exe=ROOT/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not exe.exists():venv.EnvBuilder(with_pip=True).create(ROOT/'.venv')
    check=subprocess.run([str(exe),'-c','import discord; assert (discord.version_info.major, discord.version_info.minor) >= (2, 6) and discord.version_info.major < 3'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    if check.returncode:subprocess.check_call([str(exe),'-m','pip','install','-r',str(ROOT/'requirements.txt')])
    token=os.environ.get('DISCORD_TOKEN') or getpass.getpass('Polygon Bot token (hidden): ').strip()
    if not token:sys.exit('Chybí token')
    if a.authorize_publishing:
        sys.exit('Používáme jediného bota. Spusť bez --authorize-publishing.')
    if input(f'Potvrď ID serveru {a.guild}: ').strip()!=str(a.guild):sys.exit('Zrušeno')
    env={**os.environ,'DISCORD_TOKEN':token,'POLYGON_GUILD':str(a.guild),'POLYGON_INSTALLER':str(a.installer.resolve()),'POLYGON_DATA':str(a.data.resolve()),'POLYGON_WELCOME':'1' if a.welcome else '0'}
    os.chdir(ROOT);os.execve(str(exe),[str(exe),str(ROOT/'run.py')],env)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,RuntimeError,subprocess.CalledProcessError) as e:sys.exit('START FAILED: '+str(e))
