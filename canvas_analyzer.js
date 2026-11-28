/*
 * Salt-okunur Canvas analiz yardımcısı.
 * Canvas'a çizim yapmaz, olay göndermez ve kullanıcı girdisi üretmez.
 */
(() => {
  "use strict";

  const getCanvas = (index = 0) => {
    const canvas = document.querySelectorAll("canvas")[index];
    if (!canvas) throw new Error(`Canvas bulunamadı (indeks: ${index}).`);
    return canvas;
  };

  const metadata = (canvas, index) => {
    const rect = canvas.getBoundingClientRect();
    const style = getComputedStyle(canvas);
    return {
      index,
      id: canvas.id || null,
      classes: [...canvas.classList],
      pixelSize: { width: canvas.width, height: canvas.height },
      displaySize: { width: rect.width, height: rect.height },
      visible: rect.width > 0 && rect.height > 0 && style.visibility !== "hidden",
      opacity: style.opacity,
    };
  };

  const context2D = (canvas) => {
    const context = canvas.getContext("2d");
    if (!context) {
      throw new Error(
        "Bu canvas 2D bağlam kullanmıyor olabilir. WebGL canvas'ında " +
          "getImageData kullanılamaz."
      );
    }
    return context;
  };

  const assertRegion = (canvas, x, y, width, height) => {
    const values = [x, y, width, height];
    if (!values.every(Number.isInteger) || width <= 0 || height <= 0) {
      throw new TypeError("Koordinatlar ve boyutlar pozitif tam sayı olmalıdır.");
    }
    if (x < 0 || y < 0 || x + width > canvas.width || y + height > canvas.height) {
      throw new RangeError("İstenen bölge canvas sınırlarının dışında.");
    }
  };

  const sampleRegion = (x, y, width = 1, height = 1, index = 0) => {
    const canvas = getCanvas(index);
    assertRegion(canvas, x, y, width, height);
    const pixels = context2D(canvas).getImageData(x, y, width, height).data;
    const totals = [0, 0, 0, 0];
    for (let i = 0; i < pixels.length; i += 4) {
      totals[0] += pixels[i];
      totals[1] += pixels[i + 1];
      totals[2] += pixels[i + 2];
      totals[3] += pixels[i + 3];
    }
    const count = pixels.length / 4;
    return {
      region: { x, y, width, height },
      pixelCount: count,
      averageRGBA: totals.map((total) => Math.round(total / count)),
      rawRGBA: count <= 100 ? [...pixels] : undefined,
    };
  };

  const snapshot = (index = 0, type = "image/png", quality) => {
    const canvas = getCanvas(index);
    try {
      return canvas.toDataURL(type, quality);
    } catch (error) {
      throw new Error(
        "Görüntü okunamadı. Canvas farklı kökenden gelen içerik nedeniyle " +
          `güvenlik kısıtlamasına tabi olabilir: ${error.message}`
      );
    }
  };

  const downloadSnapshot = (filename = "canvas-snapshot.png", index = 0) => {
    const anchor = document.createElement("a");
    anchor.href = snapshot(index);
    anchor.download = filename;
    anchor.click();
  };

  window.CanvasAnalyzer = Object.freeze({
    list: () =>
      [...document.querySelectorAll("canvas")].map((canvas, index) =>
        metadata(canvas, index)
      ),
    samplePixel: (x, y, index = 0) => sampleRegion(x, y, 1, 1, index),
    sampleRegion,
    snapshot,
    downloadSnapshot,
  });

  console.info(
    "CanvasAnalyzer hazır. Komutlar: list(), samplePixel(x,y), " +
      "sampleRegion(x,y,w,h), snapshot(), downloadSnapshot()"
  );
})();
