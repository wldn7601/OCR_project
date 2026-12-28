// static/js/image_detail.js
// 서버가 실제로 사용한 OCR(OCR.space) 결과의 줄 위치를 전처리 이미지 위에 그린다.
// (개선 전에는 브라우저에서 Tesseract.js 로 '다른 OCR'을 다시 돌려서, 실제 결과와 다른 박스가 표시되었다)
document.addEventListener("DOMContentLoaded", () => {
  const canvas = document.getElementById("ocrCanvas");
  const dataEl = document.getElementById("ocrLines");
  if (!canvas || !dataEl) return;

  const lines = JSON.parse(dataEl.textContent);
  const COLORS = {
    item: "#16a34a", total: "#dc2626", card: "#2563eb", cash: "#2563eb",
    vat: "#d97706", change: "#d97706", tendered: "#d97706",
  };
  const ctx = canvas.getContext("2d");
  const img = new Image();
  img.src = canvas.dataset.imageSrc;

  img.onload = () => {
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    ctx.drawImage(img, 0, 0);
    const fontSize = Math.max(14, Math.round(img.naturalWidth / 60));
    ctx.font = `${fontSize}px sans-serif`;
    ctx.lineWidth = Math.max(2, img.naturalWidth / 500);

    lines.forEach(line => {
      if (!line.bbox) return;
      const [x0, y0, x1, y1] = line.bbox;
      const color = COLORS[line.type] || "#9ca3af";
      ctx.strokeStyle = color;
      ctx.strokeRect(x0 - 4, y0 - 4, x1 - x0 + 8, y1 - y0 + 8);
      if (COLORS[line.type]) {
        ctx.fillStyle = color;
        ctx.fillText(line.type, x0, Math.max(fontSize, y0 - 8));
      }
    });
  };
});
