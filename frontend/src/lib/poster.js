export function poster(c) {
  const cfg = { rain: true };
  c.setTransform(2, 0, 0, 2, 0, 0);
  let seed = 197741;
  const r = () =>
    (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  const rect = (col, x, y, w, h) => {
    c.fillStyle = col;
    c.fillRect(x, y, w, h);
  };
  const dot = (col, x, y, w, h = w) => {
    c.fillStyle = col;
    c.beginPath();
    c.ellipse(x, y, w, h, 0, 0, Math.PI * 2);
    c.fill();
  };
  const path = (col, d, w = 0) => {
    const p = new Path2D(d);
    if (w) {
      c.strokeStyle = col;
      c.lineWidth = w;
      c.stroke(p);
    } else {
      c.fillStyle = col;
      c.fill(p);
    }
  };
  const line = (col, x, y, u, v, w = 1) => {
    c.strokeStyle = col;
    c.lineWidth = w;
    c.beginPath();
    c.moveTo(x, y);
    c.lineTo(u, v);
    c.stroke();
  };
  const grad = (x, y, u, v, colors) => {
    const g = c.createLinearGradient(x, y, u, v);
    colors.forEach((s, i) => g.addColorStop(i / (colors.length - 1), s));
    return g;
  };
  const glow = (x, y, s, col) => {
    const g = c.createRadialGradient(x, y, 0, x, y, s);
    g.addColorStop(0, col);
    g.addColorStop(1, "transparent");
    rect(g, x - s, y - s, s * 2, s * 2);
  };
  rect(
    grad(380, 0, 580, 342, [
      "#1c283a",
      "#3d5264",
      "#9c5d56",
      "#f29262",
      "#523644",
    ]),
    0,
    0,
    1024,
    420,
  );
  glow(748, 172, 345, "#ff8f5fd9");
  dot(
    grad(700, 33, 700, 259, ["#ffe3a8", "#ffaf6d", "#ff7243", "#fa4d31"]),
    751,
    154,
    112,
  );
  for (let i = 0; i < 160; i++) {
    const x = r() * 1030,
      y = 20 + r() * 179;
    dot(
      r() > 0.5 ? "#4c3b4b0b" : "#fffae90b",
      x,
      y,
      20 + r() * 158,
      0.2 + r() * 2.7,
    );
  }
  for (let z = 0; z < 3; z++) {
    for (let x = 0; x < 1024; ) {
      const w = 9 + r() * (20 + z * 10),
        y =
          128 +
          z * 33 +
          r() * 70 +
          26 * Math.sin(x / 48 + z) -
          (x > 872 ? (x - 872) * 0.57 : 0);
      const ink = ["#5e41526e", "#492f41cd", "#25232f"][z];
      rect(ink, x, y, w, 310 - y);
      if (r() > 0.35) {
        rect(ink, x + 3, y - 6, w * 0.4, 8);
        rect(ink, x + w * 0.22, y - 20, 1, 15);
      }
      for (let a = x + 3; a < x + w - 4; a += 6) {
        for (let b = y + 6; b < 278; b += 6.5) {
          if (r() > 0.6)
            rect(
              r() > 0.67 ? "#ffdb928e" : "#f1725157",
              a,
              b,
              1 + r() * 3,
              0.6 + r() * 1.9,
            );
        }
      }
      x += w + r() * 5;
    }
  }
  rect("#211f2b", 506, 97, 39, 174);
  rect("#322537", 510, 88, 24, 14);
  rect("#211e2c", 522, 47, 2, 45);
  dot("#ffc6a7", 523, 47, 1.4);
  glow(523, 48, 8, "#ff412a");
  for (let i = 0; i < 40; i++)
    rect(
      i % 5 ? "#e6714f66" : "#ffbb88ae",
      509 + r() * 18,
      103 + r() * 132,
      15,
      1.6,
    );
  for (let i = 0; i < 20; i++)
    rect("#f9895099", 923 + (i % 2) * 14, 133 + Math.floor(i / 2) * 10, 9, 4);
  path("#171726", "M0 215L734 257L1024 245V320H0Z");
  rect(
    grad(600, 279, 601, 420, ["#4f3542", "#271f29", "#14131d"]),
    0,
    278,
    1024,
    145,
  );
  for (let i = 0; i < 500; i++) {
    const x = r() * 1024,
      y = 278 + r() * 143,
      s = (y - 278) / 144;
    const hot =
      Math.abs(x - 710 + s * 100) < 26 ||
      Math.abs(x - 883 - s * 62) < 16 ||
      Math.abs(x - 543 + s * 218) < 45;
    line(
      hot ? "#ff945b58" : "#a77d7f2b",
      x,
      y,
      x - (755 - x) * s * 0.16,
      y + 5 + r() * 30,
      1 + r() * 9,
    );
  }
  path(
    "#13141b",
    "M0 404L707 278L650 301L228 420H0ZM482 420L694 283L687 302L581 420Z",
  );
  path(
    "#f9a46b75",
    "M0 383L680 280L0 371ZM314 420L688 286L294 420ZM596 420L698 284L609 420Z",
  );
  for (let i = 0; i < 690; i++) {
    const x = r() * 1024,
      y = 276 + r() * 144;
    rect(
      r() > 0.81 ? "#fca97a40" : "#17161e69",
      x,
      y,
      3 + r() * 48,
      0.3 + r() * 1.1,
    );
  }
  path("#161723", "M0 139L687 237V284L0 303Z");
  path("#9d4336", "M0 241L687 265V270L0 251Z");
  for (let i = 0; i < 37; i++) {
    const x = 695 - 700 * Math.pow(1 - i / 37, 1.8);
    const t = (695 - x) / 695;
    if (x > 672) break;
    const w = 7 + 23 * t,
      h = 9 + 37 * t,
      y = 246 - 63 * t;
    rect(i % 4 ? "#fd9653" : "#d16546", x, y, w, h);
    rect("#642b2e", x + w * 0.5, y, 1.7, h);
    if (i % 3) {
      dot("#703738", x + w * 0.3, y + h * 0.62, h * 0.13);
      rect("#6d353b", x + w * 0.22, y + h * 0.75, h * 0.2, h * 0.25);
    }
    glow(x + w * 0.5, y + h * 0.5, w, "#ffb65445");
  }
  line("#fea578", 0, 148, 686, 239, 1.4);
  path("#15131c", "M0 0H180L544 0L650 43L489 12H0Z");
  path("#181622", "M923 0H1024V98L702 115Z");
  path("#211e27", "M1009 0H1024V84L702 115Z");
  line("#fff2b9", 794, 107, 871, 101, 2.2);
  line("#ffbc76", 912, 97, 1000, 90, 2.5);
  rect("#14131c", 961, 93, 15, 229);
  rect("#0d0f18", 949, 303, 42, 13);
  line("#dd9164", 960, 99, 960, 304, 1.4);
  for (let i = 0; i < 4; i++)
    path(
      "#191b29",
      "M" +
        (918 + i * 24) +
        " 0Q707 " +
        (182 + i * 10) +
        " 309 " +
        (50 - i * 12),
      1 + i * 0.16,
    );
  path("#171723", "M580 277V99m-21 4 42-12M531 284V36m-43 6 64-13", 3);
  line("#191622", 853, 252, 1024, 252, 2.5);
  line("#191622", 853, 278, 1024, 289, 4);
  for (let i = 0; i < 9; i++) rect("#17151d", 855 + i * 22, 251, 3, 40 + i);
  for (let i = 0; i < 14; i++) {
    const x = 600 + r() * 367,
      y = 227 + r() * 40;
    if (x > 741 && x < 852) continue;
    dot("#ffc792", x, y, 1.2 + r() * 1.6);
    glow(x, y, 16, "#ff7225ae");
  }
  for (let i = 0; i < 66; i++) {
    const y = 326 + r() * 90,
      x = 793 - (y - 326) * 0.3;
    rect(
      r() > 0.85 ? "#a5443466" : "#120e1bb0",
      x - r() * 30,
      y,
      19 + r() * 45,
      1 + r() * 3,
    );
  }
  c.save();
  c.translate(792, 202);
  path(
    "#0f101b",
    "M-13 67L11 58L10 101L15 122L6 123L-3 93L-11 119L-19 119L-12 97Z",
  );
  path("#12121e", "M-18 116L-10 116L-13 122H-27L-26 119ZM6 120H15L18 125H3Z");
  path("#15121b", "M-11 35Q-19 16-8 9Q9 1 13 33Z");
  path(
    "#a93021",
    "M-11 26Q-23 37-18 56L-11 67L-23 85Q-3 93 18 85L11 52L10 28Z",
  );
  path("#fb6f32", "M-11 26Q-20 29-20 55L-8 61L-22 85L-15 87L-4 58L-12 47Z");
  path(
    "#461b23",
    "M1 25Q13 22 17 47L30 44L32 49L17 62L10 55L18 85L0 88L-4 66Z",
  );
  line("#1c1820", -9, -4, 30, 60, 2);
  path("#19141e", "M21 52H40L43 79L22 81ZM25 52V47Q30 38 36 47V53Z");
  path(
    "#17141e",
    "M-59 24Q-49-14-8-19Q36-21 53 8Q38 4 20 13Q10 6-5 16Q-17 9-34 21Q-45 15-59 24Z",
  );
  path("#a73825", "M-59 23Q-50-13-8-19Q-33-8-34 20Q-46 15-59 23Z");
  path("#6f2227", "M-34 20Q-34-7-8-19Q0-6-5 16Q-20 8-34 20Z");
  path("#fca962", "M-59 23Q-50-14-8-19L-9-25", 1.45);
  c.restore();
  if (cfg.rain)
    for (let i = 0; i < 1520; i++) {
      const x = r() * 1024,
        y = r() * 420;
      line(
        i % 4 ? "#ffe6bb2e" : "#ffefca54",
        x,
        y,
        x - 1.9,
        y + 3 + 9 * r(),
        0.6,
      );
    }
  const pic = c.getImageData(0, 0, 2048, 840);
  for (let i = 0; i < pic.data.length; i += 4) {
    const d = (r() - 0.5) * 21;
    for (let j = 0; j < 3; j++) pic.data[i + j] += d;
  }
  c.putImageData(pic, 0, 0);
}
