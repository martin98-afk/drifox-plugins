// 使用酒馆自身的导入处理器，保留其格式校验、重名处理及标签选择。
(async (target, data) => {
    const context = () => window.SillyTavern.getContext();
    const state = window.drifoxImport = {status: 'pending'};
    try {
        const c = context();
        if (c.isGenerating()) throw new Error();
        if (typeof target === 'string') {
            if (target === 'chat' && !c.chatId) {
                state.status = 'nochat';
                return;
            }
            const input = document.getElementById(target + '_import_file');
            if (!input) throw new Error();
            const parts = [];
            state.append = encoded => {
                parts.push(Uint8Array.from(atob(encoded), ch => ch.charCodeAt(0)));
                return true;
            };
            state.submit = () => {
                try {
                    const current = context();
                    if (current.isGenerating() || (target === 'chat' && current.chatId !== c.chatId)) throw new Error();
                    const type = /\.png$/i.test(data) ? 'image/png' : 'application/octet-stream';
                    const file = new File(parts, data, {type});
                    // Servo 不一定提供可构造的 DataTransfer。事件处理器在首次 await 前读取文件。
                    Object.defineProperty(input, 'files', {value: [file], configurable: true});
                    input.dispatchEvent(new Event(target === 'openai_preset' ? 'input' : 'change', {bubbles: true}));
                    return 'submitted';
                } catch {
                    return 'failed';
                } finally {
                    delete input.files;
                    delete window.drifoxImport;
                }
            };
            return;
        }
        const unchanged = () => {
            const now = context();
            return !now.isGenerating() && !now.groupId && now.chatId === target.chat &&
                now.characters[now.characterId]?.avatar === target.avatar;
        };
        const {importCharacterChat, openCharacterChat} = await import(location.origin + '/script.js');
        if (!unchanged()) throw new Error();
        const date = new Date().toISOString();
        const rows = [{user_name: c.name1, character_name: target.name, chat_metadata: {}, create_date: date}];
        for (const msg of data) {
            rows.push({...msg, name: msg.is_user ? c.name1 : target.name, is_system: false, send_date: date, extra: {}});
        }
        const form = new FormData();
        form.set('avatar_url', target.avatar);
        form.set('character_name', target.name);
        form.set('user_name', c.name1);
        form.set('file_type', 'jsonl');
        form.set('avatar', new File([rows.map(row => JSON.stringify(row)).join('\n')], 'DriFox.jsonl'));
        const [file] = await importCharacterChat(form, {refresh: false});
        if (!file) throw new Error();
        if (unchanged()) await openCharacterChat(file.replace(/\.jsonl$/, ''));
        state.status = 'imported';
    } catch {
        state.status = 'failed';
    }
})
