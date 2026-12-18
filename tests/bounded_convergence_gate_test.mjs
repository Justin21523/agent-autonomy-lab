import fs from 'node:fs'; import path from 'node:path'; import {execSync} from 'node:child_process';
process.env.BC_LOG = process.argv[2]+'/bc.jsonl'; process.env.BC_MAX_TURNS='8';
const mod = await import('/home/justin/.pi/agent/extensions/bounded-convergence.ts');
const H={}; const pi={on:(n,f)=>{H[n]=f}};
mod.default(pi);
const repo=process.argv[2]+'/repo'; fs.rmSync(repo,{recursive:true,force:true}); fs.mkdirSync(repo,{recursive:true});
execSync('git init -q && git config user.email a@b && git config user.name x',{cwd:repo});
fs.writeFileSync(repo+'/big.py','x=1\n'.repeat(300)); fs.writeFileSync(repo+'/small.py','x=1\n'); execSync('git add -A && git commit -qm b',{cwd:repo});
const ctx={cwd:repo,sessionManager:{getSessionId:()=>'t'}};
let n=0; const res=[];
const ok=(name,cond)=>{res.push((cond?'PASS':'FAIL')+' '+name); };
await H.session_start({},ctx);
await H.turn_start({},ctx);
let r=await H.tool_call({toolName:'write',toolCallId:'1',input:{path:'big.py',content:'y'}},ctx); ok('G1 big existing write blocked',r?.block===true);
r=await H.tool_call({toolName:'write',toolCallId:'2',input:{path:'small.py',content:'y'}},ctx); ok('G1 small existing write allowed',!r);
r=await H.tool_call({toolName:'write',toolCallId:'3',input:{path:'new.py',content:'y\n'.repeat(400)}},ctx); ok('G1 new big file allowed',!r);
// G2 fail x3 same diff
const run=async(id,exit)=>{const rr=await H.tool_call({toolName:'bash',toolCallId:id,input:{command:'python3 -m pytest -q'}},ctx); if(rr?.block) return rr;
  await H.tool_result({toolName:'bash',toolCallId:id,isError:exit!==0,structuredContent:{exit_code:exit},content:[{type:'text',text:'out'}],input:{}},ctx); return rr;};
await H.turn_start({},ctx); await run('a',1); 
await H.turn_start({},ctx); await run('b',1);
let p=[]; // phase after 2 fails on same diff
await H.turn_start({},ctx); const hdr={headers:{}}; H.before_provider_headers(hdr); ok('debug_l2 after 2 same-diff fails: '+hdr.headers['X-Agent-Phase'],hdr.headers['X-Agent-Phase']==='debug_l2');
const pl=H.before_provider_request({payload:{messages:[],tools:[{}],chat_template_kwargs:{}}}); ok('l2 payload xhigh/8192',pl.reasoning_effort==='xhigh'&&pl.thinking_budget_tokens===8192);
await run('c',1); ok('HANDOFF.md after 3rd fail',fs.existsSync(repo+'/HANDOFF.md'));
await H.turn_start({},ctx); r=await H.tool_call({toolName:'read',toolCallId:'d',input:{}},ctx); ok('latched after handoff, terminate',r?.block&&r?.terminate);
// new session: pass then rerun blocked
fs.rmSync(repo+'/HANDOFF.md'); await H.session_start({},ctx); execSync('git checkout -q . && git clean -fdq',{cwd:repo});
await H.turn_start({},ctx); await run('e',0);
await H.turn_start({},ctx); r=await run('f',0); ok('rerun after pass blocked',r?.block===true);
await H.turn_start({},ctx); const h2={headers:{}}; H.before_provider_headers(h2); ok('closing after pass',h2.headers['X-Agent-Phase']==='closing');
const pl2=H.before_provider_request({payload:{messages:[],tools:[{}]}}); ok('closing => thinking off',pl2.chat_template_kwargs.enable_thinking===false&&pl2.reasoning_effort==='none'&&pl2.thinking_budget_tokens===undefined);
fs.appendFileSync(repo+'/small.py','z=2\n'); r=await run('g',0); ok('changed diff -> test allowed',!r);
// pycache noise must not change hash
fs.mkdirSync(repo+'/__pycache__',{recursive:true}); fs.writeFileSync(repo+'/__pycache__/a.pyc','x'); r=await run('h',0); ok('pycache noise ignored (rerun blocked)',r?.block===true);
// M18-W1-02b (a): `| tail` swallows failure; exit_code 0 but ModuleNotFoundError text => failure, must NOT block next unittest
await H.session_start({},ctx); execSync('git checkout -q . && git clean -fdq',{cwd:repo});
const runCmd=async(id,cmd,exit,text)=>{const rr=await H.tool_call({toolName:'bash',toolCallId:id,input:{command:cmd}},ctx); if(rr?.block) return rr;
  await H.tool_result({toolName:'bash',toolCallId:id,isError:false,structuredContent:{exit_code:exit},content:[{type:'text',text}],input:{}},ctx); return rr;};
await H.turn_start({},ctx); r=await runCmd('p1','python3 -m unittest discover -s tests | tail -20',0,'ModuleNotFoundError: No module named foo\nRan 0 tests'); ok('(a) piped fake-pass first run allowed',!r);
await H.turn_start({},ctx); r=await runCmd('p2','python3 -m unittest discover -s tests | tail -20',0,'ModuleNotFoundError: No module named foo'); ok('(a) rerun after fake-pass NOT blocked',!r);
// (b) real pass, then git bookkeeping with test word in commit message must not be blocked
await H.session_start({},ctx); execSync('git checkout -q . && git clean -fdq',{cwd:repo});
await H.turn_start({},ctx); r=await runCmd('q1','python3 -m unittest discover -s tests',0,'Ran 3 tests\n\nOK'); ok('(b) real pass allowed',!r);
await H.turn_start({},ctx); r=await H.tool_call({toolName:'bash',toolCallId:'q2',input:{command:'git add -A && git commit -m "add unittest"'}},ctx); ok('(b) git add && commit "unittest" NOT blocked',!r);
await H.turn_start({},ctx); r=await H.tool_call({toolName:'bash',toolCallId:'q3',input:{command:'git add -A && python3 -m unittest discover -s tests'}},ctx); ok('(b) real test rerun after pass still blocked',r?.block===true);
// MAX_TURNS=8
await H.session_start({},ctx); for(let i=0;i<8;i++) await H.turn_start({},ctx);
r=await H.tool_call({toolName:'bash',toolCallId:'z',input:{command:'ls'}},ctx); ok('MAX_TURNS blocks + terminate',r?.block&&r?.terminate);
console.log(res.join('\n'));
