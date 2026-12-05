import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const temp=mkdtempSync(join(tmpdir(),'voiceguard-launcher-'));
const started=Date.now();
const processHandle=spawn(join(root,'.venv','Scripts','python.exe'),['-u','-m','examples.dashboard_start'],{
  cwd:root,env:{...process.env,VOICEGUARD_DB_PATH:join(temp,'launcher.sqlite3')},windowsHide:true,stdio:['pipe','pipe','pipe'],
});
let output='', error='';
try {
  const token=await new Promise((resolveToken,reject)=>{
    const timer=setTimeout(()=>reject(Error('Launcher startup timed out')),30000);
    processHandle.stderr.on('data',chunk=>{error+=chunk;});
    processHandle.stdout.on('data',chunk=>{
      output+=chunk; const match=output.match(/Local session credential:\s*(\S+)/);
      if(match){clearTimeout(timer);resolveToken(match[1]);}
    });
    processHandle.on('exit',code=>{clearTimeout(timer);reject(Error(`Launcher exited during startup (${code}): ${error}`));});
  });
  assert.equal((await fetch('http://127.0.0.1:5173/')).status,200);
  const session=await fetch('http://127.0.0.1:8000/v1/session',{headers:{Authorization:`Bearer ${token}`}});
  assert.equal(session.status,200); assert.equal((await session.json()).role,'admin');
  console.log(`Launcher smoke: frontend HTTP 200, authenticated admin session HTTP 200, ready in ${((Date.now()-started)/1000).toFixed(2)} s.`);
} finally {
  processHandle.stdin.write('\n');
  await new Promise(resolveExit=>{if(processHandle.exitCode!==null)return resolveExit();processHandle.once('exit',resolveExit);setTimeout(()=>{processHandle.kill();resolveExit();},15000).unref();});
  if(resolve(temp).startsWith(resolve(tmpdir())+sep)&&temp.split(sep).at(-1).startsWith('voiceguard-launcher-'))rmSync(temp,{recursive:true,force:true});
}
