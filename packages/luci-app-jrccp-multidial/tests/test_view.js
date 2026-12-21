'use strict';
const fs = require('fs'), assert = require('assert'), vm = require('vm'), path = require('path');
const src = fs.readFileSync(path.join(__dirname,'../htdocs/luci-static/resources/view/jrccp-multidial/index.js'),'utf8');
const calls = [], notices = [];
function E(tag, attrs, children) {
    if (Array.isArray(attrs) || typeof attrs === 'string') { children=attrs;attrs={}; }
    attrs=attrs || {};
    const el={tag,attrs,children: Array.isArray(children) ? children : [children],disabled: false};
    if (tag==='select') el.value=(el.children.find(c=>c && c.attrs && c.attrs.selected) || el.children[0]).attrs.value;
    return el;
}
let allow=true;
const context={ E, _:s=>s, window:{confirm:()=>allow, setTimeout:()=>{}, location:{reload:()=>{}}},
    rpc:{declare:spec=>(...args)=>{
        calls.push([spec.object,spec.method,args]);
        return Promise.resolve(spec.method==='status'?{candidates:[{name:'wan',device:'eth0',up:true}],sessions:[]}:{ok:true,changed:true});
    }},
    ui:{addNotification:(_,msg,kind)=>notices.push([msg,kind])}, view:{extend:x=>x}
};
const v=vm.runInNewContext('(function(){'+src+'})()',context);
function all(root,tag){
    if (!root || typeof root!=='object') return [];
    return (root.tag===tag?[root]:[]).concat((root.children||[]).flatMap(c=>all(c,tag)));
}
(async()=>{
    const data=await v.load();const dom=v.render(data);
    const [wan,count]=all(dom,'select');
    const [apply,off]=all(dom,'button');
    assert.strictEqual(count.value,'1');
    assert.strictEqual(wan.value,'');
    count.value='3';
    await apply.attrs.click();
    assert.strictEqual(calls.length,1); // missing selected WAN is rejected in the frontend
    wan.value='wan';allow=false;await apply.attrs.click();assert.strictEqual(calls.length,1);
    allow=true;await apply.attrs.click();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[1])),['jrccp.multidial','apply',['wan',3]]);
    await off.attrs.click();
    assert.deepStrictEqual(JSON.parse(JSON.stringify(calls[2])),['jrccp.multidial','apply',['',1]]);
    assert(notices.length>=3);
    console.log('PASS LuCI view load, disabled default, invalid source, confirmation, 3-session RPC, disable RPC');
})().catch(e=>{console.error(e);process.exit(1)});
