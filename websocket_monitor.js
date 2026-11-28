/*
 * Salt-okunur WebSocket gözlemcisi.
 * F12 > Console'a kullanıcı tarafından yapıştırılarak çalıştırılır.
 * Mesaj üretmez, bağlantı açmaz ve kapatmaz.
 */
(() => {
  "use strict";

  if (window.WebSocketMonitor?.installed) {
    console.warn("WebSocketMonitor zaten kurulu.");
    return;
  }

  const NativeWebSocket = window.WebSocket;
  const nativeSend = NativeWebSocket.prototype.send;
  const sessions = new Map();
  const messages = [];
  let nextSessionId = 1;

  const bytePreview = (buffer, limit = 64) => {
    const bytes = new Uint8Array(buffer, 0, Math.min(buffer.byteLength, limit));
    return [...bytes].map((value) => value.toString(16).padStart(2, "0")).join(" ");
  };

  const describePayload = (payload) => {
    if (typeof payload === "string") {
      let parsed;
      try {
        parsed = JSON.parse(payload);
      } catch {
        parsed = undefined;
      }
      return { kind: "text", length: payload.length, text: payload, parsed };
    }
    if (payload instanceof ArrayBuffer) {
      return {
        kind: "arraybuffer",
        length: payload.byteLength,
        hexPreview: bytePreview(payload),
      };
    }
    if (ArrayBuffer.isView(payload)) {
      const copy = payload.buffer.slice(
        payload.byteOffset,
        payload.byteOffset + payload.byteLength
      );
      return {
        kind: payload.constructor.name,
        length: payload.byteLength,
        hexPreview: bytePreview(copy),
      };
    }
    if (payload instanceof Blob) {
      return { kind: "blob", length: payload.size, mimeType: payload.type };
    }
    return { kind: typeof payload, value: String(payload) };
  };

  const record = (socket, direction, payload) => {
    const session = sessions.get(socket);
    const entry = Object.freeze({
      timestamp: new Date().toISOString(),
      performanceTime: performance.now(),
      sessionId: session?.id ?? null,
      url: session?.url ?? socket.url,
      direction,
      payload: describePayload(payload),
    });
    messages.push(entry);
    console.debug(`[WS ${direction}]`, entry);
  };

  function ObservedWebSocket(url, protocols) {
    const socket =
      protocols === undefined
        ? new NativeWebSocket(url)
        : new NativeWebSocket(url, protocols);
    const session = {
      id: nextSessionId++,
      url: String(url),
      createdAt: new Date().toISOString(),
      protocols: protocols ?? null,
    };
    sessions.set(socket, session);

    socket.addEventListener("message", (event) => {
      record(socket, "server→client", event.data);
    });
    socket.addEventListener("open", () => console.info("[WS open]", session));
    socket.addEventListener("close", (event) =>
      console.info("[WS close]", {
        ...session,
        code: event.code,
        reason: event.reason,
        clean: event.wasClean,
      })
    );
    socket.addEventListener("error", () => console.warn("[WS error]", session));
    return socket;
  }

  Object.setPrototypeOf(ObservedWebSocket, NativeWebSocket);
  ObservedWebSocket.prototype = NativeWebSocket.prototype;
  for (const constant of ["CONNECTING", "OPEN", "CLOSING", "CLOSED"]) {
    Object.defineProperty(ObservedWebSocket, constant, {
      value: NativeWebSocket[constant],
      enumerable: true,
    });
  }

  NativeWebSocket.prototype.send = function monitoredSend(payload) {
    record(this, "client→server", payload);
    return nativeSend.call(this, payload);
  };
  window.WebSocket = ObservedWebSocket;

  window.WebSocketMonitor = Object.freeze({
    installed: true,
    list: () => [...messages],
    sessions: () => [...sessions.values()],
    clear: () => {
      messages.length = 0;
      console.info("WebSocket kayıtları temizlendi.");
    },
    exportJSON: () =>
      JSON.stringify(
        {
          exportedAt: new Date().toISOString(),
          page: location.href,
          sessions: [...sessions.values()],
          messages,
        },
        null,
        2
      ),
    uninstall: () => {
      window.WebSocket = NativeWebSocket;
      NativeWebSocket.prototype.send = nativeSend;
      delete window.WebSocketMonitor;
      console.info("WebSocketMonitor kaldırıldı.");
    },
  });

  console.info(
    "WebSocketMonitor kuruldu. Yeni bağlantılar izlenecek. " +
      "Komutlar: WebSocketMonitor.list(), sessions(), exportJSON(), clear(), uninstall()"
  );
})();
