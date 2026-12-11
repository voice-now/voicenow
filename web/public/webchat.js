/*
 * Voice Now web chat widget.
 *
 * Embed:
 *   <script src="https://<your-app>/webchat.js"
 *           data-site-key="site-local" defer></script>
 *
 * Optional attributes:
 *   data-api-base   origin of the app when the widget is embedded on another
 *                   site (default: the origin that serves this script)
 *   data-title      panel heading (default: the business display name)
 *   data-position   "right" (default) or "left"
 *
 * The visitor session id is a random capability token kept in localStorage.
 * Replies arrive on a server-sent-events stream; the page never sees a tenant
 * id or an internal error.
 */
(function () {
  'use strict';

  var script = document.currentScript;
  if (!script) return;
  var siteKey = script.getAttribute('data-site-key') || 'site-local';
  var apiBase = (script.getAttribute('data-api-base') || '').replace(/\/+$/, '');
  if (!apiBase) {
    try {
      apiBase = new URL(script.src, window.location.href).origin;
    } catch (error) {
      apiBase = '';
    }
  }
  var position = script.getAttribute('data-position') === 'left' ? 'left' : 'right';
  var storageKey = 'vn-webchat-session:' + siteKey;
  var lastEventKey = 'vn-webchat-last-event:' + siteKey;

  var state = {
    sessionId: '',
    lastEventId: 0,
    greeting: 'Hi! Ask a question and the assistant will answer here.',
    title: '',
    open: false,
    source: null,
    sending: false,
    loaded: false
  };

  function randomId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID().replace(/-/g, '');
    }
    var bytes = new Uint8Array(16);
    if (window.crypto && window.crypto.getRandomValues) {
      window.crypto.getRandomValues(bytes);
    } else {
      for (var i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
    }
    return Array.prototype.map.call(bytes, function (b) {
      return ('0' + b.toString(16)).slice(-2);
    }).join('');
  }

  function storedSession() {
    try {
      var value = window.localStorage.getItem(storageKey);
      return value && /^[A-Za-z0-9_-]{16,64}$/.test(value) ? value : '';
    } catch (error) {
      return '';
    }
  }

  function saveSession(value) {
    try {
      if (value) window.localStorage.setItem(storageKey, value);
      else window.localStorage.removeItem(storageKey);
    } catch (error) {
      /* storage may be blocked; the in-memory session still works */
    }
  }

  state.sessionId = storedSession() || randomId();
  saveSession(state.sessionId);
  try {
    state.lastEventId = parseInt(window.localStorage.getItem(lastEventKey) || '0', 10) || 0;
  } catch (error) {
    state.lastEventId = 0;
  }

  // ------------------------------------------------------------------ styles

  var css = [
    '.vn-webchat{position:fixed;bottom:20px;z-index:2147483000;font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;font-size:14px;line-height:1.45;color:#17202a}',
    '.vn-webchat.vn-right{right:20px}.vn-webchat.vn-left{left:20px}',
    '.vn-webchat *{box-sizing:border-box}',
    '.vn-webchat-launcher{display:flex;align-items:center;gap:8px;border:0;border-radius:999px;padding:12px 18px;background:#17202a;color:#fff;font:inherit;font-weight:600;cursor:pointer;box-shadow:0 10px 30px rgba(15,23,42,.24)}',
    '.vn-webchat-launcher:hover{background:#243447}',
    '.vn-webchat-panel{width:min(380px,calc(100vw - 32px));height:min(560px,calc(100vh - 120px));display:none;flex-direction:column;background:#fff;border:1px solid #d9dee5;border-radius:16px;box-shadow:0 24px 60px rgba(15,23,42,.24);overflow:hidden}',
    '.vn-webchat.vn-open .vn-webchat-panel{display:flex}',
    '.vn-webchat.vn-open .vn-webchat-launcher{display:none}',
    '.vn-webchat-head{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:14px 16px;border-bottom:1px solid #e6eaef;background:#f8fafc}',
    '.vn-webchat-title{font-weight:700;font-size:15px}.vn-webchat-sub{color:#5b6b7c;font-size:12px}',
    '.vn-webchat-close{border:0;background:transparent;font-size:20px;line-height:1;cursor:pointer;color:#5b6b7c;padding:4px 6px;border-radius:8px}',
    '.vn-webchat-close:hover{background:#e9eef4}',
    '.vn-webchat-log{flex:1;overflow-y:auto;padding:16px;display:flex;flex-direction:column;gap:10px;background:#fbfcfd}',
    '.vn-webchat-msg{max-width:85%;padding:10px 12px;border-radius:12px;white-space:pre-wrap;word-break:break-word}',
    '.vn-webchat-msg.vn-visitor{align-self:flex-end;background:#17202a;color:#fff;border-bottom-right-radius:4px}',
    '.vn-webchat-msg.vn-agent{align-self:flex-start;background:#eef2f7;color:#17202a;border-bottom-left-radius:4px}',
    '.vn-webchat-msg.vn-blocked{background:#f4f1ea;color:#5a4a2b}',
    '.vn-webchat-who{font-size:11px;font-weight:600;color:#5b6b7c;margin-bottom:4px}',
    '.vn-webchat-form{display:flex;gap:8px;padding:12px;border-top:1px solid #e6eaef;background:#fff}',
    '.vn-webchat-input{flex:1;min-height:40px;max-height:120px;resize:none;border:1px solid #cdd6e0;border-radius:10px;padding:9px 10px;font:inherit;color:inherit}',
    '.vn-webchat-input:focus{outline:2px solid #17202a;outline-offset:1px}',
    '.vn-webchat-send{border:0;border-radius:10px;background:#17202a;color:#fff;font:inherit;font-weight:600;padding:0 16px;cursor:pointer}',
    '.vn-webchat-send:disabled{opacity:.55;cursor:default}',
    '.vn-webchat-foot{padding:6px 12px 10px;color:#7a8797;font-size:11px;background:#fff}',
    '.vn-webchat-status{display:inline-block;width:7px;height:7px;border-radius:50%;background:#9aa7b4;margin-right:6px}',
    '.vn-webchat-status.vn-live{background:#2f9e6b}',
    '@media (max-width:480px){.vn-webchat.vn-right{right:12px}.vn-webchat.vn-left{left:12px}}'
  ].join('');
  var style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  // ------------------------------------------------------------------- DOM

  var root = document.createElement('div');
  root.className = 'vn-webchat ' + (position === 'left' ? 'vn-left' : 'vn-right');
  root.innerHTML = [
    '<button type="button" class="vn-webchat-launcher" aria-label="Open chat">Chat with us</button>',
    '<section class="vn-webchat-panel" role="dialog" aria-label="Chat">',
    '  <header class="vn-webchat-head">',
    '    <div><div class="vn-webchat-title"></div><div class="vn-webchat-sub"><span class="vn-webchat-status"></span><span class="vn-webchat-state">Starting</span></div></div>',
    '    <button type="button" class="vn-webchat-close" aria-label="Close chat">&times;</button>',
    '  </header>',
    '  <div class="vn-webchat-log" role="log" aria-live="polite"></div>',
    '  <form class="vn-webchat-form">',
    '    <textarea class="vn-webchat-input" rows="1" maxlength="2000" aria-label="Message" placeholder="Write a message"></textarea>',
    '    <button type="submit" class="vn-webchat-send">Send</button>',
    '  </form>',
    '  <div class="vn-webchat-foot">Replies are generated for this conversation. A team member can join.</div>',
    '</section>'
  ].join('');
  document.body.appendChild(root);

  var launcher = root.querySelector('.vn-webchat-launcher');
  var panel = root.querySelector('.vn-webchat-panel');
  var log = root.querySelector('.vn-webchat-log');
  var form = root.querySelector('.vn-webchat-form');
  var input = root.querySelector('.vn-webchat-input');
  var sendButton = root.querySelector('.vn-webchat-send');
  var titleNode = root.querySelector('.vn-webchat-title');
  var stateNode = root.querySelector('.vn-webchat-state');
  var statusDot = root.querySelector('.vn-webchat-status');
  var closeButton = root.querySelector('.vn-webchat-close');
  var seen = {};

  function scrollLog() {
    log.scrollTop = log.scrollHeight;
  }

  function addMessage(kind, text, sender) {
    var wrap = document.createElement('div');
    wrap.className = 'vn-webchat-msg vn-' + kind;
    if (kind === 'agent' && sender === 'human') {
      var who = document.createElement('div');
      who.className = 'vn-webchat-who';
      who.textContent = 'Team';
      wrap.appendChild(who);
    }
    var body = document.createElement('div');
    body.textContent = text;
    wrap.appendChild(body);
    log.appendChild(wrap);
    scrollLog();
  }

  function setState(label, live) {
    stateNode.textContent = label;
    statusDot.classList.toggle('vn-live', !!live);
  }

  function openPanel() {
    state.open = true;
    root.classList.add('vn-open');
    input.focus();
    scrollLog();
  }

  function closePanel() {
    state.open = false;
    root.classList.remove('vn-open');
    launcher.focus();
  }

  launcher.addEventListener('click', openPanel);
  closeButton.addEventListener('click', closePanel);
  panel.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') closePanel();
  });

  // ---------------------------------------------------------------- network

  function url(path) {
    return apiBase + path;
  }

  function connectStream() {
    if (state.source) state.source.close();
    if (typeof window.EventSource !== 'function') {
      setState('Replies unavailable in this browser', false);
      return;
    }
    var streamUrl =
      url('/api/webchat/stream') +
      '?site_key=' + encodeURIComponent(siteKey) +
      '&session_id=' + encodeURIComponent(state.sessionId) +
      (state.lastEventId ? '&since=' + encodeURIComponent(String(state.lastEventId)) : '');
    var source = new window.EventSource(streamUrl);
    state.source = source;
    source.addEventListener('open', function () {
      setState('Connected', true);
    });
    source.addEventListener('error', function () {
      setState('Reconnecting', false);
    });
    source.addEventListener('message', function (event) {
      var payload;
      try {
        payload = JSON.parse(event.data);
      } catch (error) {
        return;
      }
      if (!payload || typeof payload.text !== 'string') return;
      var eventId = parseInt(event.lastEventId || '0', 10) || 0;
      var key = String(eventId) + ':' + payload.text;
      if (seen[key]) return;
      seen[key] = true;
      if (eventId > state.lastEventId) {
        state.lastEventId = eventId;
        try {
          window.localStorage.setItem(lastEventKey, String(eventId));
        } catch (error) {
          /* ignore */
        }
      }
      addMessage(payload.status === 'blocked' ? 'blocked' : 'agent', payload.text, payload.sender);
    });
  }

  function loadConfig() {
    fetch(url('/api/webchat/config') + '?site_key=' + encodeURIComponent(siteKey), {
      method: 'GET',
      headers: { Accept: 'application/json' }
    })
      .then(function (response) {
        if (!response.ok) throw new Error('config');
        return response.json();
      })
      .then(function (data) {
        state.loaded = true;
        state.greeting = typeof data.greeting === 'string' ? data.greeting : state.greeting;
        state.title = typeof data.display_name === 'string' ? data.display_name : '';
        titleNode.textContent = state.title || 'Chat';
        input.maxLength = data.max_message_chars || 2000;
        addMessage('agent', state.greeting, 'ai');
        connectStream();
      })
      .catch(function () {
        titleNode.textContent = 'Chat';
        setState('Offline', false);
      });
  }

  function sendMessage() {
    var text = input.value.trim();
    if (!text || state.sending) return;
    state.sending = true;
    sendButton.disabled = true;
    var payload = {
      site_key: siteKey,
      session_id: state.sessionId,
      message_id: randomId() + '-' + Date.now().toString(36),
      text: text
    };
    fetch(url('/api/webchat/message'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(function (response) {
        if (response.status === 429) throw new Error('slow down');
        if (!response.ok) throw new Error('send');
        return response.json();
      })
      .then(function () {
        addMessage('visitor', text, 'customer');
        input.value = '';
        input.style.height = 'auto';
      })
      .catch(function () {
        addMessage('blocked', 'That message could not be sent. Please try again.', 'system');
      })
      .then(function () {
        state.sending = false;
        sendButton.disabled = false;
        input.focus();
      });
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    sendMessage();
  });
  input.addEventListener('keydown', function (event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });
  input.addEventListener('input', function () {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 120) + 'px';
  });

  loadConfig();
})();
