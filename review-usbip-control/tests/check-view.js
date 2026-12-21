'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const code = fs.readFileSync('htdocs/luci-static/resources/view/usbip-control.js','utf8');
const calls=[];
const result={ok:true,guarded:true,owned:true,listener:true,service_running:true,shared:'',ports:'',devices:[{id:'1-2',label:'Fixture device',eligible:true}]};
const E=(tag,attrs,children=[])=>{
    const n={tag,attrs,children,value:'',textContent:'',
        rows: children, disabled:!!attrs.disabled,
        appendChild(x){this.children.push(x);return x;},
        deleteRow(){this.children.pop();}
    };
    return n;
};
const ui={createHandlerFn(_,cb){return cb;},addNotification(){}};
const view={extend(x){return x;}};
const rpc={declare({method}){return (...args)=>{calls.push([method,args]);return Promise.resolve(result);};}};
const walk=(root,test)=>typeof root==='object' && root!==null &&
    (test(root)?root:root.children?.map(n=>walk(n,test)).find(Boolean));
const run=async()=>{
    const build=write=>new Function('E','L','_','rpc','ui','view',code)(
        E,{hasViewPermission:()=>write},x=>x,rpc,ui,view);
    const denied=build(false);
    const deniedTree=denied.render(await denied.load());
    assert.equal(walk(deniedTree,n=>n.tag==='button'&&n.children[0]==='共享此设备（30分钟）').disabled,true);
    assert.equal(walk(deniedTree,n=>n.tag==='button'&&n.children[0]==='Refresh status').disabled,false);
    assert.equal(walk(deniedTree,n=>n.tag==='button'&&n.children[0]==='关闭整个服务').disabled,true);
    assert(calls.every(x=>x[0]==='status'));
    const allowed=build(true);
    const tree=allowed.render(await allowed.load());
    const share=walk(tree,n=>n.tag==='button'&&n.children[0]==='共享此设备（30分钟）');
    assert.equal(share.disabled,false);
    walk(tree,n=>n.tag==='input'&&n.attrs.placeholder==='10.10.10.1/24').value=' 10.10.10.1/24 ';
    await share.attrs.click();
    assert.deepEqual(calls.find(x=>x[0]==='share'),['share',['1-2','10.10.10.1/24','br-lan','direct','','','single']]);
    const locked=allowed.render({...result,guarded:false});
    assert.equal(walk(locked,n=>n.tag==='button'&&n.children[0]==='共享此设备（30分钟）').disabled,true);
    console.log('PASS: LuCI component wiring, read-only mode and disabled safety state (DOM fixture)');
};
run().catch(err=>{console.error(err);process.exitCode=1;});
