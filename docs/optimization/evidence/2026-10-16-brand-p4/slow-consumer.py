"""Real HTTP backpressure probe against the unchanged production SSE route.
Synthetic job/repository and queue telemetry are test instrumentation only.
"""
import asyncio
import json
import multiprocessing
import threading
import time
from types import SimpleNamespace

import httpx
import uvicorn
from fastapi import FastAPI
import primer3.web.api.v1.jobs as jobs_api


def serve():
    stats = {'queue_peak': 0, 'queue_capacity': 0, 'updates': 0}
    class Queue(asyncio.Queue):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            stats['queue_capacity']=self.maxsize
        def put_nowait(self,item):
            super().put_nowait(item)
            stats['queue_peak']=max(stats['queue_peak'],self.qsize())
    class Job:
        status='running'
        def __init__(self):self.callbacks=set()
        def subscribe(self,cb):self.callbacks.add(cb)
        def unsubscribe(self,cb):self.callbacks.discard(cb)
        def to_status_dict(self):return {'job_id':'slow','status':self.status}
    job=Job()
    jobs_api.asyncio=SimpleNamespace(Queue=Queue,get_running_loop=asyncio.get_running_loop,
        wait_for=asyncio.wait_for,QueueEmpty=asyncio.QueueEmpty,QueueFull=asyncio.QueueFull)
    jobs_api.get_job_repository=lambda:SimpleNamespace(get_job=lambda job_id,owner_id=None:job)
    app=FastAPI();app.include_router(jobs_api.router,prefix='/api/v1')
    @app.get('/probe')
    def probe():return {**stats,'subscribers':len(job.callbacks)}
    @app.post('/produce')
    def produce():
        def work():
            for i in range(10000):
                payload={'percent':i%100,'message':'x'*8192}
                for cb in tuple(job.callbacks):cb(payload)
                stats['updates']+=1
                time.sleep(.0003)
        threading.Thread(target=work,daemon=True).start()
        return {'started':True}
    uvicorn.run(app,host='127.0.0.1',port=8768,log_level='error')


if __name__=='__main__':
    process=multiprocessing.Process(target=serve);process.start()
    try:
        with httpx.Client(base_url='http://127.0.0.1:8768',trust_env=False,timeout=10) as client:
            for _ in range(100):
                try:
                    if client.get('/probe').status_code==200:break
                except httpx.ConnectError:pass
                time.sleep(.05)
            with client.stream('GET','/api/v1/jobs/slow/events') as response:
                iterator=response.iter_bytes(chunk_size=1)
                next(iterator)
                client.post('/produce')
                time.sleep(5)
                during=client.get('/probe').json()
            for _ in range(100):
                after=client.get('/probe').json()
                if after['subscribers']==0:break
                time.sleep(.05)
            assert during['queue_peak']<=32 and during['queue_capacity']==32,during
            assert during['queue_peak']==32,during
            assert after['subscribers']==0,after
            result={'duration_seconds':5,'updates_requested':10000,'message_bytes':8192,'during':during,'after_disconnect':after,'scope':'synthetic progress over real HTTP; no multi-day or cross-platform claim'}
            print(json.dumps(result,indent=2))
    finally:
        process.terminate();process.join(5)
