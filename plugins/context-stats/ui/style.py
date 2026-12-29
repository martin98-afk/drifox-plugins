"""欢迎卡片以 innerHTML 嵌入，所有样式限于本插件，不改宿主页面。"""

STYLE = """
.dfcs {
  --ink:#18283e; --muted:#53657c; --soft:#f4f7fb; --surface:#fff;
  --grid:#dfe7ef; --blue:#2878dc; --teal:#138272; --bar:#7fd5c0;
  --focus:#e3efff; --active:#174f9d;
  box-sizing:border-box; width:100%; min-width:0; max-width:1080px; margin:0 auto;
  padding:15px 16px 10px; background:var(--surface); color:var(--ink);
  border:1px solid var(--grid); border-radius:16px; text-align:left;
  font:inherit; font-size:13px; line-height:1.45; font-variant-numeric:tabular-nums;
  overflow-wrap:anywhere; white-space:normal;
}
.dfcs[data-mode="dark"] {
  --ink:#edf3fb; --muted:#afc0d8; --soft:#222f40; --surface:#172130;
  --grid:#334359; --blue:#62a0ea; --teal:#5fe0c0; --bar:#317f75;
  --focus:#253e5d; --active:#aed4ff;
}
.dfcs * {box-sizing:border-box}
.dfcs .cs-row {display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap}
.dfcs .cs-heading {font-size:16px; line-height:1.5; font-weight:700; color:var(--ink)}
.dfcs .cs-caption {font-size:12px; color:var(--muted)}
.dfcs .cs-metrics {display:flex; margin:13px 0 0}
.dfcs .cs-metric {flex:1; min-width:0; padding:0 10px}
.dfcs .cs-metric:last-child {border-left:1px solid var(--grid); padding-left:5%}
.dfcs .cs-label {color:var(--muted); font-size:12px; display:flex; align-items:center}
.dfcs .cs-key {width:15px; height:3px; border-radius:3px; background:var(--blue); margin-right:6px}
.dfcs .cs-msg {width:9px; height:11px; background:var(--teal); border-radius:2px}
.dfcs .cs-total {font-size:25px; line-height:1.3; font-weight:700; letter-spacing:-.4px; margin-right:8px}
.dfcs .cs-change {display:inline-block; font-size:12px; font-weight:500; color:var(--muted); vertical-align:3px;
  max-width:100%; padding:2px 6px; border-radius:6px; background:var(--soft)}
.dfcs .cs-chart {position:relative; padding:14px 0 0}
.dfcs .cs-scale {position:relative; height:134px; margin:0 40px}
.dfcs .cs-grid {position:absolute; left:0; right:0; height:1px; background:var(--grid)}
.dfcs .cs-axis {position:absolute; width:39px; color:var(--muted); font-size:11px; line-height:16px}
.dfcs .cs-left {right:100%; margin-right:5px; text-align:right}
.dfcs .cs-right {left:100%; margin-left:5px}
.dfcs .cs-axis span {position:absolute; top:-8px; width:100%; left:0; white-space:nowrap}
.dfcs .cs-layers {display:flex; position:absolute; left:0; right:0; top:0; height:100%}
.dfcs .cs-col {position:relative; flex:1; min-width:0}
.dfcs .cs-bar {position:absolute; width:48%; left:26%; bottom:0; background:var(--bar); border-radius:4px 4px 0 0}
.dfcs .cs-peak {background:var(--teal)}
.dfcs .cs-line {position:absolute; top:0; left:0; display:block; width:100%; height:100%; overflow:visible; pointer-events:none}
.dfcs .cs-dot {position:absolute; left:50%; width:7px; height:7px; margin:-3.5px 0 0 -3.5px;
  background:var(--surface); border-radius:50%; border:2px solid var(--blue)}
.dfcs .cs-days {display:flex; margin:8px 40px 6px; height:18px}
.dfcs .cs-day {flex:1; min-width:0; position:relative; color:var(--muted); font-size:11px}
.dfcs .cs-day span {position:absolute; width:42px; margin-left:-21px; left:50%; text-align:center; white-space:nowrap}
.dfcs .cs-hits {display:flex; margin:-166px 40px 32px; height:134px}
.dfcs .cs-hit {flex:1; min-width:0; z-index:1; border-radius:4px; cursor:crosshair}
.dfcs .cs-hit:hover,.dfcs .cs-hit:focus {z-index:2; background:rgba(50,129,223,.10); outline:1px solid var(--blue)}
.dfcs .cs-info,.dfcs .cs-tip {font-size:12px; border-radius:7px; padding:7px 10px;
  width:100%; color:var(--ink); background:var(--soft)}
.dfcs .cs-tip {display:none; position:absolute; bottom:0; left:0; z-index:2; color:var(--active); background:var(--focus)}
.dfcs .cs-hit:focus .cs-tip,.dfcs .cs-hit:hover .cs-tip {display:block}
.dfcs .cs-hit:hover {z-index:3}
.dfcs .cs-peak-mark {font-weight:600; color:var(--teal)}
.dfcs .cs-summary {padding:8px 0; border-bottom:1px solid var(--grid)}
.dfcs .cs-summary span {margin:2px 6px; color:var(--muted); font-size:12px}
.dfcs .cs-summary b {color:var(--ink); font-size:14px; font-weight:600}
.dfcs summary {cursor:pointer; padding:9px 4px 0; font-size:12px; color:var(--active); font-weight:600}
.dfcs summary:focus {outline:1px solid var(--blue); border-radius:5px}
.dfcs table {display:table; width:100%; border-collapse:collapse; margin:8px 0 0; font-size:12px; color:var(--ink)}
.dfcs th,.dfcs td {padding:5px 3px; text-align:right; border:0; border-bottom:1px solid var(--grid); background:var(--surface)}
.dfcs th:first-child {text-align:left}
.dfcs tbody th {font-weight:400}
.dfcs thead th,.dfcs tfoot td,.dfcs tfoot th,.dfcs tbody tr:hover>* {background:var(--soft)}
.dfcs .cs-message {padding:18px 4px; color:var(--muted)}
@media(max-width:480px) {
  .dfcs {padding:12px 10px 9px}
  .dfcs .cs-total {font-size:21px}
  .dfcs .cs-metric {padding:0 4px}
  .dfcs .cs-label {font-size:11px}
  .dfcs .cs-summary span {width:50%; margin:2px 0}
  .dfcs .cs-info,.dfcs .cs-tip {min-height:49px}
  .dfcs .cs-info .cs-caption {width:100%; font-size:11px}
  .dfcs .cs-hit:focus .cs-tip,.dfcs .cs-hit:hover .cs-tip {display:flex; align-items:center}
}
"""
