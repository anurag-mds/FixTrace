"""Explicit opt-in local benchmark. --cold evicts only qwen3:1.7b before timing."""
import asyncio
from pathlib import Path
import sys
from time import perf_counter
import httpx

sys.path.insert(0,str(Path.cwd()))
from backend.inference import HOST,MODEL,available,infer

samples=[
    ("English","There is a pothole on Lake Road near Central Library.","Pothole","Lake Road","Central Library"),
    ("Hindi","गांधी मार्ग पर सिटी अस्पताल के पास कचरा जमा है।","Garbage accumulation","गांधी मार्ग","सिटी अस्पताल"),
    ("Hinglish","MG Road par Metro Gate ke paas streetlight kharab hai.","Broken streetlight","MG Road","Metro Gate"),
    ("Missing","There is a pothole.","Pothole","",""),
    ("Unsupported","Write a poem about the moon.","Other","","")
]


async def main():
    assert await available(), "Ollama model is unavailable"
    async with httpx.AsyncClient(trust_env=False,timeout=60) as c:
        async def loaded():
            return any(m["name"]==MODEL for m in (await c.get(HOST+"/api/ps")).json()["models"])
        if "--cold" in sys.argv and await loaded():
            (await c.post(HOST+"/api/generate",json={"model":MODEL,"keep_alive":0,"stream":False})).raise_for_status()
            for _ in range(40):
                if not await loaded():
                    break
                await asyncio.sleep(.25)
            assert not await loaded()
        failures=[]
        for name,text,category,street,landmark in [samples[0],*samples]:
            state="warm" if await loaded() else "cold"
            start=perf_counter()
            try:
                output=await infer(text,"benchmark")
                latency=perf_counter()-start
                good=output.intent=="unsupported" if name=="Unsupported" else (
                    output.intent=="prepare" and (output.category,output.street,output.landmark)==(category,street,landmark))
                print(state,name,round(latency,2),"PASS" if good else "FAIL",ascii(output.model_dump()),flush=True)
                if not good:
                    failures.append(name)
            except Exception as exc:
                print(state,name,round(perf_counter()-start,2),str(exc),flush=True)
                failures.append(name)
        assert not failures,failures

if __name__=="__main__":
    asyncio.run(main())
