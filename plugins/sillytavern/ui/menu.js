// 使用酒馆工具栏的尺寸、颜色与布局。网页只呈现菜单入口，宿主操作由 Qt 原生菜单发起。
(() => {
    const bar = document.getElementById('top-settings-holder');
    if (!bar) return false;
    if (document.getElementById('drifox-menu')) return true;
    const style = document.createElement('style');
    style.textContent = `
        #drifox-menu {color:inherit; border:none; background:none; cursor:pointer; padding:0; min-width:0}
        #drifox-menu span {font:700 clamp(10px,1.3vw,14px)/1 system-ui,sans-serif; padding:0; letter-spacing:-.4px}
        #drifox-menu span.closedIcon {opacity:.72}
        #drifox-menu:hover span, #drifox-menu:focus-visible span {opacity:1}
        #drifox-menu i {display:none}
        @media (max-width:680px) {
            #drifox-menu span {display:none}
            #drifox-menu i {display:inline-block}
            #top-settings-holder .drawer-icon {font-size:min(var(--topBarIconSize),5.8vw)}
        }
        body:has(#chat_completion_source option[value="custom:drifox:chat"]:checked) #custom_model_id_block,
        body:has(#chat_completion_source option[value="custom:drifox:chat"]:checked) #custom_provider_card .custom_provider_origin
            {display:none !important}
    `;
    document.head.append(style);
    const button = document.createElement('button');
    button.id = 'drifox-menu';
    button.type = 'button';
    button.className = 'drawer';
    button.title = 'DriFox · 模型、导入、引用和会话（F10）';
    button.setAttribute('aria-label', button.title);
    button.setAttribute('aria-haspopup', 'menu');
    button.innerHTML = '<span class="drawer-icon closedIcon">DriFox</span><i class="drawer-icon fa-solid fa-paw closedIcon"></i>';
    // 按下菜单时保留原选区。网页没有写入主窗或调用系统命令的回调。
    button.addEventListener('mousedown', e => e.preventDefault());
    bar.insertBefore(button, bar.querySelector(':scope > #rightNavHolder'));
    return true;
})
