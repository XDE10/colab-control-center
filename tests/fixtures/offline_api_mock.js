(() => {
const vars={'colab-control-auth':JSON.stringify({clientToken:'offline-client',csrf:'offline-csrf'})};
Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem(k){return vars[k]||null;},setItem(k,v){vars[k]=String(v)},removeItem(k){delete vars[k]}}});
window.fetch=async function(request) {
  const url=new URL(String(request),'http://demo.invalid');
  const p=url.pathname, q=url.searchParams;
  let data={};
  const now=Date.now()/1000;
  if(p==='/api/auth/session')data={ok:true};
  else if(p==='/api/bootstrap')data={demo:true,version:'0.4.8',font_installed:true,cli_available:true,wsl_project:'/home/demo/projects/my-ai-project'};
  else if(p==='/api/overview')data={sessions:[
      {name:'research-g4',endpoint:'demo-g4',hardware:'G4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true},
      {name:'data-t4',endpoint:'demo-t4',hardware:'T4',shape:'Standard',variant:'GPU',status:'IDLE',manageable:true}],
      usage:{balance:2490.99,rate_hourly:14.60,allocations:2},errors:{}};
  else if(p==='/api/metrics')data={source:'demo',endpoint:q.get('endpoint'),session:q.get('session'),sampled_at:now,
     metrics:{gpu_name:'NVIDIA RTX PRO 6000',gpu_percent:63,vram_used_mib:28364.8,vram_total_mib:98304,
         cpu_percent:31,ram_used_gib:21.2,ram_total_gib:83.5,disk_used_gib:18,disk_total_gib:112,
         drive_mounted:true,gpu_temp_c:63}};
  else if(p==='/api/monitor/health')data={ready:true,samples:2};
  else if(p==='/api/local/files'){
     const dir=q.get('path')||'/home/demo/projects';const atProject=dir.includes('my-ai-project');
     data={root:'/home/demo/projects',path:dir,files:atProject?
       [{name:'configs',is_dir:true},{name:'src',is_dir:true},{name:'train.py',is_dir:false},{name:'requirements.txt',is_dir:false},{name:'README.md',is_dir:false}]:
       [{name:'my-ai-project',is_dir:true},{name:'inference',is_dir:true},{name:'tests',is_dir:true}]};
  } else if(p==='/api/files')data={path:q.get('path')||'/content', endpoint:'demo-g4',files:
      [{name:'mydrive',is_dir:true},{name:'datasets',is_dir:true},{name:'checkpoints',is_dir:true},{name:'train.py',is_dir:false},{name:'output.log',is_dir:false},{name:'model.safetensors',is_dir:false}]};
  else if(p==='/api/log')data={text:'[2026-11-06 08:31:20] SESSION: research-g4 ready\n[2026-11-06 08:31:23] GPU: G4 allocated\n[2026-11-06 08:31:27] DRIVE: /content/mydrive mounted\n[2026-11-06 08:31:35] MONITOR: ready; 3s sample interval\n[2026-11-06 08:31:41] PYTHON: checkpoint saved'};
  else if(p==='/api/drive/watch')data={text:'running'};
  else if(p==='/api/drive')data={text:'mounted',mode:'custom',path:'/content/mydrive'};
  else if(p==='/api/model-cache/discover')data={mounted:true,models_exists:true};
  return new Response(JSON.stringify(data),{status:200,headers:{'Content-Type':'application/json'}});
};
})();
