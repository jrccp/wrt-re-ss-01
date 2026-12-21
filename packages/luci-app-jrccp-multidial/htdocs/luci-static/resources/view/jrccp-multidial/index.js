'use strict';
'require view';
'require rpc';
'require ui';

var statusCall = rpc.declare({
    object: 'jrccp.multidial', method: 'status'
});
var applyCall = rpc.declare({
    object: 'jrccp.multidial', method: 'apply', params: [ 'wan', 'count' ]
});
var errors = {
    INVALID_COUNT: _('拨号总路数必须在 1–8 之间。'),
    BUSY: _('已有操作正在执行，请稍后刷新。'),
    PENDING_UCI: _('存在待保存的网络或防火墙更改，请先处理。'),
    INVALID_WAN: _('所选接口不是可验证的独立 PPPoE WAN。'),
    WAN_NOT_UP: _('原 PPPoE WAN 尚未在线，请先让原线路正常拨通。'),
    NAME_CONFLICT: _('存在同名但不属于本插件的接口，已拒绝修改。'),
    CONFIG_CHANGED: _('应用期间其他地方变更了配置，请刷新重试。'),
    RELOAD_FAILED: _('配置已保存，但网络或防火墙重新加载失败，请检查系统日志。')
};
return view.extend({
    load: function() { return statusCall(); },
    render: function(data) {
        var candidates = Array.isArray(data.candidates) ? data.candidates : [];
        var sessions = Array.isArray(data.sessions) ? data.sessions : [];
        var active = sessions.length > 0;
        var selected = active ? sessions[0].source : '';
        var wan = E('select', { 'class': 'cbi-input-select', 'aria-label': _('主 PPPoE WAN') },
            [ E('option', { 'value': '' }, _('请选择已在线的独立 PPPoE WAN')) ].concat(
                candidates.map(function(c) {
                    var attr = { 'value': c.name };
                    if (!c.up) attr.disabled = true;
                    if (c.name === selected) attr.selected = true;
                    return E('option', attr, c.name + ' (' + c.device + ') — ' + (c.up ? _('已在线') : _('未在线')));
                })));
        var count = E('select', { 'class': 'cbi-input-select', 'aria-label': _('总拨号路数') },
            Array.from({length: 8}, function(_, i) {
                var attrs = { 'value': String(i + 1) };
                if (i + 1 === (active ? sessions.length + 1 : 1)) attrs.selected = true;
                return E('option', attrs, String(i + 1));
            }));
        var notify = function(message, kind) { ui.addNotification(null, E('p', {}, message), kind); };
        var busy = false;
        var applyBtn, offBtn;
        function change(target) {
            if (busy) return Promise.resolve();
            if (target > 1 && !candidates.some(function(c) { return c.name === wan.value && c.up; })) {
                notify(errors.INVALID_WAN, 'warning');
                return Promise.resolve();
            }
            var prompt = target > 1
                ? _('确认创建额外 PPPoE 会话？请确保运营商允许多拨。应用可能使网络暂时断开。')
                : _('确认删除本插件创建的附加 PPPoE 会话？原 WAN 将保留。');
            if (!window.confirm(prompt)) return Promise.resolve();
            busy = true;
            applyBtn.disabled = offBtn.disabled = true;
            return applyCall(target > 1 ? wan.value : '', target).then(function(result) {
                if (!result || result.ok !== true) {
                    notify(errors[result && result.error] || _('应用失败，未能确认配置已保存。'), 'error');
                    return;
                }
                if (result.warning) notify(errors[result.warning] || _('配置保存成功，但重新加载状态未知。'), 'warning');
                else notify(_('配置已保存。额外会话的在线状态仍需实际验证。'), 'info');
                window.setTimeout(function() { window.location.reload(); }, 1200);
            }).catch(function() {
                notify(_('调用失败，无法确认结果；请刷新状态，不要盲目重试。'), 'error');
            }).finally(function() { busy = false; applyBtn.disabled = offBtn.disabled = false; });
        }
        applyBtn = E('button', { 'class': 'cbi-button cbi-button-apply', 'type': 'button',
            'click': function() { return change(Number(count.value)); } }, _('应用所选路数'));
        offBtn = E('button', { 'class': 'cbi-button cbi-button-reset', 'type': 'button',
            'click': function() { return change(1); } }, _('关闭多拨（保留原 WAN）'));
        return E('div', { 'class': 'cbi-map' }, [
            E('h2', {}, _('JRCCP PPPoE 多线多拨')),
            E('div', { 'class': 'cbi-map-descr' }, _('总路数包含原 WAN。本插件只创建附加 IPv4 PPPoE 会话，不启用负载均衡、IPv6-PD 或单连接带宽叠加。运营商必须允许多会话。AP 模式无独立 PPPoE WAN 时不可开启。')),
            E('div', { 'class': 'alert-message warning' }, _('当前状态：') + (active ? _('已配置附加会话') : _('默认关闭 / 无附加会话')) +
                ' • ' + _('负载均衡：未实现')),
            E('div', { 'class': 'cbi-section' }, [
                E('h3', {}, _('拨号设置')),
                E('div', { 'class': 'cbi-value' }, [ E('label', { 'class': 'cbi-value-title' }, _('主 WAN')), E('div', { 'class': 'cbi-value-field' }, wan) ]),
                E('div', { 'class': 'cbi-value' }, [ E('label', { 'class': 'cbi-value-title' }, _('总路数（1–8）')), E('div', { 'class': 'cbi-value-field' }, count) ]),
                E('p', {}, [ applyBtn, ' ', offBtn ])
            ]),
            E('h3', {}, _('附加会话状态')),
            E('table', { 'class': 'table' }, [
                E('tr', { 'class': 'tr table-titles' }, [
                    E('th', { 'class': 'th' }, _('接口')),
                    E('th', { 'class': 'th' }, _('从属 WAN')),
                    E('th', { 'class': 'th' }, _('在线状态'))
                ])
            ].concat(sessions.length ? sessions.map(function(s) {
                return E('tr', { 'class': 'tr' }, [
                    E('td', { 'class': 'td' }, s.name), E('td', { 'class': 'td' }, s.source),
                    E('td', { 'class': 'td' }, s.up ? _('在线') : _('未在线'))
                ]);
            }) : [ E('tr', {'class':'tr'}, E('td', {'class':'td','colspan':3}, _('无附加会话'))) ])),
            E('p', {}, E('button', { 'class': 'cbi-button', 'type': 'button',
                'click': function() { window.location.reload(); } }, _('刷新状态')))
        ]);
    },
    handleSave: null,
    handleSaveApply: null,
    handleReset: null
});
