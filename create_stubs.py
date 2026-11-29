import os

stubs = ['auth','setup','users','branches','config','persons','duplicates','cases','evidence','graph','analytics','finance','hotspots','search','alerts','access_requests','notifications','imports','reports','chat','audit','dashboard','stream']
services = ['person_service','dedupe_service','case_service','import_service','dashboard_service','report_service','chat_service','alert_service','access_service','notification_service']

base = r'c:\Users\heman\OneDrive\New folder\projects\netragraph\backend\app'

router_dir = os.path.join(base, 'routers')
os.makedirs(router_dir, exist_ok=True)
open(os.path.join(router_dir, '__init__.py'), 'a').close()

for name in stubs:
    path = os.path.join(router_dir, f'{name}.py')
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f'# {name} router - stub\nfrom fastapi import APIRouter\nrouter = APIRouter(tags=["{name}"])\n')
        print(f'Created router: {name}')

service_dir = os.path.join(base, 'services')
os.makedirs(service_dir, exist_ok=True)
open(os.path.join(service_dir, '__init__.py'), 'a').close()

for name in services:
    path = os.path.join(service_dir, f'{name}.py')
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(f'# {name} - stub. Implemented in a later milestone.\n')
        print(f'Created service: {name}')

# Pipeline stubs
pipeline_base = os.path.join(base, 'pipeline')
pipeline_dirs = {
    '': ['tasks.py','cleaning.py','resolve.py','graph_load.py','summarise.py','llm.py'],
    'parsers': ['pdf.py','docx.py','tabular.py','image.py','text.py'],
    'extract': ['rules.py','ner.py','relations.py'],
    'analytics': ['centrality.py','communities.py','link_prediction.py','ranking.py','finance.py','similar.py','hotspots.py'],
}
for subdir, files in pipeline_dirs.items():
    d = os.path.join(pipeline_base, subdir) if subdir else pipeline_base
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, '__init__.py'), 'a').close()
    for fn in files:
        p = os.path.join(d, fn)
        if not os.path.exists(p):
            with open(p, 'w', encoding='utf-8') as f:
                f.write(f'# {fn} - stub\n')
            print(f'Created pipeline: {subdir}/{fn}')

# Workers
workers_dir = os.path.join(base, 'workers')
os.makedirs(workers_dir, exist_ok=True)
open(os.path.join(workers_dir, '__init__.py'), 'a').close()

# Schemas
schemas_dir = os.path.join(base, 'schemas')
os.makedirs(schemas_dir, exist_ok=True)
open(os.path.join(schemas_dir, '__init__.py'), 'a').close()

print('All stubs created.')
