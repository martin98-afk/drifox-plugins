// 页面刷新后重新注册。连接信息只写入本次生成请求，持久设置不保留任何可用端点或凭据。
(async ({ origin, endpoint, ticket, models, select, reveal }) => {
    if (location.origin !== origin || location.pathname !== '/') return;
    const context = () => window.SillyTavern.getContext();
    const id = 'drifox:chat';
    const state = window.drifoxTavern ??= {};
    state.status = 'linking';
    try {
        if (context().customProviders?.apiVersion !== 1) throw new Error();
        const registry = await import(origin + '/scripts/custom-providers.js');
        const api = await import(origin + '/scripts/openai.js');
        const definition = {
            label: 'DriFox',
            defaults: {custom_url: 'http://127.0.0.1:0/drifox/v1', custom_model: 'drifox-current'},
            models: {mode: 'manual', suggestions: models},
            auth: {mode: 'none'},
            controls: {hide: ['function_calling', 'web_search', 'request_images', 'n']},
            note: '通过 DriFox 的独立会话生成回复。跟随当前模型，或在下方选择指定模型。'
        };
        if (state.handle) {
            state.handle.update(definition);
        } else {
            state.handle = registry.registerCustomProvider('drifox', 'chat', definition);
        }
        const { eventSource, eventTypes } = context();
        const ready = eventTypes.CHAT_COMPLETION_SETTINGS_READY;
        if (state.onRequest) eventSource.removeListener(ready, state.onRequest);
        state.onRequest = (request, source) => {
            if (source?.customProviderId !== id || request.chat_completion_source !== 'custom') return;
            request.custom_url = endpoint;
            request.custom_include_headers = JSON.stringify({'X-DriFox-Ticket': ticket});
            request.custom_auth = {version: 1, auth: {mode: 'none'}, credential: {mode: 'none'}};
        };
        eventSource.on(ready, state.onRequest);
        const change = (selector, value) => {
            const input = document.querySelector(selector);
            input.value = value;
            input.dispatchEvent(new Event('change', {bubbles: true}));
        };
        if (select && context().mainApi !== 'openai') change('#main_api', 'openai');
        if (select && context().customProviders.active() !== id) {
            change('#chat_completion_source', 'custom:' + id);
        }
        if (context().mainApi === 'openai' && context().customProviders.active() === id) {
            const active = context().chatCompletionSettings.custom_provider_state.active;
            active.models = definition.models;
            api.refreshCustomConnection();
            document.querySelector('#api_button_openai').click();
            if (reveal && document.querySelector('#rm_api_block.closedDrawer')) {
                document.querySelector('#API-status-top').click();
            }
            state.status = 'connected';
        } else {
            state.status = select ? 'failed' : 'available';
        }
    } catch {
        state.status = 'unsupported';
    }
})
