'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const calls=[];let shown=null;
class Node {
 constructor(tag,attrs,children){this.tag=tag;this.attrs=attrs||{};this.childNodes=children||[];this.value=this.attrs.value||'';this.disabled=!!this.attrs.disabled;this.textContent='';this.handlers={};}
 appendChild(n){this.childNodes.push(n);return n}
 deleteRow(i){this.childNodes.splice(i,1)}
 remove(i){this.childNodes.splice(i,1)}
 addEventListener(k,f){this.handlers[k]=f}
 get rows(){return this.childNodes.filter(x=>x instanceof Node&&x.tag==='tr')}
 get options(){return this.childNodes.filter(x=>x instanceof Node&&x.tag==='option')}
}
const E=(tag,a,c)=>new Node(tag,a,(c||[]).map(x=>typeof x==='string'?x:x));
const walk=(n,p)=>{if(n instanceof Node){if(p(n))return n;for(const c of n.childNodes){const r=walk(c,p);if(r)return r}}return null}
const label=n=>n.childNodes.filter(x=>typeof x==='string').join('');
const find=(n,t)=>walk(n,x=>x.tag==='button'&&label(x)===t)
let status={ok:true,owned:true,running:true,guarded:true,watched:true,listener:true,networks:[{name:'example',device:'br-test.20',addresses:['10.99.20.1/24']}],
 devices:[{id:'1-1',label:'printer1',shared:true,eligible:false,state:'authorized',scope:'A',clients:['10.99.20.2'],remaining:60},{id:'1-2',label:'printer2',shared:false,eligible:true,state:'ready'},{id:'1-3',label:'storage',shared:false,eligible:false,state:'storage_or_hub'}],ports:'Port 01: ...'};
const ctx={E,view:{extend:x=>x},rpc:{declare:({method,params})=>async(...args)=>{calls.push({method,args,params});return method==='status'?status:{ok:true,message:'OK'}}},
 ui:{createHandlerFn:(ctx,fn)=>fn,showModal:(t,n)=>{shown={t,n:E('root',{},n)}},hideModal:()=>{},addNotification:()=>{}},poll:{add:()=>{}},L:{hasViewPermission:()=>true},console};
const app=vm.runInNewContext('(function(){'+fs.readFileSync(process.argv[2],'utf8')+'})()',ctx);
const root=app.render(status);
const table=walk(root,n=>n.tag==='table');
assert.strictEqual(table.rows.length,4);
const [header,a,b,c]=table.rows;
assert(!find(a,'撤销该设备 / 断开客户端').disabled);
assert(!find(b,'设置该设备共享…').disabled,'second device incorrectly blocked by first');
assert(find(c,'设置该设备共享…').disabled,'storage accidentally eligible');
find(b,'设置该设备共享…').attrs.click();
assert(shown.t.includes('1-2'));
const modeLabel=walk(shown.n,x=>x.tag==='label'&&x.childNodes[0]?.childNodes?.[0]==='访问模式');
const gatewayLabel=walk(shown.n,x=>x.tag==='label'&&x.childNodes[0]?.childNodes?.[0]==='仅路由模式：可信下一跳');
assert.strictEqual(gatewayLabel.hidden,true);
modeLabel.childNodes[1].value='routed';modeLabel.childNodes[1].handlers.change();
assert.strictEqual(gatewayLabel.hidden,false);
modeLabel.childNodes[1].value='direct';modeLabel.childNodes[1].handlers.change();
assert.strictEqual(gatewayLabel.hidden,true);

const findInput=(n,text)=>{const l=walk(n,x=>x.tag==='label'&&x.childNodes[0]?.childNodes?.[0]===text);return l.childNodes[1];}
findInput(shown.n,'允许的客户端 IPv4 或 CIDR（逗号分隔）').value='10.99.20.3';
findInput(shown.n,'本设备授权时长（到期自动撤销）').value='60';
(async()=>{
 await find(shown.n,'确认授权该设备').attrs.click();
 let call=calls.find(x=>x.method==='share');
 assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['1-2','10.99.20.3/32','example','direct','','10.99.20.1','single','60',true]);
 find(table.rows[1],'撤销该设备 / 断开客户端').attrs.click();
 await find(shown.n,'确认执行').attrs.click();
 call=calls.find(x=>x.method==='release');assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['1-1']);
 // Probe must reference a single, already authorized device; backend is authoritative.
 find(table.rows[1],'连通性测试…').attrs.click();
 findInput(shown.n,'一个已授权在线终端的 IPv4 地址').value='10.99.20.0/24';
 await find(shown.n,'开始连通性测试').attrs.click();assert(!calls.find(x=>x.method==='probe'));
 findInput(shown.n,'一个已授权在线终端的 IPv4 地址').value='10.99.20.2';
 await find(shown.n,'开始连通性测试').attrs.click();
 call=calls.find(x=>x.method==='probe');assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['1-1','10.99.20.2']);
 // Manual client operations retain exact RPC parameters and explicit confirmations.
 findInput(root,'远程访问的直连可信接口').value='example';
 findInput(root,'可信远程主机地址（IPv4）').value='10.99.20.22';
 await find(root,'列出远程设备').attrs.click();
 call=calls.find(x=>x.method==='remote');assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['10.99.20.22','example']);
 findInput(root,'远程设备 ID（Bus ID）').value='1-8';
 find(root,'连接远程设备').attrs.click();await find(shown.n,'确认执行').attrs.click();
 call=calls.find(x=>x.method==='attach');assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['1-8','10.99.20.22','example',true]);
 findInput(root,'虚拟 USB 端口号').value='0';
 find(root,'断开指定虚拟端口').attrs.click();await find(shown.n,'确认执行').attrs.click();
 call=calls.find(x=>x.method==='detach');assert.deepStrictEqual(JSON.parse(JSON.stringify(call.args)),['0',true]);
 const before=calls.filter(x=>x.method!=='status').length;
 await find(root,'刷新设备和服务状态').attrs.click();
 assert.strictEqual(calls.filter(x=>x.method!=='status').length,before);
 const missing=app.render({...status,stat_ready:false,guarded:false,owned:false,running:false});
 assert(walk(missing,n=>n.textContent.includes('固件缺少兼容 stat')),'missing stat must show clear Chinese status');
 assert(find(walk(missing,n=>n.tag==='table').rows[2],'设置该设备共享…').disabled);
 ctx.L.hasViewPermission=()=>false;
 const ro=app.render(status);assert(find(ro,'关闭全部本地共享和服务').disabled);
 assert(find(walk(ro,n=>n.tag==='table').rows[2],'设置该设备共享…').disabled);
 assert(find(walk(ro,n=>n.tag==='table').rows[1],'连通性测试…').disabled);assert(find(ro,'列出远程设备').disabled);assert(find(ro,'连接远程设备').disabled);assert(find(ro,'断开指定虚拟端口').disabled);assert(!find(ro,'刷新设备和服务状态').disabled);
 console.log('PASS UI: independent per-device grant and exact release RPC id, read-only controls, blocked storage, exact probe/remote/attach/detach RPC, mode visibility and explicit client/iface/destination');
})().catch(e=>{console.error(e);process.exit(1)});
