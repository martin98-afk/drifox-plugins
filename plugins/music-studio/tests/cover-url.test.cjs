// 封面降采样规则：三平台各走各的 URL 形态，原图与缩略图差一个数量级。
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../web/theme.js'), 'utf8');
// theme.js 末尾定义 Theme（依赖 document），这里只取顶层的 coverUrl
const context = vm.createContext({
  URL,
  document: { documentElement: { style: { setProperty() {} } }, body: { classList: { add() {}, remove() {} } } },
  Image: function () {},
});
const coverUrl = vm.runInContext(`${source}\ncoverUrl;`, context);

test('网易云封面追加 param=NyN，保留已有更小尺寸', () => {
  const base = 'https://p1.music.126.net/qv8Be1pKsY06j-2eNmeeXw==/109951173917179424.jpg';
  assert.equal(coverUrl(base, 200), `${base}?param=200y200`);
  assert.equal(coverUrl(base, 64), `${base}?param=64y64`);
  // 已有更小的 120 不应被拉回 300
  assert.equal(coverUrl(`${base}?param=120y120`, 300), `${base}?param=120y120`);
});

test('QQ 封面按档位替换 R300x300M000', () => {
  const base = 'https://y.gtimg.cn/music/photo_new/T002R300x300M000000MkMni19ClKG.jpg';
  assert.equal(coverUrl(base, 120), 'https://y.gtimg.cn/music/photo_new/T002R150x150M000000MkMni19ClKG.jpg');
  assert.equal(coverUrl(base, 200), 'https://y.gtimg.cn/music/photo_new/T002R150x150M000000MkMni19ClKG.jpg');
  assert.equal(coverUrl(base, 300), base);
  assert.equal(coverUrl(base, 600), 'https://y.gtimg.cn/music/photo_new/T002R500x500M000000MkMni19ClKG.jpg');
});

test('B 站封面追加 @Nw_Nh.jpg，替换已有后缀', () => {
  const base = 'https://i0.hdslb.com/bfs/archive/958a.jpg';
  assert.equal(coverUrl(base, 200), `${base}@200w_200h.jpg`);
  assert.equal(coverUrl(`${base}@320w_200h.jpg`, 120), `${base}@120w_120h.jpg`);
});

test('未知域名、空值与非法 URL 原样返回', () => {
  assert.equal(coverUrl('', 200), '');
  assert.equal(coverUrl('not a url', 200), 'not a url');
  assert.equal(coverUrl('https://example.com/a.jpg', 200), 'https://example.com/a.jpg');
});
