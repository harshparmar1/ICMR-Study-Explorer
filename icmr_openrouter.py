r"""Study Explorer V8 | OpenRouter education launcher, no source files overwritten.

Place this file beside app.py. Stop the old server and run:
    .\.venv\Scripts\python.exe .\icmr_openrouter.py --daily
The optional --test sends ONE public, generic question to OpenRouter, which
may charge a small fee. It prints the returned content. --check is offline.
Press Ctrl+C to stop. Use your original launcher to revert.

Configuration: OPENROUTER_API_KEY, OPENROUTER_MODEL and OPENROUTER_ENABLED
from the environment or a local .env, with OS values taking precedence.
No secret is saved by the launcher. Never commit .env or post the key in chat.
Only the fixed general topic and fixed public reference notes below are sent
by this add-on. Other questions remain under the original app's handling.
"""
from __future__ import annotations
import argparse
from dataclasses import dataclass, field
import getpass
import io
import json
import os
from pathlib import Path
import re
import sys
import threading
import unicodedata
from urllib import request, error
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parent
ENDPOINT='https://openrouter.ai/api/v1/chat/completions'
DEFAULT_MODEL='openai/gpt-4o-mini'
NHS='https://www.nhs.uk/conditions/piles-haemorrhoids/'
NIDDK='https://www.niddk.nih.gov/health-information/digestive-diseases/hemorrhoids/treatment'
REFS=[['NHS - Piles',NHS,None],['NIDDK - Hemorrhoid care',NIDDK,None]]
EXAMPLE='I have piles (hemorrhoids). What should I do, and what treatment is recommended according to ICMR guidelines?'
MODE='OpenRouter AI - General health information'
NOTICE='I could not verify a specific ICMR recommendation for piles in the local sources.'
SAFETY=('Have rectal bleeding assessed by a clinician. Get urgent medical help for fever or pus. '
        'Seek emergency care for heavy or continuous bleeding, large clots, fainting or severe pain.')
BASIC=('For mild symptoms, fibre-rich foods, adequate fluids and avoiding straining may help. '
       'A warm bath can ease discomfort. See a clinician if symptoms persist, worsen or recur.')
# General background, paraphrased from the NHS and NIDDK pages above.
NOTES=('Haemorrhoids are swollen blood vessels in or near the anus. Mild symptoms can improve with '
       'gradually increasing dietary fibre, drinking enough fluids if medically appropriate, '
       'avoiding straining and long toilet sessions, and taking warm baths for comfort. '
       'A clinician can evaluate persistent, worsening or recurrent symptoms. Office procedures '
       'such as rubber band ligation may be options for some internal haemorrhoids after examination. '
       'Rectal bleeding can have other causes and warrants assessment. Do not assume a diagnosis.')
SYSTEM=('Write an educational answer in plain English using only the supplied public notes. '
        'Describe self-care, when a clinician should assess symptoms and possible clinician-led care. '
        'Do not diagnose the reader, recommend an individual treatment, name medicines or specify doses. '
        'Never claim this is an ICMR guideline. Do not mention ICMR, medical authorities, URLs or citations. '
        'Write one or two short paragraphs, under 115 words, without a heading, in plain text. '
        'The app will separately display source links and urgent warning signs.')
PUBLIC_PROMPT=('What general care options are available for haemorrhoids (piles)? '
               'Explain how to manage mild symptoms and when a clinician may consider treatment. '
               'Public background notes: '+NOTES)
PATTERN=re.compile(r'\b(?:piles|piels|ha?emorr?h?oids?|ha?emorrhoidal|bavasir|bawasir|bavashir)\b|બવાસીર|મસા\b|बवासीर',re.I)
EXCLUDE=re.compile(r'\bpiles? of (?:files|books|cards|clothes|paper|data|rubbish|documents|money|rocks|wood|soil)\b|\b(?:excel|export|ranking|how many|csv|statistics|prevalence|compare|percentage|incidence)\b',re.I)
URGENT=re.compile(r'\b(?:heavy bleeding|heavy rectal bleeding|blood clots?|large clots?|bleeding (?:a lot|heavily|badly)|bleeding (?:non stop|nonstop|continuously)|non ?stop bleeding|continuous bleeding|bleeding (?:doesn t|does not|won t|will not|can t) stop|a lot of blood|lots of blood|large amounts? of blood|very painful|severe (?:anal |rectal |abdominal )?pain|unbearable pain|excruciating pain|fainted|fainting|feel faint|passed out|black (?:tarry )?stools?|tarry stools?|dizzy|dizziness)\b',re.I)
CONCERN=re.compile(r'\b(?:fever|pus|shivering|bloody|blood|bleed|bleeds|bleeding|high temperature|chills)\b',re.I)
SPECIAL=re.compile(r'\b(?:pregnan\w*|postpartum|breastfeed\w*|infant|baby|child\w*|toddler|paediatric|pediatric|blood thinner\w*|anticoagulant\w*)\b',re.I)
PRESCRIBE=re.compile(r'\b(?:diagnos\w*|prescri\w*|medication\w*|medicine\w*|drug\w*|pills?|tablets?|dosages?|doses?|mg|cream\w*|ointment\w*|should i take|can i take|should i stop|can i stop|do i have)\b|\d+\s*(?:mg|mcg|ml)\b',re.I)

@dataclass(frozen=True)
class Settings:
    enabled: bool
    key: str=field(repr=False)
    model: str=DEFAULT_MODEL

def settings(folder=ROOT,interactive=False):
    values={}
    filename=folder/'.env'
    if filename.is_file():
        for raw in filename.read_text(encoding='utf-8-sig').splitlines():
            raw=re.sub(r'^export\s+','',raw.strip())
            name,sep,val=raw.partition('=')
            if sep and name.strip() in {'OPENROUTER_ENABLED','OPENROUTER_API_KEY','OPENROUTER_MODEL'}:
                values[name.strip()]=re.sub(r'\s+#.*$','',val.strip()).strip().strip('"').strip("'")
    def read(k,default=''):
        return os.environ.get(k,values.get(k,default)).strip()
    enabled=read('OPENROUTER_ENABLED','true').lower() in ('1','true','on','yes')
    key=read('OPENROUTER_API_KEY')
    model=read('OPENROUTER_MODEL') or DEFAULT_MODEL
    if key.lower().startswith(('your_', 'paste_','replace_', 'insert_', '<')) or any(c.isspace() for c in key):
        key=''
    if interactive and enabled and not key and sys.stdin.isatty():
        print('Paste your OpenRouter key below for this process only, or press Enter for offline mode.')
        key=getpass.getpass('OpenRouter API key (hidden): ').strip()
    return Settings(enabled,key,model)

def status(cfg):
    if not cfg.enabled:
        return 'OPENROUTER_ENABLED is off. Set it to true and restart.'
    if not cfg.key:
        return 'Missing OPENROUTER_API_KEY. Put the key in your local .env or enter it privately at startup.'
    if not re.fullmatch(r'[a-zA-Z0-9][\w.:-]*(?:/[a-zA-Z0-9][\w.:-]*)?',cfg.model):
        return 'Check OPENROUTER_MODEL in your .env file.'
    return ''

class RouterError(Exception):
    pass

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def generate(cfg):
    """This function accepts settings only. No user text or record goes to the model."""
    problem=status(cfg)
    if problem:
        raise RouterError(problem)
    body={'model':cfg.model, 'temperature':0.15, 'max_tokens':420,
          'provider':{'data_collection':'deny'},
          'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':PUBLIC_PROMPT}]}
    req=request.Request(ENDPOINT,data=json.dumps(body).encode(),method='POST',
         headers={'Authorization':'Bearer '+cfg.key,'Content-Type':'application/json',
                  'Accept':'application/json'})
    errors={400:'Check the model and request settings.',401:'The API key was rejected.',
            402:'Check OpenRouter credits and spending limits.',403:'The provider or account denied access.',
            404:'Check the model ID and compatible provider privacy settings.',
            408:'The model timed out.',429:'Rate limit reached. Please wait before retrying.',
            502:'The model provider is temporarily unavailable.',503:'No suitable provider is available.'}
    def safe_failure(code):
        code=str(code)
        if not code.isdigit() or len(code)>4:
            code='unknown'
        return RouterError('OpenRouter error '+code+'. '+errors.get(int(code) if code.isdigit() else 0,
                                       'Check your OpenRouter account and selected model.'))
    try:
        with request.build_opener(NoRedirect()).open(req,timeout=24) as resp:
            obj=json.loads(resp.read(150000))
        if 'error' in obj:
            raise safe_failure(obj['error'].get('code'))
        choice=obj['choices'][0]
        text=choice['message']['content']
        if choice.get('finish_reason') in ('length','content_filter','error'):
            raise RouterError('The provider did not finish its response. Try a different chat model.')
    except error.HTTPError as exc:
        raise safe_failure(exc.code) from None
    except (error.URLError,TimeoutError,OSError):
        raise RouterError('Cannot reach OpenRouter. Check your connection and try again.') from None
    except (ValueError,KeyError,AttributeError,TypeError,IndexError,UnicodeError):
        raise RouterError('Unexpected API response. Check your model settings.') from None
    if (not isinstance(text,str) or not text.strip() or len(text)>2400 or
        re.search(r'https?://|\bICMR\b|Indian Council|\b(?:mg|mcg|ml|tablets?|antibiotics?|prescribe|hydrocortisone)\b|\d\s*(?:mg|ml|mcg)|\byou (?:definitely )?have (?:piles|ha?emorrhoids)|[<>]',text,re.I)):
        raise RouterError('The generated answer failed the content checks.')
    return text.strip()

def result(mode,text,refs=REFS,provider='local'):
    return dict(mode=mode,text=text,rows=[],sources=[r[:] for r in refs],scope='latest',
                source=mode,source_type=provider,provider=provider,
                is_icmr_verified=False,verified=False,source_label=mode)

def answer_topic(q,cfg):
    """Only called when a supported topic is selected. Other chatbot features stay local."""
    import guidance,clinical
    q=unicodedata.normalize('NFKC',q)
    alert=guidance.emergency(q)
    if alert:
        return result(alert['mode'],alert['text'],alert.get('sources',[]))
    words=' '.join(re.findall(r'\w+',q.casefold()))
    if URGENT.search(words):
        return result('Possible emergency','Seek emergency care now. In India, call 112 or have someone take you to an emergency department. Do not wait for the chatbot.',[['India emergency response','https://112.gov.in/',None],REFS[0]])
    if CONCERN.search(words):
        return result('Urgent clinical assessment','Prompt medical assessment is important. Do not assume bleeding is due to piles. '+SAFETY)
    if SPECIAL.search(words) or PRESCRIBE.search(words):
        return result('Personal care','A clinician should assess the situation before selecting a medicine, procedure or dose. '+SAFETY)
    # Let the installed workflow engine check for an actual reviewed local summary first.
    # The V8 list has no piles summary. An unrelated PDF hit is not evidence for treatment.
    local=clinical.clinical(q)
    if local and ('educational summary' in local.get('mode','').lower() and
                  any(PATTERN.search(str(r[0])) for r in local.get('sources',[]) if r)):
        return dict(local,scope='latest')
    if local and local.get('mode') in ('Possible emergency','Scope check'):
        return dict(local,scope='latest')
    if re.search(r'\b(?:icmr only|only icmr|offline only|local only|no ai|no openrouter|do not send|do not share)\b',words):
        return result('Local sources only',NOTICE,[['ICMR workflow index','https://www.icmr.gov.in/standard-treatment-workflows-stws',None]])
    try:
        text=generate(cfg)
        return result(MODE,NOTICE+' The following is general AI information.\n\n'+text+'\n\n'+SAFETY,provider='openrouter')
    except RouterError as exc:
        return result('Local information - OpenRouter unavailable',str(exc)+'\n\n'+NOTICE+'\n\n'+BASIC+'\n\n'+SAFETY)

def supports(q):
    return bool(PATTERN.search(q) and not EXCLUDE.search(q))

def make_handler(base,cfg):
    class ChatHandler(base):
        def do_POST(self):
            if self.path!='/ask' or self.headers.get_content_type()!='application/json':
                return super().do_POST()
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096:
                    raise ValueError
                raw=self.rfile.read(n)
                q=json.loads(raw)['q']
                if not isinstance(q,str) or not 0<len(q.strip())<=160:
                    raise ValueError
            except (KeyError,TypeError,ValueError):
                return self.send_error(400)
            if not supports(q):
                # Replay for the original handler, including user's installed greeting fix.
                old=self.rfile
                try:
                    self.rfile=io.BytesIO(raw)
                    return super().do_POST()
                finally:
                    self.rfile=old
            port=self.server.server_port
            hosts={'127.0.0.1:'+str(port),'localhost:'+str(port)}
            if self.headers.get('Host','').lower() not in hosts:
                return self.send_error(403)
            origin=self.headers.get('Origin')
            if origin and origin not in {'http://'+x for x in hosts}:
                return self.send_error(403)
            try:
                out=answer_topic(q,cfg)
            except Exception as exc:
                print('Local integration error:',type(exc).__name__,flush=True)
                out=result('Local information - check server','The integration could not confirm the local workflow. '+BASIC+'\n\n'+SAFETY)
            return self.send_bytes(json.dumps(out).encode('utf-8'),'application/json')

        def send_bytes(self,data,mime):
            if self.path=='/' and mime.startswith('text/html'):
                # Derive the visible label from the actual provider, never a hardcoded ICMR tag.
                badge=b'<div id="icmr-or-active" style="font:13px system-ui;padding:8px 5%;background:#e1f3ef;color:#145447">Study Explorer + OpenRouter &middot; Piles education &middot; '+(b'Local only (check terminal)' if status(cfg) else b'Configured')+b'</div>'
                if b'</header>' in data:
                    data=data.replace(b'</header>',b'</header>'+badge,1)
                elif b'</body>' in data:
                    data=data.replace(b'</body>',badge+b'</body>',1)
                # A customised dashboard may hardcode a generic badge. Neutralize the
                # literal label in memory only. The response mode carries provenance.
                data=data.replace(b'ICMR Verified Data',b'Answer source below')
            return super().send_bytes(data,mime)
    return ChatHandler

def main():
    p=argparse.ArgumentParser(description='Local Study Explorer V8 with a limited OpenRouter fallback for piles education.')
    p.add_argument('--daily',action='store_true',help='Keep existing ICMR background checks enabled')
    p.add_argument('--port',type=int,default=8000)
    test=p.add_mutually_exclusive_group()
    test.add_argument('--test',action='store_true',help='Send one generic request to OpenRouter. This may use credits.')
    test.add_argument('--check',action='store_true',help='Read configuration without sending an API request')
    args=p.parse_args()
    os.chdir(ROOT)
    cfg=settings(interactive=not args.check)
    print('OpenRouter model:',cfg.model if not status(cfg) else '(check settings)')
    print(status(cfg) or 'Key configured. Sending only a fixed, impersonal question for general piles information.')
    if args.check:
        return int(bool(status(cfg)))
    if args.test:
        try:
            print(MODE)
            print(generate(cfg))
            print(SAFETY)
            return 0
        except RouterError as exc:
            print(str(exc))
            return 1
    if not all((ROOT/name).is_file() for name in ('app.py','guidance.py','clinical.py','research8.py')):
        print('Place icmr_openrouter.py inside your ICMR-Study-Explorer V8 folder, beside app.py.')
        return 1
    try:
        import app,clinical,guidance
    except ImportError as exc:
        print('Missing module:',exc.name,'- run the project virtual environment and install requirements.txt.')
        return 1
    if not (hasattr(app,'Handler') and hasattr(app.Handler,'send_bytes') and hasattr(app,'ThreadingHTTPServer')):
        print('Different app.py server layout. Use the official Study Explorer V8 project or the --test option.')
        return 1
    try:
        server=app.ThreadingHTTPServer(('127.0.0.1',args.port),make_handler(app.Handler,cfg))
    except OSError:
        print('Port unavailable. Stop the current server with Ctrl+C or try --port 8001.')
        return 1
    with server:
        if hasattr(app,'snapshot') and hasattr(app,'stats'):
            app.snapshot('indicators',app.stats)
        if args.daily:
            for task in (clinical.monitor,guidance.monitor,app.daily):
                threading.Thread(target=task,daemon=True).start()
        print('Open http://127.0.0.1:'+str(server.server_port)+' and refresh with Ctrl+F5. Press Ctrl+C to stop.',flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0

if __name__=='__main__':
    raise SystemExit(main())
