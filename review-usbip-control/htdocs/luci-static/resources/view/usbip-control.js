'use strict';
'require view';
'require rpc';
'require ui';

const methods = {
	status: [], start: [], release: [], share: ['bus', 'peer', 'iface', 'mode', 'gateway', 'destination','selection'], stop: [], remote: ['peer'],
	attach: ['bus', 'peer'], detach: ['port']
};
const api = {};
for (const [method, params] of Object.entries(methods))
	api[method] = rpc.declare({ object: 'usbip-control', method, params });

function section(title, detail, content) {
	return E('section', { 'class': 'cbi-section' }, [
		E('h3', {}, [title]), E('p', { 'class': 'cbi-section-descr' }, [detail]), content
	]);
}
function textField(title, placeholder, type) {
	const field = E('input', { 'class': 'cbi-input-text', 'type': 'text',
		'inputmode': type || 'text', 'placeholder': placeholder, 'autocomplete': 'off' });
	return { field, label: E('label', {}, [E('div', {}, [title]), field]) };
}
function button(text, callback, disabled) {
	return E('button', { 'type': 'button', 'class': 'btn cbi-button',
		'click': ui.createHandlerFn(null, callback), 'disabled': disabled || null }, [text]);
}
function reply(method, args) {
	return api[method](...args).then(result => {
		if (!result || !result.ok) throw new Error(result?.message || _('Request denied or unavailable.'));
		return result;
	});
}
function notice(result, error) {
	ui.addNotification(null, E('p', {}, [error || result?.message || _('Done.')]), error ? 'danger' : 'info');
}

return view.extend({
	load() {
		return api.status().catch(() => null);
	},
	render(state) {
		const write = typeof L.hasViewPermission === 'function' && L.hasViewPermission();
		const peer = textField('允许访问的私有 IPv4 网段（CIDR）', '10.10.10.1/24');
        const iface = E('select', {'class':'cbi-input-select'}, [
            E('option', {value:'br-lan'}, ['管理 LAN（br-lan）']),
            E('option', {value:'br18'}, ['VLAN18（br18 / 10.10.18.0/24）'])
        ]);
        iface.value='br-lan';
        const mode = E('select', {'class':'cbi-input-select'}, [
          E('option',{value:'direct'},['直连内网']),
          E('option',{value:'routed'},['经 OPNsense 路由（实验）'])
        ]);
        mode.value='direct';
        const selection = E('select', {'class':'cbi-input-select'}, [
          E('option',{value:'single'},['指定网段']),
          E('option',{value:'chosen'},['全部已选内网（最多 8 段）'])
        ]);
        selection.value='single';
        const gateway = textField('OPNsense 下一跳（仅路由模式）','例如 10.10.10.1');
        const destination = textField('231 本机 USB/IP 目标地址（仅路由模式）','例如 10.10.10.231');

		const remote = textField(_('Trusted remote LAN host'), '192.168.1.30', 'decimal');
		const remoteId = textField(_('Remote device ID'), '1-2');
		const port = textField(_('Virtual USB port'), '0', 'numeric');
		const output = E('pre', { 'aria-live': 'polite', 'style': 'white-space:pre-wrap;overflow-wrap:anywhere' });
		const table = E('table', { 'class': 'table' }, [
			E('tr', { 'class': 'tr table-titles' }, [
				E('th', { 'class': 'th' }, [_('ID')]),
				E('th', { 'class': 'th' }, [_('Device')]),
				E('th', { 'class': 'th' }, [_('Action')])
			])
		]);
		const status = E('p', { 'aria-live': 'polite' });
		const refresh = () => api.status().then(draw).catch(() => draw(null));
		const action = (name, args, handler) => reply(name, args)
			.then(result => { if (handler) handler(result); else notice(result); return refresh(); })
			.catch(error => notice(null, error.message));
		const layout = (...items) => E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:.75rem;align-items:end;margin:.75rem 0' }, items);
		const start = button('启动 USB/IP 服务', () => action('start', []), !write);
        const stop = button('关闭整个服务', () => action('stop', []), !write);
        const release = button('释放共享设备', () => action('release', []), !write);
        const backend = E('p', {'aria-live':'polite'});
		const ports = E('pre', { 'style': 'white-space:pre-wrap;overflow-wrap:anywhere' });
		function draw(data) {
			status.textContent = !data?.ok ? _('USB/IP backend unavailable.')
				: data.shared ? (data.access ? _('Access granted for device %s.').format(data.shared)
					: _('Device %s is still bound; network access is closed. Stop sharing to release it.').format(data.shared))
				: data.guarded ? _('Ready. Nothing is shared.') : _('Sharing locked: LAN firewall or native service prerequisites are missing.');
			backend.textContent = !data?.ok ? '后端未连接' : '服务：'+(data.service_running?'运行中':'未运行')+'；TCP 3240：'+(data.listener?'监听中':'未监听')+'；管理状态：'+(data.owned?'本页面控制':'未接管')+'；授权：'+(data.scope||'关闭');
            start.disabled=!write || !data?.guarded || !!data?.service_running || !!data?.owned || !!data?.listener;
            release.disabled=!write || !data?.owned || !data?.shared;
            while (table.rows.length > 1) table.deleteRow(-1);
			for (const device of data?.devices || []) {
				const disabled = !write || !data.guarded || !data.owned || !data.listener || !!data.shared || !device.eligible;
				table.appendChild(E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td' }, [device.id]),
					E('td', { 'class': 'td' }, [device.label]),
					E('td', { 'class': 'td' }, [device.eligible
						? button('共享此设备（30分钟）', () => action('share', [device.id, peer.field.value.trim(), iface.value, mode.value, gateway.field.value.trim(), destination.field.value.trim(), selection.value]), disabled)
						: '不可共享：存储、Hub、已绑定或不符合设备条件'])
				]));
			}
			ports.textContent = data?.ports || _('No virtual ports reported.');
			stop.disabled = !write || !data?.owned;
		}
		draw(state);
		return E('div', {}, [
			E('h2', {}, [_('USB/IP Control Center')]),
			E('p', {}, [_('USB/IP has no built-in encryption or client authentication. Use only on a trusted LAN.')]),
			section(_('Share a local USB device'),
				'服务默认关闭；启动后访问仍关闭。每次仅共享一个设备和一个网段，授权最长30分钟。',
				E('div', {}, [backend, status, layout(start, stop, release), E('p',{},['10.10.10.1/24 会归一为 10.10.10.0/24；0.0.0.0/24、公网和 /0 不允许。启用服务不等于共享。']),layout(mode,iface,selection,peer.label),layout(gateway.label,destination.label),E('p',{},['路由模式仅匹配保留原始地址、明确反向路由及指定目标地址的连接。不更改 OPNsense 授权或 NAT。全部已选：用英文逗号分隔同一接口、同一模式下已明确批准的多个 CIDR；没有整网通配。']),table])),
			section(_('Connect to a remote USB device'),
				_('List a trusted LAN host, then enter a device ID and attach it. No network discovery or automatic attachment.'),
				E('div', {}, [layout(remote.label, button(_('List remote devices'), () => action('remote', [remote.field.value.trim()], result => {
					output.textContent = result.output || _('No devices reported.');
				}), !write)), output, layout(remoteId.label, button(_('Attach'), () => action('attach', [remoteId.field.value.trim(), remote.field.value.trim()]), !write)),
				ports, layout(port.label, button(_('Detach'), () => action('detach', [port.field.value.trim()]), !write))])),
			section(_('Diagnostics'), _('Refresh device and service status without changing settings.'),
				button(_('Refresh status'), refresh, false))
		]);
	},
	handleSaveApply: null, handleSave: null, handleReset: null
});
