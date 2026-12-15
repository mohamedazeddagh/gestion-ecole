// Local WhatsApp direct-send service (Baileys) for Gestion Ecole.
// Binds ONLY to 127.0.0.1:8011; the FastAPI backend proxies it.
// Auth state (linked-device session) persists in ./auth -- never commit it.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import makeWASocket, {
  useMultiFileAuthState,
  DisconnectReason,
  fetchLatestBaileysVersion,
} from '@whiskeysockets/baileys';
import QRCode from 'qrcode';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.WA_PORT || 8011);
const AUTH_DIR = process.env.WA_AUTH_DIR || path.join(HERE, 'auth');

let sock = null;
let state = { status: 'disconnected', qr: null, me: null, error: null };
let reconnectTimer = null;
let starting = false;

const statusPayload = () => ({
  connected: state.status === 'connected',
  status: state.status, // disconnected | connecting | qr | connected
  me: state.me,
  error: state.error,
});

function normalizePhone(phone) {
  let p = String(phone || '').replace(/\D/g, '');
  if (p.startsWith('00212')) p = p.slice(2);
  else if (p.startsWith('0')) p = '212' + p.slice(1);
  else if (/^[67]\d{8}$/.test(p)) p = '212' + p;
  return p;
}

// Schedule a single reconnect; never stack timers from stale sockets.
function scheduleReconnect(delay = 3000) {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    starting = false;
    startSocket().catch((e) => {
      console.error('[whatsapp] reconnect failed:', e);
      scheduleReconnect(5000);
    });
  }, delay);
  reconnectTimer.unref?.();
}

async function startSocket() {
  if (starting) return;
  starting = true;
  try {
    fs.mkdirSync(AUTH_DIR, { recursive: true });
    const { state: authState, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
    let version;
    try {
      const latest = await fetchLatestBaileysVersion();
      version = latest.version;
      console.log('[whatsapp] Baileys WA version', version?.join('.'), 'isLatest=', latest.isLatest);
    } catch (e) {
      console.warn('[whatsapp] fetchLatestBaileysVersion failed, using bundled version:', e?.message || e);
    }
    state = { ...state, status: state.status === 'connected' ? 'connected' : 'connecting' };
    // Capture THIS socket instance in the closure. Handlers must never read
    // the global `sock`: a 'close' sets it to null (and a reconnect replaces
    // it), so a late 'open'/'qr' event from the old socket crashed reading
    // .user of null, or clobbered the new socket's state.
    const current = makeWASocket({
      auth: authState,
      ...(version ? { version } : {}),
      printQRInTerminal: false,
      markOnlineOnConnect: false,
      syncFullHistory: false,
    });
    sock = current;
    const isCurrent = () => sock === current;
    current.ev.on('creds.update', () => { if (isCurrent()) saveCreds(); });
    current.ev.on('connection.update', async (update) => {
      if (!isCurrent()) return; // stale socket event after reconnect/logout
      const { connection, lastDisconnect, qr } = update || {};
      if (qr) {
        try {
          const dataUrl = await QRCode.toDataURL(qr, { width: 320, margin: 2 });
          if (!isCurrent()) return; // superseded while rendering the QR
          state = { status: 'qr', qr: dataUrl, me: null, error: null };
        } catch (e) {
          if (isCurrent()) state = { ...state, status: 'qr', qr: null, error: String(e?.message || e) };
        }
      }
      if (connection === 'open') {
        const id = current?.user?.id || '';
        state = {
          status: 'connected', qr: null, error: null,
          me: { phone: id.split(':')[0].split('@')[0] || null, name: current?.user?.name || null },
        };
        console.log('[whatsapp] connected as', state.me.phone || '?');
      }
      if (connection === 'close') {
        const code = lastDisconnect?.error?.output?.statusCode;
        const loggedOut = code === DisconnectReason.loggedOut;
        state = { status: 'disconnected', qr: null, me: null, error: loggedOut ? 'logged_out' : (lastDisconnect?.error?.message || null) };
        if (isCurrent()) sock = null;
        if (loggedOut) {
          // Session invalidated on the phone: wipe auth so a fresh QR is issued.
          try { fs.rmSync(AUTH_DIR, { recursive: true, force: true }); } catch {}
        }
        // Auto-reconnect (also after logout, to present a new QR).
        scheduleReconnect(loggedOut ? 1000 : 3000);
      }
    });
  } catch (e) {
    state = { status: 'disconnected', qr: null, me: null, error: String(e?.message || e) };
    console.error('[whatsapp] start failed:', e);
    scheduleReconnect(5000);
  } finally {
    if (sock) starting = false;
  }
}

// Last-resort guard: a stray Baileys rejection/exception must not kill the
// service (the app would report "service non démarré"). Log it and, if we
// are not connected, make sure a reconnect is on its way.
process.on('unhandledRejection', (e) => {
  console.error('[whatsapp] unhandledRejection:', e);
  if (!sock || state.status !== 'connected') scheduleReconnect(3000);
});
process.on('uncaughtException', (e) => {
  console.error('[whatsapp] uncaughtException:', e);
  if (!sock || state.status !== 'connected') scheduleReconnect(3000);
});


const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const maskPhone = (p) => (p.length > 6 ? p.slice(0, 4) + '***' + p.slice(-2) : '***');
function errorInfo(e) {
  return {
    message: e?.message || String(e),
    statusCode: e?.output?.statusCode || e?.statusCode || e?.data?.statusCode || null,
    data: e?.data || e?.output?.payload || null,
  };
}
function asJid(value, suffix) {
  if (!value) return null;
  const v = String(value).trim();
  if (!v) return null;
  return v.includes('@') ? v : v + suffix;
}
// Resolve the recipient through WhatsApp before sending. Newer accounts are
// addressed by LID (@lid); sending straight to <phone>@s.whatsapp.net can fail
// in assertSessions with "bad-request" (400) when the session is under the LID.
// Returns ordered candidate JIDs: LID first, then the phone JID.
async function resolveWhatsAppJids(to) {
  const phoneJid = `${to}@s.whatsapp.net`;
  const current = sock; // capture: global may be nulled/replaced mid-await
  if (typeof current?.onWhatsApp !== 'function') return [phoneJid];
  try {
    const results = await current.onWhatsApp(phoneJid);
    const hit = Array.isArray(results) ? results[0] : results;
    console.log('[whatsapp] onWhatsApp', maskPhone(to), JSON.stringify(hit || null));
    if (hit && hit.exists === false) {
      const err = new Error("Ce numéro n'est pas sur WhatsApp");
      err.code = 422;
      throw err;
    }
    const candidates = [asJid(hit?.lid, '@lid'), asJid(hit?.jid, '@s.whatsapp.net'), phoneJid]
      .filter(Boolean);
    return [...new Set(candidates)];
  } catch (e) {
    if (e?.code === 422) throw e;
    console.warn('[whatsapp] onWhatsApp failed for', maskPhone(to), errorInfo(e), '- falling back to phone JID');
    return [phoneJid];
  }
}
async function trySend(jid, text, to, attempt) {
  const current = sock; // capture: global may be nulled/replaced mid-await
  if (!current) throw new Error('WhatsApp non connecté');
  try { await current.presenceSubscribe(jid); } catch (e) {
    console.warn('[whatsapp] presenceSubscribe failed', jid, errorInfo(e).message);
  }
  console.log(`[whatsapp] send attempt ${attempt} to ${maskPhone(to)} via ${jid}`);
  return current.sendMessage(jid, { text });
}
async function sendWhatsApp(to, text) {
  let candidates = await resolveWhatsAppJids(to);
  try {
    const result = await trySend(candidates[0], text, to, 1);
    console.log('[whatsapp] sent to', maskPhone(to), 'via', candidates[0], 'id=', result?.key?.id || null);
    return { result, jid: candidates[0] };
  } catch (firstError) {
    console.error('[whatsapp] send attempt 1 failed for', maskPhone(to), 'via', candidates[0], errorInfo(firstError));
    if (firstError?.stack) console.error(firstError.stack);
    // Retry once: re-resolve (fresh LID/JID mapping) and prefer the alternate
    // address (phone JID if LID failed, LID if phone JID failed).
    const failedJid = candidates[0];
    await sleep(1500);
    if (!sock || state.status !== 'connected') throw firstError;
    try { candidates = await resolveWhatsAppJids(to); } catch (e) { if (e?.code === 422) throw e; }
    const target = candidates.find((j) => j !== failedJid) || candidates[0] || failedJid;
    try {
      const result = await trySend(target, text, to, 2);
      console.log('[whatsapp] sent on retry to', maskPhone(to), 'via', target, 'id=', result?.key?.id || null);
      return { result, jid: target };
    } catch (secondError) {
      console.error('[whatsapp] send attempt 2 failed for', maskPhone(to), 'via', target, errorInfo(secondError));
      if (secondError?.stack) console.error(secondError.stack);
      throw secondError;
    }
  }
}

async function logout() {
  clearTimeout(reconnectTimer);
  reconnectTimer = null;
  const current = sock;
  sock = null; // first: any late event from `current` is now stale/ignored
  try { if (current) await current.logout(); } catch { /* already closed */ }
  try { current?.end?.(); } catch {}
  try { fs.rmSync(AUTH_DIR, { recursive: true, force: true }); } catch {}
  state = { status: 'disconnected', qr: null, me: null, error: null };
  starting = false;
  await startSocket(); // fresh QR for the next link
  return statusPayload();
}

function sendJson(res, code, obj) {
  const body = JSON.stringify(obj);
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(body) });
  res.end(body);
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let data = '';
    req.on('data', (chunk) => {
      data += chunk;
      if (data.length > 64 * 1024) { reject(new Error('body too large')); req.destroy(); }
    });
    req.on('end', () => {
      if (!data) return resolve({});
      try { resolve(JSON.parse(data)); } catch { reject(new Error('invalid JSON')); }
    });
    req.on('error', reject);
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  try {
    if (req.method === 'GET' && (url.pathname === '/status' || url.pathname === '/health')) {
      return sendJson(res, 200, statusPayload());
    }
    if (req.method === 'GET' && url.pathname === '/qr') {
      return sendJson(res, 200, { ...statusPayload(), qr: state.qr });
    }
    if (req.method === 'POST' && url.pathname === '/send') {
      const { phone, message } = await readBody(req);
      const to = normalizePhone(phone);
      const text = String(message || '').trim();
      if (!/^\d{8,15}$/.test(to)) return sendJson(res, 422, { detail: 'Numéro WhatsApp invalide' });
      if (!text || text.length > 4096) return sendJson(res, 422, { detail: 'Message WhatsApp vide ou trop long' });
      if (state.status !== 'connected' || !sock) {
        return sendJson(res, 409, { detail: 'WhatsApp non connecté : scannez le QR code dans Réglages > WhatsApp' });
      }
      try {
        const { result, jid } = await sendWhatsApp(to, text);
        return sendJson(res, 200, { sent: true, to, jid, id: result?.key?.id || null });
      } catch (e) {
        const info = errorInfo(e);
        console.error('[whatsapp] /send failed for', maskPhone(to), info);
        const code = e?.code === 422 ? 422 : 502;
        return sendJson(res, code, { sent: false, detail: `Envoi WhatsApp échoué : ${info.message}${info.statusCode ? ' (' + info.statusCode + ')' : ''}` });
      }
    }
    if (req.method === 'POST' && url.pathname === '/logout') {
      return sendJson(res, 200, await logout());
    }
    return sendJson(res, 404, { detail: 'Not found' });
  } catch (e) {
    console.error('[whatsapp] request error:', e);
    return sendJson(res, 500, { detail: String(e.message || e) });
  }
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[whatsapp] service on http://127.0.0.1:${PORT} (auth: ${AUTH_DIR})`);
  startSocket().catch((e) => { console.error('[whatsapp] initial start failed:', e); scheduleReconnect(5000); });
});
