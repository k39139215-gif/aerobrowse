import json, os, socket, subprocess, sys, time
from pathlib import Path
import psutil
root=Path(sys.argv[1]); out=Path(sys.argv[2]); out.mkdir(exist_ok=False)
with socket.socket() as sock:
 sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
start=time.monotonic(); rows=[]
with (out/'stdout.txt').open('wb') as stdout, (out/'stderr.txt').open('wb') as stderr:
 proc=subprocess.Popen(['node',str(root/'node_modules/next/dist/bin/next'),'start',str(root/'nextjs'),'-p',str(port),'-H','127.0.0.1'],stdout=stdout,stderr=stderr,env={**os.environ,'NEXT_TELEMETRY_DISABLED':'1'})
 try:
  ready=False
  for n in range(300):
   with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1',port))==0: ready=True; break
   if proc.poll() is not None: break
   if n in (0,10,50,150,299):
    p=psutil.Process(proc.pid); rows.append({'at':time.monotonic()-start,'status':p.status(),'cpu':list(p.cpu_times()),'io':list(p.io_counters()),'children':[{'pid':c.pid,'cmd':c.cmdline()} for c in p.children(recursive=True)],'wait':Path(f'/proc/{p.pid}/wchan').read_text()})
   time.sleep(.1)
 finally:
  result={'elapsed':time.monotonic()-start,'ready':ready,'poll':proc.poll(),'samples':rows,'command':proc.args}
  proc.terminate()
  try: proc.wait(timeout=5)
  except subprocess.TimeoutExpired: proc.kill();proc.wait(timeout=5)
(out/'receipt.json').write_text(json.dumps(result,indent=2)); print(json.dumps(result),flush=True)
print('stdout', (out/'stdout.txt').read_text());print('stderr',(out/'stderr.txt').read_text())
