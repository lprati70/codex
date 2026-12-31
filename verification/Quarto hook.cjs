'use strict';

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const { DatabaseSync } = require('node:sqlite');

const directory = process.argv[2];
if (!directory || !fs.existsSync(directory)) throw Error('Missing evidence directory');
const home = os.homedir();
const profile = path.join(home, '.codex');
if (fs.existsSync(path.join(profile, 'auth.json'))) throw Error('Expected an unauthenticated fixture');
const safe = os.userInfo().username.toLowerCase();
const sentinel = safe === 'runneradmin' ? 'runner-70625.json' : safe === 'wdagutilityaccount' ? 'sandbox-70625.json' : '';
if (!sentinel || !fs.existsSync(path.join('C:\\Collaudo', sentinel))) throw Error('Isolated runner required');

function ndjson(file) {
    if (!fs.existsSync(file)) return [];
    return fs.readFileSync(file, 'utf8').trim().split(/\r?\n/).filter(Boolean).map(line => JSON.parse(line));
}
function query(file, sql, ...params) {
    const db = new DatabaseSync(file, {readOnly: true});
    try { return db.prepare(sql).all(...params); } finally { db.close(); }
}
function hash(file) { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); }
function exact(row) {
    const result = row.wireResult;
    return row.ack === true && result && Object.keys(result).length === 3 &&
        result.resultType === 'complete' && result.isError === false && Array.isArray(result.content) &&
        result.content.length === 1 && Object.keys(result.content[0]).length === 2 &&
        result.content[0].type === 'text' && result.content[0].text === '{}';
}
const output = {format: 1, condition: 'ordinary', pass: false};
try {
    const state = path.join(profile, 'state_5.sqlite');
    const [row, extra] = query(state, 'SELECT id, title, memory_mode, rollout_path FROM threads WHERE title=?', '7');
    if (!row || extra) throw Error('Expected one graphical fixture thread');
    output.thread = row.id;
    output.finalMode = row.memory_mode;
    const records = ndjson(row.rollout_path);
    const complete = records.filter(r => r.type === 'event_msg' &&
        ['task_complete','turn_complete'].includes(r.payload?.type) && r.payload.last_agent_message === '15');
    if (complete.length === 1) {
        output.turn = complete[0].payload.turn_id;
        output.completedAt = complete[0].timestamp;
    }
    output.turnContexts = records.filter(r => r.type === 'turn_context' && r.payload.turn_id === output.turn)
        .map(r => ({turn: r.payload.turn_id, disabledPluginIds: r.payload.disabled_plugin_ids ?? null}));
    output.manifests = [];
    const cache = path.join(profile,'plugins','cache','openai-bundled');
    for (const plugin of ['browser','chrome','computer-use','unified-computer-use']) {
        const version = path.join(cache,plugin,'26.1218.102019');
        const manifest = path.join(version,'.codex-plugin','plugin.json');
        if (!fs.existsSync(manifest)) continue;
        const obj = JSON.parse(fs.readFileSync(manifest,'utf8'));
        const registration = {plugin, version: obj.version, hash: hash(manifest),
            stop: (obj.hooks?.hooks?.Stop ?? []).flatMap(group => group.hooks.map(h => ({server:h.server,tool:h.tool})))};
        if (typeof obj.mcpServers === 'string') {
            const config = path.join(version, obj.mcpServers);
            if (fs.existsSync(config)) {
                const srv = JSON.parse(fs.readFileSync(config,'utf8')).mcpServers?.cua_repl;
                registration.mcpFileHash = hash(config);
                if (srv) registration.cuaEnabledInPluginFile = srv.enabled ?? null;
            }
        }
        output.manifests.push(registration);
    }
    output.decisions = [];
    for (const name of fs.readdirSync(profile).filter(n => /^logs.*\.sqlite$/.test(n))) {
        const selected = query(path.join(profile,name),
            "SELECT id,ts,ts_nanos,feedback_log_body FROM logs WHERE target='hook70625' OR feedback_log_body LIKE '%H70625 %' ORDER BY id");
        for (const r of selected) {
            const text = r.feedback_log_body;
            const start = text.indexOf('H70625 ');
            if (start >= 0 && text.includes(row.id) && output.turn && text.includes(output.turn)) {
                output.decisions.push({id:r.id, seconds:r.ts, nanos:r.ts_nanos, detail:text.slice(start,start+520)});
            }
        }
    }
    const server = name => ndjson(path.join(home,name+'.ndjson'));
    const hookRows = ['node_repl','cua_repl'].map(name => {
        const raw = server(name);
        const dispatch = raw.filter(r => r.dispatch && r.thread===row.id && r.turn===output.turn && r.event==='Stop');
        const ack = raw.filter(r => r.stop && r.session===row.id && r.turn===output.turn);
        const linked = ack.every(a => dispatch.filter(d => d.pid===a.pid && d.rpcId===a.rpcId &&
            d.server===a.server && d.tool==='turn_ended' && d.time<=a.time).length === 1);
        return {name, dispatch, ack, linked};
    });
    output.servers = hookRows;
    const [node,cua] = hookRows;
    const fourth = cua.ack[0];
    const nativeProbe = path.join('C:\\Collaudo','hook-result.json');
    output.native = fs.existsSync(nativeProbe) ? JSON.parse(fs.readFileSync(nativeProbe,'utf8')) : null;
    const responses = ndjson(path.join('C:\\Collaudo','desktop-provider.ndjson')).filter(r=>r.kind==='clean');
    output.candidatePeer = responses.length===1 && responses[0].peer?.candidate===true && responses[0].peer?.desktop===true;
    output.exact = [...node.ack,...cua.ack].filter(exact).length;
    const n=output.native;
    output.pass = Boolean(n && n.thread===row.id && n.turn===output.turn && n.completed && output.candidatePeer &&
        complete.length===1 && node.linked && cua.linked && node.dispatch.length===3 && node.ack.length===3 &&
        cua.dispatch.length===1 && cua.ack.length===1 && output.exact===4 && output.finalMode==='enabled' &&
        n.before===3 && n.bounded===1 && n.during===1 && fourth.before===3 && fourth.during===1 && fourth.bounded===1 &&
        fourth.heldMs>=400 && fourth.heldMs<3000 && Date.parse(output.completedAt)>=fourth.forwardedAt);
} catch(error) {
    output.error = error.message;
} finally {
    fs.writeFileSync(path.join(directory,'Riscontro quarto hook.json'),JSON.stringify(output,null,2));
    console.log(JSON.stringify({thread:output.thread,turn:output.turn,pass:output.pass,exact:output.exact,error:output.error}));
}
