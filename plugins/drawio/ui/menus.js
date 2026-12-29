// 仅处理 draw.io 编辑器。坐标始终使用编辑器 iframe 自己的 CSS 像素。
(() => {
    if (location.origin !== 'https://embed.diagrams.net' || window.__drifoxMenus) return;
    window.__drifoxMenus = true;

    function alignMenus() {
        const item = document.querySelector('.geMenubar .geItem[aria-expanded="true"]');
        if (!item) return;
        const anchor = item.getBoundingClientRect();
        const top = Math.ceil(anchor.bottom);
        const bottom = innerHeight - 4;
        const menus = document.querySelectorAll('body > div.mxPopupMenu');

        for (const [index, menu] of menus.entries()) {
            // 原编辑器按整个视口限制高度，较长的菜单会被向上推到菜单栏内。
            // 只使用按钮下方的空间，保留编辑器自己的菜单滚动和键盘交互。
            menu.style.boxSizing = 'border-box';
            menu.style.maxWidth = innerWidth + 'px';
            menu.style.maxHeight = Math.max(0, bottom - top) + 'px';
            const rect = menu.getBoundingClientRect();
            let x = anchor.left;
            let y = top;
            if (index > 0) {
                // 子菜单是挂在 body 下的兄弟节点。offsetTop 不包含父菜单的滚动量。
                const parent = menus[index - 1];
                const row = parent.querySelector('tr[aria-expanded="true"]');
                if (!row || !menu.firstElementChild) continue;
                const pane = parent.getBoundingClientRect();
                const inset = menu.firstElementChild.getBoundingClientRect().top - rect.top + menu.scrollTop;
                x = pane.right - 1;
                if (x + rect.width > innerWidth) x = pane.left + 1 - rect.width;
                y = row.getBoundingClientRect().top - inset;
            }
            menu.style.left = Math.max(0, Math.min(x, innerWidth - rect.width)) + 'px';
            menu.style.top = Math.max(top, Math.min(y, bottom - rect.height)) + 'px';
        }
    }

    function install() {
        // Servo 会把表格单元格中绝对定位的勾选标记和子菜单箭头堆在首行。
        // 图标回到所在行的排版流，沿用原图标和给它预留的左右空白。
        const css = document.createElement('style');
        css.textContent = `
            table.mxPopupMenu td.mxPopupMenuItem > div[style*="background-image"] {
                position: static !important;
                pointer-events: none;
            }
            table.mxPopupMenu td.mxPopupMenuItem[align="left"] > div[style*="background-image"] {
                float: left;
                margin: -2px 0 -2px -24px !important;
            }
            table.mxPopupMenu tr[aria-haspopup="menu"] > td:last-child > div[style*="background-image"] {
                vertical-align: middle;
                margin: -1px 0 -1px -18px !important;
            }
        `;
        document.head.appendChild(css);
        new MutationObserver(records => {
            if (records.some(r => Array.from(r.addedNodes).some(el => el.matches?.('div.mxPopupMenu')))) {
                alignMenus();
            }
        }).observe(document.body, {childList: true});
        window.addEventListener('resize', alignMenus);
        document.addEventListener('scroll', event => {
            if (event.target.matches?.('div.mxPopupMenu') && event.target.querySelector('tr[aria-expanded="true"]')) {
                alignMenus();
            }
        }, true);
    }

    if (document.body) install();
    else document.addEventListener('DOMContentLoaded', install, {once: true});
})();
