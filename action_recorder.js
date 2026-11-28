/*
 * Yalnızca kullanıcının gerçek (isTrusted) eylemlerini kaydeder.
 * Eylemleri yeniden oynatmaz; olay üretmez; parola ve yazı içeriği toplamaz.
 */
(() => {
  "use strict";

  if (window.ManualActionRecorder?.isRecording()) {
    console.warn("ManualActionRecorder zaten kayıt yapıyor.");
    return;
  }

  const records = [];
  const listeners = [];
  let recording = false;
  let startedAt = null;

  const cssPath = (element) => {
    if (!(element instanceof Element)) return null;
    if (element.id) return `#${CSS.escape(element.id)}`;

    const parts = [];
    let current = element;
    while (current && current !== document.body && parts.length < 5) {
      let part = current.tagName.toLowerCase();
      const classes = [...current.classList].slice(0, 2);
      if (classes.length) {
        part += `.${classes.map((name) => CSS.escape(name)).join(".")}`;
      }
      const parent = current.parentElement;
      if (parent) {
        const siblings = [...parent.children].filter(
          (sibling) => sibling.tagName === current.tagName
        );
        if (siblings.length > 1) {
          part += `:nth-of-type(${siblings.indexOf(current) + 1})`;
        }
      }
      parts.unshift(part);
      current = parent;
    }
    return parts.join(" > ");
  };

  const targetInfo = (target) => {
    if (!(target instanceof Element)) return { selector: null, tag: null };
    const inputType =
      target instanceof HTMLInputElement ? target.type.toLowerCase() : null;
    return {
      selector: cssPath(target),
      tag: target.tagName.toLowerCase(),
      role: target.getAttribute("role"),
      inputType,
      // Değer, innerText ve contenteditable içeriği bilinçli olarak kaydedilmez.
    };
  };

  const record = (event, details = {}) => {
    if (!recording || !event.isTrusted) return;
    records.push(
      Object.freeze({
        sequence: records.length + 1,
        timestamp: new Date().toISOString(),
        elapsedMs: Math.round(performance.now() - startedAt),
        eventType: event.type,
        target: targetInfo(event.target),
        ...details,
      })
    );
  };

  const handlers = {
    click: (event) =>
      record(event, {
        button: event.button,
        clientX: Math.round(event.clientX),
        clientY: Math.round(event.clientY),
      }),
    pointerdown: (event) =>
      record(event, {
        pointerType: event.pointerType,
        button: event.button,
        clientX: Math.round(event.clientX),
        clientY: Math.round(event.clientY),
      }),
    keydown: (event) => {
      const target = event.target;
      const acceptsText =
        target instanceof HTMLInputElement ||
        target instanceof HTMLTextAreaElement ||
        target?.isContentEditable;
      record(event, {
        key: acceptsText ? "[REDACTED]" : event.key,
        code: acceptsText ? "[REDACTED]" : event.code,
        altKey: event.altKey,
        ctrlKey: event.ctrlKey,
        shiftKey: event.shiftKey,
        metaKey: event.metaKey,
      });
    },
    change: (event) =>
      record(event, {
        value: "[REDACTED]",
        checked:
          event.target instanceof HTMLInputElement &&
          ["checkbox", "radio"].includes(event.target.type)
            ? event.target.checked
            : undefined,
      }),
  };

  const start = () => {
    if (recording) return;
    recording = true;
    startedAt = performance.now();
    for (const [type, handler] of Object.entries(handlers)) {
      document.addEventListener(type, handler, true);
      listeners.push([type, handler]);
    }
    console.info("Manuel eylem kaydı başladı.");
  };

  const stop = () => {
    for (const [type, handler] of listeners.splice(0)) {
      document.removeEventListener(type, handler, true);
    }
    recording = false;
    console.info(`Kayıt durdu. ${records.length} eylem kaydedildi.`);
    return [...records];
  };

  const clear = () => {
    records.length = 0;
    if (recording) startedAt = performance.now();
    console.info("Eylem kayıtları temizlendi.");
  };

  window.ManualActionRecorder = Object.freeze({
    start,
    stop,
    clear,
    list: () => [...records],
    isRecording: () => recording,
    exportJSON: () =>
      JSON.stringify(
        {
          exportedAt: new Date().toISOString(),
          page: location.href,
          replaySupported: false,
          records,
        },
        null,
        2
      ),
  });

  console.info(
    "ManualActionRecorder hazır. Komutlar: start(), stop(), list(), " +
      "exportJSON(), clear(). Yeniden oynatma özelliği yoktur."
  );
})();
