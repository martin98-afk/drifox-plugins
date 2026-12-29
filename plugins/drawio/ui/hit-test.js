// 部分 Servo 版本只报告最外层 SVG。沿用编辑器的画布坐标、缩放和图元检测。
(() => {
    if (location.origin !== 'https://embed.diagrams.net' || window.__drifoxPickInstalled) return;
    window.__drifoxPickInstalled = true;

    // 部分 Servo 版本会把带自适应颜色的 SVG 填充渲染成黑色，并丢失描边。
    // 采用 draw.io 已经在对应元素上写入的回退色，不修改图表模型。
    function fixPaint(node) {
        if (node.namespaceURI !== 'http://www.w3.org/2000/svg' || !node.style) return;
        for (const name of ['fill', 'stroke']) {
            const color = node.getAttribute(name);
            if (color && /light-dark\(|var\(/.test(node.style[name]) && node.style[name] !== color) {
                node.style[name] = color;
            }
        }
    }
    new MutationObserver(records => {
        for (const record of records) {
            if (record.type === 'attributes') fixPaint(record.target);
            for (const node of record.addedNodes) {
                if (node.nodeType !== 1) continue;
                fixPaint(node);
                for (const child of node.querySelectorAll('svg [style]')) fixPaint(child);
            }
        }
    }).observe(document, {subtree: true, childList: true, attributes: true, attributeFilter: ['style']});

    // 展开图形库或缩放时，编辑器可能只移动 SVG，留在旧位置的 HTML 标签需要重新排版。
    function syncLabels(view) {
        const transform = view?.updateDrawPaneTransform;
        if (typeof transform !== 'function') return;
        view.updateDrawPaneTransform = function (...args) {
            const result = transform.apply(this, args);
            const key = this.drawPane?.getAttribute('transform');
            if (!key || this._drifoxTransform === key) return result;
            this._drifoxTransform = key;
            if (!this._drifoxFrame) {
                this._drifoxFrame = requestAnimationFrame(() => {
                    this._drifoxFrame = null;
                    const renderer = this.graph?.cellRenderer;
                    if (typeof renderer?.redrawLabel !== 'function') return;
                    this.states?.visit?.((_, state) => {
                        if (state?.text?.node?.localName === 'div') renderer.redrawLabel(state, true);
                    });
                });
            }
            return result;
        };
    }

    let attempts = 0;
    const timer = setInterval(() => {
        if (++attempts >= 600) clearInterval(timer);
        const proto = window.mxGraph?.prototype;
        const update = proto?.updateMouseEvent;
        if (typeof update !== 'function' || typeof proto.getCellAt !== 'function') return;
        clearInterval(timer);
        syncLabels(window.mxGraphView?.prototype);
        proto.updateMouseEvent = function (...args) {
            const event = update.apply(this, args);
            if (event && !event.getState() && event.getEvent()?.target?.localName === 'svg') {
                const cell = this.getCellAt(event.getGraphX(), event.getGraphY());
                if (cell) event.state = event.sourceState = this.view.getState(cell);
            }
            return event;
        };
    }, 100);
})();
