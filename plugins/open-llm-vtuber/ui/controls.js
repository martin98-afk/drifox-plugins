// 新网页不持有上一页的音轨，不能沿用上次的绿色开麦状态。
localStorage.setItem('micOn', 'false');
function microphoneButton() {
  return document.querySelector('button[aria-label="Raise hand"]')?.previousElementSibling;
}

// 通过原版控件退出采集，令按钮、检测器和预览与系统设备状态一致。
window.addEventListener('drifox-hide', () => {
  if (localStorage.getItem('micOn') === 'true') microphoneButton()?.click();
  const preview = document.querySelector('#root video');
  if (preview?.srcObject?.getVideoTracks().length) preview.click();
});

// 复用原版输入框的回车逻辑，保留附件、打断及输入法处理。
function attachSendButton() {
  const field = document.querySelector('button[aria-label="Attach file"] + textarea');
  if (!field || field.parentElement.querySelector('[data-drifox-send]')) return;
  const mic = microphoneButton();
  if (mic) {
    mic.title = '点击开关麦克风，等按钮变绿后说话，停顿时自动发送';
    mic.setAttribute('aria-label', '开关麦克风');
  }
  const send = document.createElement('button');
  send.type = 'button';
  send.dataset.drifoxSend = '';
  send.textContent = '发送';
  send.style.cssText = 'position:absolute;right:6px;bottom:6px;padding:4px 9px;' +
    'border-radius:8px;color:white;background:#6444ce;font-size:13px;cursor:pointer;z-index:1';
  field.style.paddingRight = '56px';
  field.style.minWidth = '0';
  send.addEventListener('click', () => {
    if (field.disabled || field.readOnly) return;
    field.focus();
    field.dispatchEvent(new KeyboardEvent('keydown', {
      bubbles: true, cancelable: true, key: 'Enter', code: 'Enter', keyCode: 13, which: 13
    }));
  });
  field.after(send);
}
window.addEventListener('DOMContentLoaded', () => {
  const root = document.querySelector('#root');
  if (!root) return;
  attachSendButton();
  new MutationObserver(attachSendButton).observe(root, {childList: true, subtree: true});
}, {once: true});
