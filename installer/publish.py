#!/usr/bin/env python3
"""Post a reviewed editorial message via an existing Discord webhook. No persistent token."""
import argparse,getpass,json,os,re,sys,time
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
p=argparse.ArgumentParser(description=__doc__);p.add_argument('title');p.add_argument('body',type=Path);p.add_argument('--source');p.add_argument('--kind',choices=['bulletin','brief','security','lab','events','open-lab'],default='bulletin');a=p.parse_args()
url=os.getenv('POLYGON_WEBHOOK_URL') or getpass.getpass('Discord webhook URL (hidden): ')
if not re.fullmatch(r'https://discord\.com/api(?:/v10)?/webhooks/\d{17,22}/[A-Za-z0-9._-]+',url):sys.exit('Invalid Discord webhook URL')
text=a.body.read_text(); colors={'bulletin':0xD4B16A,'brief':0x91B2D0,'security':0xDC7777,'lab':0x83B9AA,'events':0xCFB4E8,'open-lab':0x83B9AA}
if a.source and not a.source.startswith('https://'):sys.exit('Source must be HTTPS')
if len(a.title)>256 or len(text)>4000:sys.exit('Embed too long')
e=dict(title=a.title,description=text,color=colors[a.kind],footer={'text':'POLYGON / '+a.kind.upper()})
if a.source:e['url']=a.source
body={'embeds':[e],'allowed_mentions':{'parse':[]}}
for _ in range(5):
 try:
    with urlopen(Request(url+'?wait=true',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','User-Agent':'PolygonPublisher/1.0'},method='POST'),timeout=30) as res: print('Published message ID:',json.load(res)['id']);break
 except HTTPError as ex:
    if ex.code==429:time.sleep(float(json.loads(ex.read()).get('retry_after',1))+.25);continue
    sys.exit('Webhook HTTP error '+str(ex.code))
 except OSError:sys.exit('Network error; verify whether the message was delivered before retrying.')
else:sys.exit('Rate limit retries exhausted')
