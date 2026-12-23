'use strict';
'require view';
'require rpc';
'require ui';
'require poll';

const methods = {
	status: [], start: [],
	share: ['bus','peer','iface','mode','gateway','destination','selection','duration','confirm'],
	release: ['bus'], stop: [], remote: ['peer','iface'],
	attach: ['bus','peer','iface','confirm'], detach: ['port','confirm'], probe: ['bus','peer']
};
const api={};
for (const [method,params] of Object.entries(methods))
	api[method]=rpc.declare({object:'usbip-control',method,params});
const hints={
	ready:'可选授权；提交时再次检查本地占用',
	unsupported:'非标准打印/图像类或未知复合设备；不支持共享',
	storage_or_hub:'USB 存储或 Hub 禁止共享',
	network:'USB 网络/Wi-Fi 设备禁止共享',
	virtual_or_unknown:'虚拟导入或不可识别设备禁止再次导出',
	stat_missing:'旧固件缺少兼容 stat；请使用配套新版固件',
	externally_bound:'已由外部服务绑定，不会接管',
	p910nd:'p910nd 正在使用打印服务，请先自行停止',
	local_driver:'本地驱动占用或类型未知',
	local_in_use:'本地程序正在使用', unknown:'设备信息暂不可用',
	authorized:'授权中', closed:'访问已关闭，等待释放'
};
function elbutton(label,fn,disabled=false){
	return E('button',{type:'button','class':'btn cbi-button','click':ui.createHandlerFn(null,fn),disabled:disabled||null},[label]);
}
function field(title,placeholder=''){
	const input=E('input',{type:'text','class':'cbi-input-text',placeholder,autocomplete:'off'});
	return {input,node:E('label',{},[E('div',{},[title]),input])};
}
function select(title,opts){
	const input=E('select',{'class':'cbi-input-select'},opts.map(o=>E('option',{value:o.value},[o.label])));
	if(opts.length)input.value=opts[0].value;
	return {input,node:E('label',{},[E('div',{},[title]),input])};
}
function section(title,detail,body){
	return E('section',{'class':'cbi-section'},[E('h3',{},[title]),E('p',{'class':'cbi-section-descr'},[detail]),body]);
}
function layout(...nodes){
	return E('div',{style:'display:flex;flex-wrap:wrap;gap:.75rem;align-items:end;margin:.75rem 0'},nodes);
}
function toast(msg,bad=false){ui.addNotification(null,E('p',{},[msg]),bad?'danger':'info');}
function confirmation(title,description,fn){
	ui.showModal(title,[E('p',{},[description]),layout(elbutton('取消',()=>ui.hideModal()),elbutton('确认执行',()=>{ui.hideModal();return fn();}))]);
}
function normalizedInput(text){
	return text.split(',').map(v=>v.trim()).filter(Boolean).map(v=>v.includes('/')?v:v+'/32').join(',');
}
return view.extend({
	load(){return api.status().catch(()=>null);},
	render(initial){
		const writable=typeof L.hasViewPermission==='function'&&L.hasViewPermission();
		let state=initial,busy=false;
		const summary=E('p',{'aria-live':'polite'});
		const table=E('table',{'class':'table'},[
			E('tr',{'class':'tr table-titles'},['USB 标识 / 拓扑','设备','状态 / 客户端','本设备操作'].map(t=>E('th',{'class':'th'},[t])))
		]);
		const ports=E('pre',{style:'white-space:pre-wrap;overflow-wrap:anywhere'});
		const remoteOut=E('pre',{'aria-live':'polite',style:'white-space:pre-wrap;overflow-wrap:anywhere'});
		const probeOut=E('pre',{'aria-live':'polite',style:'white-space:pre-wrap;overflow-wrap:anywhere'},['尚未测试。']);
		const remote=field('可信远程主机地址（IPv4）','请输入明确的局域网地址');
		const remoteBus=field('远程设备 ID（Bus ID）','例如 1-2');
		const remotePort=field('虚拟 USB 端口号','例如 0');
		const remoteNet=select('远程访问的直连可信接口',[{value:'',label:'请选择'}]);
		const clearRemoteNetworks=()=>{
			const current=remoteNet.input.value;
			while(remoteNet.input.options.length>1)remoteNet.input.remove(1);
			for(const n of state?.networks||[])remoteNet.input.appendChild(E('option',{value:n.name},[n.name+' ('+n.device+')']));
			remoteNet.input.value=(state?.networks||[]).some(n=>n.name===current)?current:'';
		};
		const refresh=()=>api.status().then(draw).catch(()=>draw(null));
		const act=async(method,args,handler)=>{
			if(!writable||busy)return;
			busy=true;draw(state);
			try{
				const result=await api[method](...args);
				if(!result?.ok)throw new Error(result?.message||'操作未确认');
				if(handler)handler(result);else toast(result.message||'完成');
			}catch(e){if(method==='probe')probeOut.textContent='本次未确认：'+e.message;toast(e.message,true);}
			finally{busy=false;await refresh();}
		};
		const start=elbutton('启动服务（不开共享）',()=>act('start',[]));
		const stop=elbutton('关闭全部本地共享和服务',()=>confirmation('关闭 USB/IP 服务','将断开所有本地设备授权，远程导入的虚拟端口另行操作。',()=>act('stop',[])));
		const remoteList=elbutton('列出远程设备',()=>act('remote',[remote.input.value.trim(),remoteNet.input.value],r=>{remoteOut.textContent=r.output||'没有设备';}));
		const attach=elbutton('连接远程设备',()=>confirmation('导入可信远程 USB 设备','远程 USB 设备相当于插入本机；确认主机及设备可信。此操作不会自动授权本地共享。',()=>act('attach',[remoteBus.input.value.trim(),remote.input.value.trim(),remoteNet.input.value,true])));
		const detach=elbutton('断开指定虚拟端口',()=>confirmation('释放虚拟设备','只对你输入的虚拟 USB 端口执行释放，确认编号没有误选。',()=>act('detach',[remotePort.input.value.trim(),true])));
		function shareDialog(device){
			const nets=state?.networks||[];
			if(!nets.length){toast('没有已验证的可信接口，请检查网络及防火墙。',true);return;}
			const net=select('授权入口（实际逻辑接口）',nets.map(n=>({value:n.name,label:n.name+' / '+n.device})));
			const dest=select('本机客户端连接目标地址',[]);
			const mode=select('访问模式',[{value:'direct',label:'同一网段访问'},{value:'routed',label:'跨网段访问（经路由器）'}]);
			const selection=select('本设备授权范围',[{value:'single',label:'单个客户端/网段'},{value:'chosen',label:'明确选中的多个网段（最多8段）'}]);
			const duration=select('本设备授权时长（到期自动撤销）',[30,15,60,120].map(n=>({value:String(n),label:n+' 分钟'})));
			const cidrs=field('允许的客户端 IPv4 或 CIDR（逗号分隔）','明确填写，不会默认全网开放');
			const gateway=field('仅路由模式：可信下一跳','请输入明确的本机直连网关');
			const updateAddr=()=>{
				while(dest.input.options.length)dest.input.remove(0);
				const n=nets.find(x=>x.name===net.input.value);
				for(const a of n?.addresses||[])dest.input.appendChild(E('option',{value:a.split('/')[0]},[a]));
				if(dest.input.options.length)dest.input.value=dest.input.options[0].value;
			};
			net.input.addEventListener('change',updateAddr);updateAddr();
			const updateMode=()=>{gateway.node.hidden=mode.input.value!=='routed';gateway.input.disabled=gateway.node.hidden;};
			mode.input.addEventListener('change',updateMode);updateMode();
			const fill=elbutton('明确选择当前直连网段',()=>{
				if(mode.input.value!=='direct')return toast('路由模式请手动输入明确的源网段。',true);
				const n=nets.find(x=>x.name===net.input.value);
				const a=n?.addresses?.find(x=>x.split('/')[0]===dest.input.value);
				if(a)cidrs.input.value=a;
			});
			const apply=elbutton('确认授权该设备',()=>{
				const value=normalizedInput(cidrs.input.value);
				if(!value||!dest.input.value||!net.input.value){toast('必须明确选择入口、目标地址和授权范围。',true);return;}
				if(mode.input.value==='routed'&&!gateway.input.value.trim()){toast('路由模式需要明确的下一跳。',true);return;}
				if(selection.input.value==='single'&&value.includes(',')){toast('多网段请明确选择多网段模式。',true);return;}
				ui.hideModal();
				return act('share',[device.id,value,net.input.value,mode.input.value,mode.input.value==='routed'?gateway.input.value.trim():'',dest.input.value,selection.input.value,duration.input.value,true]);
			});
			ui.showModal('独立授权 USB 设备 '+device.id,[
				E('p',{},[device.label+' / '+(device.vidpid||'')]),
				E('p',{},['本操作共享整个所选 USB 设备，将解除该设备本地驱动占用。授权只对明确选择的客户端来源和目标有效，不会允许他们导入其他设备。到期、拔插、权限变化或守门失效自动撤销。']),
				layout(net.node,dest.node),layout(mode.node,selection.node),layout(cidrs.node,fill),layout(gateway.node,duration.node),
				E('p',{},['单 IP 自动按 /32；跨 VLAN 需明确可信入口、源 CIDR、目标地址和反向路由。0.0.0.0/0、公网或不明确的网段不允许。']),
				layout(elbutton('取消',()=>ui.hideModal()),apply)
			]);
		}
		function probeDialog(device){
			const target=field('一个已授权在线终端的 IPv4 地址','只输入一个明确的终端地址');
			const run=elbutton('开始连通性测试',()=>{
				const addr=target.input.value.trim();
				if(!/^\d{1,3}(?:\.\d{1,3}){3}$/.test(addr)){toast('只允许一个 IPv4 地址，不能输入网段、域名或多个目标。',true);return;}
				ui.hideModal();
				probeOut.textContent='正在测试 '+addr+' …';
				return act('probe',[device.id,addr],r=>{
					probeOut.textContent=['设备：'+device.id,'终端：'+r.target,'本机源地址：'+r.source,'出口接口：'+r.interface,'下一跳：'+r.gateway,'路由：'+r.route,'探测结果：'+r.message,r.limitation].join('\n');
				});
			});
			ui.showModal('连通性测试 · '+device.id,[E('p',{},['仅测试本设备当前已生效授权内的一台终端。只发一次 ICMP、最长3秒、间隔至少5秒，不改变路由或共享状态；反向 TCP 3240 仍须客户端验收。']),target.node,layout(elbutton('取消',()=>ui.hideModal()),run)]);
		}
		function draw(next){
			state=next;
			const n=(next?.devices||[]).filter(d=>d.shared).length;
			summary.textContent=!next?.ok?'后端未连接':[
				'总服务：'+(next.running?'已准备':'关闭'),
				'防火墙：'+(next.stat_ready===false?'锁定（固件缺少兼容 stat）':next.guarded?'已确认':next.legacy_guard?'锁定（旧版防火墙文件仍保留，待审核迁移）':'锁定（旧规则或前置条件缺失）'),
				'网络监听：'+(next.listener?'已按授权开启':'未开放'),
				'已授权设备：'+n,
				'守护：'+(next.watched?'运行':'未运行')
			].join('  ·  ');
			start.disabled=!writable||busy||!next?.ok||!next.guarded||next.owned;
			stop.disabled=!writable||busy||!next?.owned;
			while(table.rows.length>1)table.deleteRow(-1);
			for(const d of next?.devices||[]){
				const details=[];
				details.push(hints[d.state]||d.state||'未知');
				if(d.shared){
					details.push('剩余 '+(d.remaining||0)+' 秒');
					if(d.scope)details.push(d.scope);
					if(d.clients?.length)details.push('实际连接：'+d.clients.join(', '));
					else details.push('等待客户端');
				}
				const btn=d.shared
					?elbutton('撤销该设备 / 断开客户端',()=>confirmation('释放 '+d.id,'关闭此设备的连接和授权；其它设备的有效授权不变。',()=>act('release',[d.id])),!writable||busy||!next?.owned)
					:elbutton('设置该设备共享…',()=>shareDialog(d),!writable||busy||!next?.guarded||!next.running||!next.owned||!d.eligible||n>=8);
				table.appendChild(E('tr',{'class':'tr'},[
					E('td',{'class':'td'},[E('strong',{},[d.id]),E('div',{style:'overflow-wrap:anywhere;font-size:.85em'},[d.topology||'']),E('div',{},[d.speed?'速度 '+d.speed+' Mb/s':''])]),
					E('td',{'class':'td'},[d.label,E('div',{},[d.vidpid||''])]),
					E('td',{'class':'td'},details.map(t=>E('div',{},[t]))),
					E('td',{'class':'td'},[btn,d.shared?elbutton('连通性测试…',()=>probeDialog(d),!writable||busy||d.state!=='authorized'||!next?.guarded):null].filter(Boolean))
				]));
			}
			ports.textContent=next?.ports||'未报告虚拟设备';
			clearRemoteNetworks();
			remoteList.disabled=attach.disabled=detach.disabled=!writable||busy;
		}
		draw(initial);
		poll.add(refresh,6);
		return E('div',{},[
			E('h2',{},['USB/IP 多设备控制中心']),
			E('p',{},['USB/IP 协议本身不提供加密和客户端身份认证。仅限明确可信的局域网或经上游防火墙授权的私有路由内网，严禁开放互联网。']),
			section('服务总开关','开启服务不会自动共享任何 USB 设备。每个设备的授权独立，可以同时授权最多 8 台符合安全条件的外围设备。',E('div',{},[summary,layout(start,stop)])),
			section('本地 USB 设备与物理拓扑','Bus ID 是内核当前拓扑路径而非外壳印刷接口编号；拔插后须重新确认设备。仅标准打印机/图像类允许导出；存储、网络、WiFi、Hub、未知复合及本地在用设备禁止。',table),
			section('访问权限 · 连通性测试','请在上方已授权设备行点击连通性测试。路由器到终端的探测仅说明单方向 ICMP，不能证明客户端反向 TCP 或 USB/IP 协议通过。',probeOut),
			section('连接远程 USB 设备（客户端）','仅手动指定直连可信私有主机和接口。不自动扫描、不自动连接，虚拟 USB 不会再次共享。',E('div',{},[layout(remoteNet.node,remote.node,remoteList),remoteOut,layout(remoteBus.node,attach)])),
			section('已导入的 USB 设备','虚拟 USB 端口及设备信息来自实际 usbip port，设备标签和原始协议输出保留，按明确端口号断开。',E('div',{},[ports,layout(remotePort.node,detach)])),
			section('网络诊断','每 6 秒自动刷新服务、授权、设备、监听和虚拟端口；刷新不会修改设置。',elbutton('刷新设备和服务状态',refresh,false))
		]);
	},
	handleSaveApply:null,handleSave:null,handleReset:null
});
