import sys,json,dataclasses
sys.path.insert(0,'/data/evals/code')
import suites
from kinchart.db import session_factory
from kinchart.ai.llm import LLM, LLMConfig
from kinchart.ingest import pdf
from kinchart.ingest.extract import extract_image
from kinchart.ingest.pipeline import find_header, parse_date
model=sys.argv[1]
cfg=LLMConfig(provider="ollama",base_url="http://host.docker.internal:11434/v1",model=model,vision_model=model,supports_tools=None,supports_vision=True)
llm=LLM(cfg)
out=[]
for r in suites.make_reports():
    if not r["level"]: continue
    pages,_=pdf.texts_with_ocr(r["data"])
    h=find_header(pages[0]).get("collected_on")
    rep=extract_image(llm,pdf.render_page(r["data"],0)).get("report") or {}
    raw=rep.get("collected_on"); got=parse_date(raw)
    t=r["on"]
    kind="ok" if got==t else "none" if got is None else "swap" if (got.day,got.month,got.year)==(t.month,t.day,t.year) else "other"
    row=dict(id=r["id"],base=r["base"],level=r["level"],truth=str(t),raw=raw,kind=kind,rules=str(h))
    print(row,flush=True); out.append(row)
json.dump(out,open(f"/data/evals/date-diag-{model.replace(':','_')}.json","w"),indent=0)
