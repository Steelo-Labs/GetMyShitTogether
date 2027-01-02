# compiles every template of a Django project: a tag or file that is gone shows here
import os,sys,pathlib
sys.path.insert(0,os.getcwd()); os.environ.setdefault("DJANGO_SETTINGS_MODULE",sys.argv[1])
import django; django.setup()
from django.template.loader import get_template
bad=0;n=0
for p in sorted(pathlib.Path(".").rglob("templates/**/*")):
    if p.is_file() and p.suffix in (".html",".txt"):
        n+=1
        try: get_template(p.as_posix().split("templates/",1)[1])
        except Exception as e: bad+=1; print("BAD",p,type(e).__name__,e)
print(n,"templates,",bad,"bad"); sys.exit(bool(bad))
